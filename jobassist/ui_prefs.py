"""Server-side UI layout preferences. Merge-only writes; never wipe unknown keys."""
from __future__ import annotations

import json
from copy import deepcopy

DEFAULT_USER = "christina"

# Code defaults for a fresh launch. New keys may be added later; existing saved
# values are never discarded by a release.
DEFAULT_UI_PREFS = {
    "view": "table",
    "hidden": ["status", "match", "track"],
    "widths": {
        "company": 150,
        "title": 260,
        "fit": 64,
        "pay": 120,
        "location": 120,
        "posted": 88,
        "contacted": 140,
        "email": 44,
        "apply": 44,
        "status": 88,
        "match": 80,
        "track": 72,
    },
    "sort": {"key": "fit", "dir": "desc"},
    "filters": {"track": "", "status": "", "source": "", "q": "", "passed": "1", "gap": "", "employer": "", "inbox": "", "contacted": ""},
    "theme": "dark",
    "sidebarCollapsed": True,
    "tab": "fit",
    "nav": "jobs",
    "sel": None,
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS ui_prefs (
  user_id text PRIMARY KEY,
  prefs jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_at timestamptz NOT NULL DEFAULT now()
);
"""


def ensure_ui_prefs(conn):
    conn.execute(SCHEMA)


def _clean_widths(raw) -> dict:
    out = dict(DEFAULT_UI_PREFS["widths"])
    if not isinstance(raw, dict):
        return out
    for k, default in DEFAULT_UI_PREFS["widths"].items():
        v = raw.get(k)
        try:
            n = int(round(float(v)))
        except (TypeError, ValueError):
            n = default
        # mins match the table (fixed action cols stay at 44)
        lo = 44 if k in ("email", "apply", "fit") else 56
        if k == "title":
            lo = 120
        elif k == "company":
            lo = 80
        elif k == "fit":
            lo = 56
        elif k == "pay":
            lo = 72
        elif k == "location":
            lo = 64
        elif k == "posted":
            lo = 64
        elif k == "contacted":
            lo = 118
        out[k] = max(lo, n)
    # keep any extra width keys a future client stored
    for k, v in raw.items():
        if k not in out:
            try:
                out[k] = max(44, int(round(float(v))))
            except (TypeError, ValueError):
                pass
    return out


def _clean_hidden(raw) -> list:
    allowed = {"pay", "location", "posted", "contacted", "status", "match", "track"}
    # email/apply/fit/company/title are required — drop if a client sent them
    required = {"fit", "company", "title", "email", "apply"}
    if not isinstance(raw, list):
        return list(DEFAULT_UI_PREFS["hidden"])
    out = []
    for x in raw:
        if isinstance(x, str) and x in allowed and x not in required and x not in out:
            out.append(x)
    return out


def _clean_sort(raw) -> dict:
    keys = set(DEFAULT_UI_PREFS["widths"])
    if isinstance(raw, dict) and raw.get("key") in keys and raw.get("dir") in ("asc", "desc"):
        if raw["key"] in ("email", "apply"):
            return dict(DEFAULT_UI_PREFS["sort"])
        return {"key": raw["key"], "dir": raw["dir"]}
    return dict(DEFAULT_UI_PREFS["sort"])


def _clean_filters(raw) -> dict:
    base = dict(DEFAULT_UI_PREFS["filters"])
    if not isinstance(raw, dict):
        return base
    for k in base:
        if k in raw and raw[k] is not None:
            base[k] = str(raw[k])
    return base



TAB_ALIASES = {
    "overview": "fit", "xray": "fit", "evidence": "fit", "warnings": "fit",
    "role": "fit", "friction": "fit", "fit": "fit",
    "company": "company",
    "interview": "prep", "timeline": "prep", "prep": "prep",
    "outreach": "outreach",
}


def _normalize_workspace(out: dict) -> dict:
    """Migrate saved nav/tab from earlier releases without wiping other prefs."""
    filters = out.setdefault("filters", {})
    if not isinstance(filters, dict):
        filters = dict(DEFAULT_UI_PREFS["filters"])
        out["filters"] = filters
    nav = out.get("nav")
    inbox = str(filters.get("inbox") or "")
    if nav == "queue" and inbox in ("", "all"):
        filters["inbox"] = "unreviewed"
    elif nav == "saved" and inbox in ("", "all"):
        filters["inbox"] = "saved"
    out["nav"] = "jobs"
    if filters.get("inbox") == "all":
        filters["inbox"] = ""
    tab = out.get("tab") or "fit"
    out["tab"] = TAB_ALIASES.get(tab, tab if tab in ("fit", "company", "prep", "outreach") else "fit")
    return out


def merge_ui_prefs(*layers) -> dict:
    """Overlay layers left-to-right onto code defaults. Missing keys keep defaults; unknown keys are kept."""
    out = deepcopy(DEFAULT_UI_PREFS)
    for layer in layers:
        if not isinstance(layer, dict) or not layer:
            continue
        for k, v in layer.items():
            if k == "widths":
                out["widths"] = _clean_widths({**out.get("widths", {}), **(v if isinstance(v, dict) else {})})
            elif k == "hidden":
                out["hidden"] = _clean_hidden(v)
            elif k == "sort":
                out["sort"] = _clean_sort(v)
            elif k == "filters":
                out["filters"] = _clean_filters({**out.get("filters", {}), **(v if isinstance(v, dict) else {})})
            elif k == "view":
                out["view"] = "cards" if v == "cards" else "table"
            elif k == "theme":
                out["theme"] = "light" if v == "light" else "dark"
            elif k == "sidebarCollapsed":
                out["sidebarCollapsed"] = bool(v)
            elif k == "tab" and isinstance(v, str) and v:
                out["tab"] = v
            elif k == "nav" and v in ("jobs", "feed", "queue", "gaps", "saved"):
                out["nav"] = v
            elif k == "sel":
                out["sel"] = v if (isinstance(v, str) and v) else None
            elif k not in DEFAULT_UI_PREFS:
                # forward-compat: never drop unknown keys
                out[k] = v
    return _normalize_workspace(out)


def read_ui_prefs(conn, user_id: str = DEFAULT_USER) -> dict:
    ensure_ui_prefs(conn)
    r = conn.execute("SELECT user_id, prefs, updated_at FROM ui_prefs WHERE user_id=%s", (user_id,)).fetchone()
    if not r:
        return {"user_id": user_id, "prefs": merge_ui_prefs({}), "updated_at": None, "seeded": False}
    return {"user_id": r["user_id"], "prefs": merge_ui_prefs(r["prefs"] or {}), "updated_at": str(r["updated_at"]), "seeded": True}


def write_ui_prefs(conn, patch: dict | None, user_id: str = DEFAULT_USER, replace: bool = False) -> dict:
    """Merge patch into stored prefs (or reset to defaults when replace=True and patch is empty/defaults)."""
    ensure_ui_prefs(conn)
    existing = conn.execute("SELECT prefs FROM ui_prefs WHERE user_id=%s", (user_id,)).fetchone()
    base = (existing["prefs"] if existing else {}) or {}
    if replace:
        merged = merge_ui_prefs(patch or {})
    else:
        merged = merge_ui_prefs(base, patch or {})
    conn.execute(
        """INSERT INTO ui_prefs (user_id, prefs, updated_at) VALUES (%s, %s::jsonb, now())
           ON CONFLICT (user_id) DO UPDATE SET prefs=EXCLUDED.prefs, updated_at=now()""",
        (user_id, json.dumps(merged)),
    )
    return read_ui_prefs(conn, user_id)
