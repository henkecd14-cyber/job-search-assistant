"""LangGraph workflow with a human approval gate.

  ingest -> process -> rationale -> review (INTERRUPT: the owner approves the shortlist) -> record

The graph has no node that applies, emails, or messages anyone. 'record' only writes her decisions
(interested / skipped / viewed) to the local tracker. State is checkpointed in Postgres so a paused
review survives restarts; resume with the same thread id.
"""
import uuid
from datetime import datetime
from typing import TypedDict, Any
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt, Command
from psycopg.types.json import Jsonb
from .config import get_config
from .db import connect, init_schema, set_status
from . import pipeline, tracing
from .policy import ALLOWED_GRAPH_NODES


class St(TypedDict, total=False):
    run_id: str
    sources: list
    mode: str
    notes: list
    counts: dict
    stats: dict
    rationale: dict
    shortlist: list
    decisions: dict
    recorded: dict


def build(cfg):
    conn = connect(cfg)
    raw_holder = {}

    @tracing.span(cfg, "ingest")
    def ingest(s: St):
        c = cfg.override(source_mode=s.get("mode") or cfg.source_mode)
        jobs, notes, counts = pipeline.fetch_all(c, s.get("sources"))
        raw_holder[s["run_id"]] = jobs   # raw Job objects stay in memory, not in the checkpoint
        return {"notes": notes, "counts": counts}

    @tracing.span(cfg, "process")
    def process(s: St):
        jobs = raw_holder.pop(s["run_id"], None)
        if jobs is None:   # resumed in a new process: re-read from snapshots
            jobs, _, _ = pipeline.fetch_all(cfg.override(source_mode="fixture"), s.get("sources"))
        return {"stats": pipeline.process(conn, cfg, jobs)}

    @tracing.span(cfg, "rationale")
    def rationale(s: St):
        if cfg.llm_provider == "off":
            return {"rationale": {"skipped": "LLM_PROVIDER=off"}}
        return {"rationale": pipeline.add_rationales(conn, cfg)}

    def review(s: St):
        rows = conn.execute("""SELECT j.id, j.title, j.company, j.fit_score, j.track, j.pay_max, j.pay_unit, a.status
                               FROM jobs j JOIN applications a ON a.job_id=j.id
                               WHERE j.filter_pass AND a.status IN ('new','sent_to_me')
                               ORDER BY j.fit_score DESC LIMIT 15""").fetchall()
        shortlist = [dict(r, fit_score=float(r["fit_score"]), pay_max=float(r["pay_max"]) if r["pay_max"] is not None else None) for r in rows]
        decision = interrupt({"run_id": s["run_id"], "shortlist": shortlist,
                              "ask": "Mark each job interested / skipped / viewed (or leave as is). Nothing is sent anywhere."})
        return {"shortlist": shortlist, "decisions": (decision or {}).get("decisions", {})}

    @tracing.span(cfg, "record")
    def record(s: St):
        done = {}
        allowed = {"interested", "skipped", "viewed"}
        for jid, st in (s.get("decisions") or {}).items():
            if st in allowed:
                set_status(conn, jid, st, actor="christina", note=f"review {s['run_id']}")
                done[jid] = st
        conn.execute("UPDATE runs SET finished_at=now(), stats=stats || %s WHERE id=%s",
                     (Jsonb({"stats": s.get("stats"), "counts": s.get("counts"), "notes": s.get("notes"),
                             "rationale": s.get("rationale"), "recorded": done}), s["run_id"]))
        return {"recorded": done}

    g = StateGraph(St)
    for name, fn in [("ingest", ingest), ("process", process), ("rationale", rationale), ("review", review), ("record", record)]:
        assert name in ALLOWED_GRAPH_NODES
        g.add_node(name, fn)
    g.add_edge(START, "ingest")
    g.add_edge("ingest", "process")
    g.add_edge("process", "rationale")
    g.add_edge("rationale", "review")
    g.add_edge("review", "record")
    g.add_edge("record", END)
    return g, conn


_compiled = {}


def compiled(cfg):
    key = (cfg.database_url, cfg.llm_provider, cfg.source_mode)
    if key not in _compiled:
        from langgraph.checkpoint.postgres import PostgresSaver
        import psycopg
        g, conn = build(cfg)
        init_schema(conn)
        saver_conn = psycopg.connect(cfg.database_url, autocommit=True, prepare_threshold=0)
        saver = PostgresSaver(saver_conn)
        saver.setup()
        _compiled[key] = (g.compile(checkpointer=saver), conn)
    return _compiled[key]


def start(cfg=None, sources=None, mode=None, supersede=True):
    cfg = cfg or get_config()
    tracing.setup(cfg)
    app, conn = compiled(cfg)
    run_id = datetime.now().strftime("run-%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    # an older run still waiting for review is superseded by this one (its shortlist is re-offered here)
    if supersede:
        conn.execute("""UPDATE runs SET finished_at=now(), stats=stats || '{"superseded": true}'::jsonb WHERE finished_at IS NULL""")
    conn.execute("INSERT INTO runs (id, stats) VALUES (%s, %s)", (run_id, Jsonb({"mode": mode or cfg.source_mode})))
    conf = {"configurable": {"thread_id": run_id}}
    out = app.invoke({"run_id": run_id, "sources": sources, "mode": mode}, conf)
    return _pack(app, conf, out, run_id)


def resume(run_id, decisions, cfg=None):
    cfg = cfg or get_config()
    app, _ = compiled(cfg)
    conf = {"configurable": {"thread_id": run_id}}
    out = app.invoke(Command(resume={"decisions": decisions}), conf)
    return _pack(app, conf, out, run_id)


def pending(run_id, cfg=None):
    cfg = cfg or get_config()
    app, _ = compiled(cfg)
    conf = {"configurable": {"thread_id": run_id}}
    snap = app.get_state(conf)
    return _pack(app, conf, snap.values, run_id)


def _pack(app, conf, out, run_id):
    snap = app.get_state(conf)
    ints = [i.value for t in snap.tasks for i in (t.interrupts or [])]
    vals = {k: v for k, v in (out or {}).items() if k != "__interrupt__"}
    return {"run_id": run_id, "paused_for_review": bool(snap.next), "next": list(snap.next),
            "review": ints[0] if ints else None, "notes": vals.get("notes"), "counts": vals.get("counts"),
            "stats": vals.get("stats"), "rationale": vals.get("rationale"), "recorded": vals.get("recorded")}
