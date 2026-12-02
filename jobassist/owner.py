"""Local owner identity. Real values live in .secrets/owner.json (gitignored).

Committed defaults are synthetic so the public repo has no personal identity.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OWNER_PATH = Path(os.environ.get("JOB_OWNER_FILE") or ROOT / ".secrets" / "owner.json")

# Synthetic placeholders only — never put a real name or email here.
DEFAULTS = {
    "name": "Alex Rivera",
    "email": "alex@example.com",
    "place": "Remote",
    "short_name": "AR",
    "extra_emails": [],
}


def owner() -> dict:
    data = {
        "name": DEFAULTS["name"],
        "email": DEFAULTS["email"],
        "place": DEFAULTS["place"],
        "short_name": DEFAULTS["short_name"],
        "extra_emails": list(DEFAULTS["extra_emails"]),
    }
    if OWNER_PATH.is_file():
        try:
            raw = json.loads(OWNER_PATH.read_text())
        except Exception:
            raw = {}
        if isinstance(raw, dict):
            for k in ("name", "email", "place", "short_name"):
                v = raw.get(k)
                if isinstance(v, str) and v.strip():
                    data[k] = v.strip()
            extra = raw.get("extra_emails") or raw.get("skip_emails") or []
            if isinstance(extra, list):
                data["extra_emails"] = [str(x).strip().lower() for x in extra if str(x).strip()]
    if os.environ.get("JOBASSIST_OWNER_NAME"):
        data["name"] = os.environ["JOBASSIST_OWNER_NAME"].strip()
    if os.environ.get("JOBASSIST_OWNER_EMAIL"):
        data["email"] = os.environ["JOBASSIST_OWNER_EMAIL"].strip()
    if os.environ.get("JOBASSIST_OWNER_PLACE"):
        data["place"] = os.environ["JOBASSIST_OWNER_PLACE"].strip()
    return data


def owner_emails() -> set[str]:
    o = owner()
    out = {o["email"].lower()}
    out.update(o.get("extra_emails") or [])
    for key in ("OWNER_EMAIL", "JOBASSIST_OWNER_EMAIL"):
        v = (os.environ.get(key) or "").strip().lower()
        if v:
            out.add(v)
    return {e for e in out if "@" in e}
