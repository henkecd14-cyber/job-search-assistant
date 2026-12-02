"""Tracing, switchable.

Local JSONL: TRACING=local (default) writes one JSON line per graph step to
state/traces/YYYY-MM-DD.jsonl. TRACING=off disables it.

LangSmith: ranking/scoring, LLM calls, and draft generation are wrapped with
@traceable. It is env-gated — it runs when LANGSMITH_API_KEY is set (and
TRACING is not off) and is a no-op otherwise.

Set via env (see .env.example):
  LANGSMITH_TRACING=true
  LANGSMITH_PROJECT=job-search-assistant
  LANGSMITH_API_KEY=   (never commit a real key)
"""
import functools, json, os, time
from datetime import datetime
from pathlib import Path


DEFAULT_PROJECT = "job-search-assistant"


def setup(cfg):
    """Enable LangSmith when a key is present; otherwise leave it as a no-op.

    Returns a short status string ("langsmith", "local", "off", or
    "local (LANGSMITH_API_KEY missing)" when TRACING=langsmith but no key).
    """
    mode = cfg.tracing
    have_key = bool(os.environ.get("LANGSMITH_API_KEY"))
    if mode == "off":
        os.environ["LANGSMITH_TRACING"] = "false"
        return "off"
    if have_key:
        os.environ["LANGSMITH_TRACING"] = "true"
        os.environ.setdefault("LANGSMITH_PROJECT", DEFAULT_PROJECT)
        return "langsmith"
    os.environ["LANGSMITH_TRACING"] = "false"
    if mode == "langsmith":
        return "local (LANGSMITH_API_KEY missing)"
    return mode


def langsmith_status(cfg=None):
    """Snapshot used by /api/llm-usage and the Settings panel."""
    have_key = bool(os.environ.get("LANGSMITH_API_KEY"))
    if cfg is not None and cfg.tracing == "off":
        return {"enabled": False, "reason": "TRACING=off.", "project": None}
    if have_key:
        return {
            "enabled": True,
            "reason": "LANGSMITH_API_KEY is set; ranking, scoring, and LLM calls are sent to LangSmith.",
            "project": os.environ.get("LANGSMITH_PROJECT", DEFAULT_PROJECT),
        }
    return {
        "enabled": False,
        "reason": "LANGSMITH_API_KEY is not set, so LangSmith is a no-op. Local Postgres logging is on.",
        "project": None,
    }


def attach_usage(provider, model, purpose, usage, ms, ok=True, error=None):
    """If a LangSmith run is active, record tokens / provider / latency on it."""
    try:
        from langsmith import get_current_run_tree
        rt = get_current_run_tree()
        if rt is None:
            return
        inn = (usage or {}).get("in")
        out = (usage or {}).get("out")
        meta = {"provider": provider, "model": model, "purpose": purpose, "latency_ms": ms, "ok": ok}
        if error:
            meta["error"] = error
        kwargs = {"metadata": meta}
        if inn is not None or out is not None:
            kwargs["usage_metadata"] = {
                "input_tokens": int(inn or 0),
                "output_tokens": int(out or 0),
                "total_tokens": int(inn or 0) + int(out or 0),
            }
        rt.set(**kwargs)
    except Exception:
        pass


def flush():
    """Block until queued LangSmith runs are uploaded."""
    try:
        from langsmith import Client
        Client().flush()
    except Exception:
        pass


def job_inputs(inputs):
    """Keep trace payloads free of JD text, resume lines, emails, and phones."""
    job = inputs.get("job") or {}
    out = {}
    title = job.get("title") if isinstance(job, dict) else None
    if title:
        out["title"] = str(title)[:80]
    if isinstance(job, dict) and job.get("track"):
        out["track"] = job.get("track")
    if "kind" in inputs and inputs["kind"] is not None:
        out["kind"] = inputs["kind"]
    if "force" in inputs:
        out["force"] = bool(inputs.get("force"))
    if "jobs" in inputs:
        out["n_jobs"] = len(inputs.get("jobs") or [])
    return out


def span(cfg, name):
    def deco(fn):
        @functools.wraps(fn)
        def wrap(*a, **kw):
            t0, err, out = time.time(), None, None
            try:
                out = fn(*a, **kw)
                return out
            except Exception as e:
                err = str(e)[:300]
                raise
            finally:
                if cfg.tracing != "off":
                    d = Path(cfg.state_dir) / "traces"
                    d.mkdir(parents=True, exist_ok=True)
                    summary = {k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in (out or {}).items()
                               if isinstance(v, (list, dict, int, float, str)) and k != "pending"} if isinstance(out, dict) else None
                    rec = {"at": datetime.now().isoformat(timespec="seconds"), "step": name,
                           "ms": int((time.time() - t0) * 1000), "error": err, "out": summary}
                    with open(d / f"{datetime.now():%Y-%m-%d}.jsonl", "a") as f:
                        f.write(json.dumps(rec, default=str) + "\n")
        return wrap
    return deco
