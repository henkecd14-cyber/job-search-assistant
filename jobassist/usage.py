"""Local LLM-call log and estimated-cost helpers.

Every chat_json() attempt is inserted into llm_calls, whether or not LangSmith is on.
Costs are ESTIMATES from published paid-tier list prices, not invoices. Free-tier Gemini
usage, prompt caching, thinking tokens, batch/flex discounts, and regional Bedrock
surcharges are not applied.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

# Paid-tier list prices, USD per 1M tokens. ESTIMATES only; cite and date-check before quoting.
#
# gemini-2.5-flash (text, standard paid tier): $0.30 input / $2.50 output
#   Google Gemini Developer API pricing, https://ai.google.dev/gemini-api/docs/pricing
#   Cross-checked 2026-12-02 against snapshots of that page (CIOPages 2026-11-27;
#   Tensorust 2026-11-15). The live pricing page on 2026-12-02 no longer lists a
#   standalone "Gemini 2.5 Flash" text row (it lists 2.5 Flash-Lite and other 2.5
#   Flash variants); $0.30/$2.50 matches the published 2.5 / 3.5 Flash-Lite paid
#   text rates. Free-tier Gemini tokens are billed at $0, so this may overstate cost.
#
# claude-sonnet-4-5 (Anthropic API): $3.00 input / $15.00 output
#   Anthropic, https://docs.claude.com/en/docs/about-claude/pricing (checked 2026-12-02)
#
# bedrock Claude Sonnet 4.5, on-demand global: $3.00 input / $15.00 output
#   Same list price as the Anthropic API on the global endpoint; regional endpoints
#   may add 10%. https://aws.amazon.com/bedrock/pricing/ and the "Third-party
#   platform pricing" note on https://docs.claude.com/en/docs/about-claude/pricing
#   (checked 2026-12-02). This estimator uses the $3/$15 global rate.
PRICES_PER_M = {
    "gemini": {"in": Decimal("0.30"), "out": Decimal("2.50")},
    "claude": {"in": Decimal("3.00"), "out": Decimal("15.00")},
    "bedrock": {"in": Decimal("3.00"), "out": Decimal("15.00")},
}

PRICES_NOTE = (
    "Estimated cost from published paid-tier list prices (Gemini 2.5 Flash text "
    "$0.30/$2.50 per 1M, Claude Sonnet 4.5 and Bedrock global $3/$15 per 1M), "
    "checked 2026-12-02. Not an invoice. Free-tier usage, caching, and regional "
    "surcharges are not applied."
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_calls (
  id             bigserial PRIMARY KEY,
  ts             timestamptz NOT NULL DEFAULT now(),
  provider       text,
  model          text,
  purpose        text,
  input_tokens   integer,
  output_tokens  integer,
  latency_ms     integer,
  est_cost_usd   numeric,
  ok             boolean NOT NULL DEFAULT true,
  error          text
);
CREATE INDEX IF NOT EXISTS llm_calls_ts ON llm_calls (ts DESC);
"""


def ensure_table(conn):
    conn.execute(SCHEMA)


