"""Central config. Every knob reads an env var (see .env.example in the repo root)."""
import os
from dataclasses import dataclass, field, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass


def _env(name, default):
    v = os.environ.get(name)
    return default if v in (None, "") else v


@dataclass(frozen=True)
class Config:
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "postgresql://jobassist:jobassist_local_only@localhost:5432/job_assistant"))
    fixtures_dir: str = field(default_factory=lambda: _env("FIXTURES_DIR", str(ROOT / "fixtures")))
    profile_dir: str = field(default_factory=lambda: _env("PROFILE_DIR", str(ROOT / "profile")))
    state_dir: str = field(default_factory=lambda: _env("STATE_DIR", str(ROOT / "state")))
    source_mode: str = field(default_factory=lambda: _env("SOURCE_MODE", "live"))          # live | fixture
    # filters (example defaults; set your own in .env or Settings)
    min_annual: int = field(default_factory=lambda: int(_env("MIN_ANNUAL", 100000)))
    min_hourly: float = field(default_factory=lambda: float(_env("MIN_HOURLY", 50)))
    pay_unknown: str = field(default_factory=lambda: _env("PAY_UNKNOWN", "keep"))         # keep (flag) | drop
    remote_only: bool = field(default_factory=lambda: _env("REMOTE_ONLY", "true").lower() in ("1", "true", "yes"))
    tracks: tuple = field(default_factory=lambda: tuple(t.strip() for t in _env("TRACKS", "A,B").split(",") if t.strip()))
    watchlist: tuple = field(default_factory=lambda: tuple(t.strip() for t in _env("WATCHLIST", "Addepar,SS&C,BlackRock,Advent").split(",") if t.strip()))
    rank_weights: dict | None = None
    # optional: hourly rate that earns a small ranking bonus (unset = no bonus)
    ideal_hourly: float | None = field(default_factory=lambda: float(v) if (v := _env("IDEAL_HOURLY", "")) else None)
    # optional: project folders used to date profile/builds.txt entries, "Name=/path;Name=/path" (unset = none)
    build_dirs: str = field(default_factory=lambda: _env("BUILD_DIRS", ""))
    # LLM (switchable). Default Gemini 2.5 Flash; claude / bedrock when credit/creds exist.
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "gemini"))     # gemini | claude | bedrock | off
    gemini_model: str = field(default_factory=lambda: _env("GEMINI_MODEL", "gemini-2.5-flash"))
    claude_model: str = field(default_factory=lambda: _env("CLAUDE_MODEL", "claude-sonnet-4-5"))
    bedrock_model: str = field(default_factory=lambda: _env("BEDROCK_MODEL", "us.anthropic.claude-sonnet-4-5-20250929-v1:0"))
    aws_region: str = field(default_factory=lambda: _env("AWS_REGION", "us-east-1"))
    llm_fallback: str = field(default_factory=lambda: _env("LLM_FALLBACK", "gemini"))
    rationale_top_n: int = field(default_factory=lambda: int(_env("RATIONALE_TOP_N", 20)))
    embed_model: str = field(default_factory=lambda: _env("EMBED_MODEL", "BAAI/bge-small-en-v1.5"))
    # tracing: local (JSONL in state/traces) | langsmith (needs LANGSMITH_API_KEY) | off
    tracing: str = field(default_factory=lambda: _env("TRACING", "local"))
    # knowledge graph: off | neo4j (needs NEO4J_URI/USER/PASSWORD) — Slice C
    graph_store: str = field(default_factory=lambda: _env("GRAPH_STORE", "off"))

    def override(self, **kw):
        return replace(self, **{k: v for k, v in kw.items() if v is not None})


_settings_cache = (None, 0.0)  # (dict, time)


def invalidate_settings_cache():
    global _settings_cache
    _settings_cache = (None, 0.0)


def _db_settings():
    """User settings from the single-row settings table; empty dict if the DB isn't up yet."""
    import time
    global _settings_cache
    now = time.time()
    if _settings_cache[0] is not None and now - _settings_cache[1] < 2:
        return _settings_cache[0]
    data = {}
    try:
        from .db import connect, ensure_settings
        conn = connect(Config())
        ensure_settings(conn)
        row = conn.execute("SELECT min_annual, min_hourly, pay_unknown, remote_only, tracks, watchlist, rank_weights FROM settings WHERE id=1").fetchone()
        conn.close()
        if row:
            data = {
                "min_annual": int(row["min_annual"]),
                "min_hourly": float(row["min_hourly"]),
                "pay_unknown": row["pay_unknown"],
                "remote_only": bool(row["remote_only"]),
                "tracks": tuple(row["tracks"] or ("A", "B")),
                "watchlist": tuple(row["watchlist"] or ("Addepar", "SS&C", "BlackRock", "Advent")),
                "rank_weights": row["rank_weights"],
            }
    except Exception:
        data = {}
    _settings_cache = (data, now)
    return data


def get_config(**kw) -> Config:
    saved = {k: v for k, v in _db_settings().items() if v is not None}
    if "tracks" in kw and kw["tracks"] is not None and not isinstance(kw["tracks"], tuple):
        kw = {**kw, "tracks": tuple(kw["tracks"])}
    return Config().override(**saved).override(**kw)
