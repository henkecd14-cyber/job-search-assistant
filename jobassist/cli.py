"""python -m jobassist <command>

  init                       create tables, index resume + build lines (local embeddings)
  run [--mode live|fixture] [--sources a,b] [--provider gemini|claude|bedrock|off]
                             full graph; pauses at the approval step and prints the shortlist
  approve RUN_ID job=status ...   resume a paused run with her decisions (interested|skipped|viewed)
  top [N] [--all]            ranked list from the DB
  status JOB_ID STATUS [note]  tracker update (manual)
"""
import json, sys
from .config import get_config
from .db import connect, init_schema, set_status
from . import score as S


def _flags(argv, name, default=None):
    if name in argv:
        i = argv.index(name)
        v = argv[i + 1]
        del argv[i:i + 2]
        return v
    return default


def main(argv=None):
    argv = list(argv if argv is not None else sys.argv[1:])
    if not argv:
        print(__doc__)
        return
    cmd = argv.pop(0)
    mode, sources, provider = _flags(argv, "--mode"), _flags(argv, "--sources"), _flags(argv, "--provider")
    cfg = get_config(source_mode=mode, llm_provider=provider)
    if cmd == "init":
        conn = connect(cfg)
        init_schema(conn)
        print("profile lines indexed:", S.index_profile(conn, cfg))
    elif cmd == "run":
        from . import graph
        out = graph.start(cfg, sources=sources.split(",") if sources else None, mode=mode)
        print(json.dumps({k: out[k] for k in ("run_id", "paused_for_review", "counts", "stats", "rationale")}, indent=1, default=str))
        print("\n".join(out["notes"] or []))
        if out["review"]:
            print("\nAPPROVAL NEEDED — shortlist:")
            for r in out["review"]["shortlist"]:
                print(f"  {r['fit_score']:5.1f}  {r['id']:<48} {r['title'][:50]} | {r['company'][:28]} [{r['status']}]")
            print(f"\nresume with: python -m jobassist approve {out['run_id']} <job_id>=interested ...")
    elif cmd == "approve":
        from . import graph
        run_id = argv.pop(0)
        dec = dict(a.split("=", 1) for a in argv)
        print(json.dumps(graph.resume(run_id, dec, cfg)["recorded"], indent=1))
    elif cmd == "top":
        n = int(argv[0]) if argv and argv[0].isdigit() else 20
        conn = connect(cfg)
        q = "SELECT j.*, a.status FROM jobs j JOIN applications a ON a.job_id=j.id " + ("" if "--all" in argv else "WHERE filter_pass ") + "ORDER BY fit_score DESC LIMIT %s"
        for r in conn.execute(q, (n,)).fetchall():
            pay = f"${float(r['pay_max'])/1000:.0f}k" if r["pay_unit"] == "year" else f"${float(r['pay_max']):.0f}/h" if r["pay_max"] else "pay?"
            print(f"{r['fit_score']:5.1f} {r['track']:<4} {pay:>7} {r['title'][:52]:<52} | {(r['company'] or '')[:26]:<26} | {','.join(r['sources'])} [{r['status']}]")
    elif cmd == "status":
        conn = connect(cfg)
        set_status(conn, argv[0], argv[1], actor="christina", note=" ".join(argv[2:]) or None)
        print("ok")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
