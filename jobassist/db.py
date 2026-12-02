import psycopg
from psycopg.rows import dict_row
from pgvector.psycopg import register_vector

STATUSES = ["new", "sent_to_me", "viewed", "interested", "drafted", "applied",
            "interview", "offer", "rejected", "skipped"]

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS jobs (
  id             text PRIMARY KEY,            -- canonical key, e.g. dice:<uuid>, hn:<comment id>
  canonical_url  text,
  dedupe_key     text NOT NULL,               -- normalized company|title
  title          text NOT NULL,
  company        text,
  location       text,
  remote_scope   text,                        -- us | global | non_us | onsite | unknown
  employment     text,                        -- full_time | contract | part_time | unknown
  pay_min        numeric, pay_max numeric, pay_unit text,   -- unit: year | hour
  pay_annual     numeric,                     -- best annualized max (hourly * 2080)
  posted_at      timestamptz,
  description    text NOT NULL DEFAULT '',
  sources        text[] NOT NULL DEFAULT '{}',
  track          text,                        -- A (AI eng) | B (Geneva/APX/Addepar) | none
  filter_pass    boolean,
  filter_flags   jsonb NOT NULL DEFAULT '[]',
  skills         text[] NOT NULL DEFAULT '{}',
  fit_score      real,
  fit            jsonb,                       -- breakdown, citations, gaps, rationale
  embedding      vector(384),
  first_seen     timestamptz NOT NULL DEFAULT now(),
  last_seen      timestamptz NOT NULL DEFAULT now(),
  raw            jsonb
);
CREATE INDEX IF NOT EXISTS jobs_dedupe ON jobs (dedupe_key);
CREATE INDEX IF NOT EXISTS jobs_score ON jobs (fit_score DESC);
CREATE TABLE IF NOT EXISTS job_sightings (
  job_id text REFERENCES jobs(id) ON DELETE CASCADE,
  source text NOT NULL, source_id text NOT NULL, url text, seen_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (source, source_id)
);
CREATE TABLE IF NOT EXISTS applications (
  job_id text PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
  status text NOT NULL DEFAULT 'new', note text, updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS status_events (
  id bigserial PRIMARY KEY, job_id text REFERENCES jobs(id) ON DELETE CASCADE,
  from_status text, to_status text NOT NULL, actor text NOT NULL, note text, at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS profile_chunks (
  id bigserial PRIMARY KEY, kind text NOT NULL, line_no int, text text NOT NULL, embedding vector(384) NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
  id text PRIMARY KEY, started_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
  stats jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS settings (
  id smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  min_annual integer NOT NULL DEFAULT 100000,
  min_hourly numeric NOT NULL DEFAULT 50,
  pay_unknown text NOT NULL DEFAULT 'keep',
  remote_only boolean NOT NULL DEFAULT true,
  tracks text[] NOT NULL DEFAULT '{A,B}',
  updated_at timestamptz NOT NULL DEFAULT now()
);
"""


def connect(cfg, rows=True):
    conn = psycopg.connect(cfg.database_url, autocommit=True, row_factory=dict_row if rows else None)
    register_vector(conn)
    return conn


def init_schema(conn):
    conn.execute(SCHEMA)
    ensure_settings(conn)
    from .coach import ensure_coach_tables
    ensure_coach_tables(conn)
    from .usage import ensure_table
    ensure_table(conn)
    from .ui_prefs import ensure_ui_prefs
    from .contact_events import ensure_contact_events, sync_sent_mail
    from .company_card import ensure_company_enrichment
    from .config import get_config
    ensure_ui_prefs(conn)
    ensure_contact_events(conn)
    ensure_company_enrichment(conn)
    try:
        sync_sent_mail(conn, get_config().fixtures_dir)
    except Exception:
        pass


def ensure_settings(conn):
    conn.execute(SCHEMA)  # idempotent; creates the settings table on older DBs
    conn.execute("INSERT INTO settings (id) VALUES (1) ON CONFLICT DO NOTHING")
    # follow-on columns (safe to re-run)
    conn.execute("ALTER TABLE settings ADD COLUMN IF NOT EXISTS watchlist text[] NOT NULL DEFAULT '{Addepar,SS&C,BlackRock,Advent}'")
    conn.execute("ALTER TABLE settings ADD COLUMN IF NOT EXISTS rank_weights jsonb")
    conn.execute("ALTER TABLE applications ADD COLUMN IF NOT EXISTS follow_up_on date")
    conn.execute("ALTER TABLE applications ADD COLUMN IF NOT EXISTS follow_up_note text")
    conn.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS pay_estimate numeric")
    conn.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS pay_estimate_unit text")
    conn.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS pay_estimate_n int")
    conn.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS on_watchlist boolean NOT NULL DEFAULT false")
    from .coach import ensure_coach_tables
    ensure_coach_tables(conn)
    from .usage import ensure_table
    ensure_table(conn)
    from .ui_prefs import ensure_ui_prefs
    from .contact_events import ensure_contact_events, sync_sent_mail
    from .company_card import ensure_company_enrichment
    from .config import get_config
    ensure_ui_prefs(conn)
    ensure_contact_events(conn)
    ensure_company_enrichment(conn)
    try:
        sync_sent_mail(conn, get_config().fixtures_dir)
    except Exception:
        pass


def read_settings(conn):
    ensure_settings(conn)
    r = conn.execute("SELECT min_annual, min_hourly, pay_unknown, remote_only, tracks, watchlist, rank_weights, updated_at FROM settings WHERE id=1").fetchone()
    return {
        "min_annual": int(r["min_annual"]),
        "min_hourly": float(r["min_hourly"]),
        "pay_unknown": r["pay_unknown"],
        "remote_only": bool(r["remote_only"]),
        "tracks": list(r["tracks"] or ["A", "B"]),
        "watchlist": list(r["watchlist"] or ["Addepar", "SS&C", "BlackRock", "Advent"]),
        "rank_weights": r["rank_weights"],
        "updated_at": str(r["updated_at"]),
    }


def write_settings(conn, min_annual, min_hourly, pay_unknown, remote_only, tracks, watchlist=None, rank_weights=None):
    if min_annual < 10000 or min_annual > 2_000_000:
        raise ValueError("minimum salary must be between $10,000 and $2,000,000")
    if min_hourly < 10 or min_hourly > 500:
        raise ValueError("minimum hourly rate must be between $10 and $500")
    if pay_unknown not in ("keep", "drop"):
        raise ValueError("pay_unknown must be keep or drop")
    tracks = [t for t in tracks if t in ("A", "B")]
    if not tracks:
        raise ValueError("select at least one track (A and/or B)")
    if watchlist is not None:
        watchlist = [w.strip() for w in watchlist if (w or "").strip()]
    conn.execute(
        """UPDATE settings SET min_annual=%s, min_hourly=%s, pay_unknown=%s, remote_only=%s, tracks=%s, updated_at=now(),
            watchlist=COALESCE(%s, watchlist), rank_weights=COALESCE(%s, rank_weights) WHERE id=1""",
        (int(min_annual), float(min_hourly), pay_unknown, bool(remote_only), tracks, watchlist, rank_weights),
    )
    from .config import invalidate_settings_cache
    invalidate_settings_cache()
    return read_settings(conn)


def set_status(conn, job_id, status, actor="christina", note=None, follow_up_on=None, follow_up_note=None):
    if status not in STATUSES:
        raise ValueError(f"unknown status {status}; use one of {STATUSES}")
    from .policy import HUMAN_ONLY
    if actor == "system" and status in HUMAN_ONLY:
        raise PermissionError(f"status '{status}' can only be set by the owner (human approval)")
    prev = conn.execute("SELECT status FROM applications WHERE job_id=%s", (job_id,)).fetchone()
    conn.execute("""INSERT INTO applications (job_id, status, note, follow_up_on, follow_up_note) VALUES (%s,%s,%s,%s,%s)
                    ON CONFLICT (job_id) DO UPDATE SET status=EXCLUDED.status, note=COALESCE(EXCLUDED.note, applications.note),
                      follow_up_on=COALESCE(EXCLUDED.follow_up_on, applications.follow_up_on),
                      follow_up_note=COALESCE(EXCLUDED.follow_up_note, applications.follow_up_note), updated_at=now()""",
                 (job_id, status, note, follow_up_on, follow_up_note))
    conn.execute("INSERT INTO status_events (job_id, from_status, to_status, actor, note) VALUES (%s,%s,%s,%s,%s)",
                 (job_id, prev["status"] if prev else None, status, actor, note))