def estimate_cost(provider, model, input_tokens, output_tokens):
    """Return a Decimal USD estimate, or None if tokens or prices are missing."""
    if input_tokens is None and output_tokens is None:
        return None
    key = (provider or "").lower()
    prices = PRICES_PER_M.get(key)
    if not prices:
        # allow model-name prefixes, e.g. gemini-2.5-flash
        name = (model or "").lower()
        for k, v in PRICES_PER_M.items():
            if name.startswith(k) or k in name:
                prices = v
                break
    if not prices:
        return None
    inn = Decimal(int(input_tokens or 0))
    out = Decimal(int(output_tokens or 0))
    cost = (inn * prices["in"] + out * prices["out"]) / Decimal(1_000_000)
    return cost.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def record_call(cfg, *, provider, model, purpose, input_tokens, output_tokens, latency_ms, ok, error=None):
    """Insert one llm_calls row. Never raises — logging must not break an LLM call."""
    try:
        from .db import connect
        cost = estimate_cost(provider, model, input_tokens, output_tokens)
        conn = connect(cfg)
        try:
            ensure_table(conn)
            conn.execute(
                """INSERT INTO llm_calls
                     (provider, model, purpose, input_tokens, output_tokens, latency_ms, est_cost_usd, ok, error)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (provider, model, purpose, input_tokens, output_tokens, latency_ms, cost, bool(ok),
                 (error or "")[:500] or None),
            )
        finally:
            conn.close()
    except Exception as e:  # noqa: BLE001 — swallow on purpose
        import sys
        print(f"llm_calls log failed: {type(e).__name__}: {e}", file=sys.stderr)


def _money(v):
    if v is None:
        return 0.0
    return float(Decimal(v).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))


def _ms(v):
    if v is None:
        return None
    return int(round(float(v)))


def _window(conn, interval: str):
    row = conn.execute(
        """SELECT
             count(*)::int AS calls,
             count(*) FILTER (WHERE ok)::int AS ok,
             count(*) FILTER (WHERE NOT ok)::int AS errors,
             AVG(latency_ms) AS avg_latency_ms,
             percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_latency_ms,
             COALESCE(SUM(input_tokens), 0)::bigint AS input_tokens,
             COALESCE(SUM(output_tokens), 0)::bigint AS output_tokens,
             COALESCE(SUM(est_cost_usd), 0) AS est_cost_usd
           FROM llm_calls
           WHERE ts >= now() - %s::interval""",
        (interval,),
    ).fetchone()
    by = conn.execute(
        """SELECT
             COALESCE(provider, 'unknown') AS provider,
             COALESCE(model, '') AS model,
             count(*)::int AS calls,
             AVG(latency_ms) AS avg_latency_ms,
             COALESCE(SUM(input_tokens), 0)::bigint AS input_tokens,
             COALESCE(SUM(output_tokens), 0)::bigint AS output_tokens,
             COALESCE(SUM(est_cost_usd), 0) AS est_cost_usd
           FROM llm_calls
           WHERE ts >= now() - %s::interval
           GROUP BY 1, 2
           ORDER BY calls DESC""",
        (interval,),
    ).fetchall()
    return {
        "calls": row["calls"],
        "ok": row["ok"],
        "errors": row["errors"],
        "avg_latency_ms": _ms(row["avg_latency_ms"]),
        "p95_latency_ms": _ms(row["p95_latency_ms"]),
        "input_tokens": int(row["input_tokens"] or 0),
        "output_tokens": int(row["output_tokens"] or 0),
        "est_cost_usd": _money(row["est_cost_usd"]),
        "by_provider": [
            {
                "provider": r["provider"],
                "model": r["model"] or None,
                "calls": r["calls"],
                "avg_latency_ms": _ms(r["avg_latency_ms"]),
                "input_tokens": int(r["input_tokens"] or 0),
                "output_tokens": int(r["output_tokens"] or 0),
                "est_cost_usd": _money(r["est_cost_usd"]),
            }
            for r in by
        ],
    }


def summarize(conn, cfg=None):
    """Totals and averages for the Settings AI usage panel (last 24h and 7d)."""
    import os
    ensure_table(conn)
    have_key = bool(os.environ.get("LANGSMITH_API_KEY"))
    tracing_off = bool(cfg and getattr(cfg, "tracing", None) == "off")
    if tracing_off:
        langsmith = {
            "enabled": False,
            "reason": "TRACING=off, so LangSmith is not sending runs even if a key is set.",
            "project": None,
        }
    elif have_key:
        langsmith = {
            "enabled": True,
            "reason": "LANGSMITH_API_KEY is set; ranking, scoring, and LLM calls are also sent to LangSmith.",
            "project": os.environ.get("LANGSMITH_PROJECT", "job-search-assistant"),
        }
    else:
        langsmith = {
            "enabled": False,
            "reason": "LANGSMITH_API_KEY is not set, so LangSmith is a no-op. Local logging to Postgres is on.",
            "project": None,
        }
    w24 = _window(conn, "24 hours")
    w7 = _window(conn, "7 days")
    return {
        "langsmith": langsmith,
        "prices_note": PRICES_NOTE,
        "has_data": (w7["calls"] or 0) > 0,
        "windows": {"24h": w24, "7d": w7},
    }

