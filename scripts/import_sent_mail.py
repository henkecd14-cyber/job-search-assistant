"""Convert read-only connector exports of SENT mail into local envelope files.

Usage: python scripts/import_sent_mail.py outlook <graph_json_file> | gmail <search_json_file>
Writes fixtures/sent_mail/*.json (gitignored). Keeps only recipients,
subject, date and a link back to the message; never bodies or snippets.
"""
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "fixtures" / "sent_mail"


def _load(path):
    t = Path(path).read_text()
    return json.JSONDecoder(strict=False).raw_decode(t[t.index("{"):])[0]


def outlook(data, owner=("@outlook.com",)):
    n = 0
    for m in data.get("value", []):
        if "eventMessage" in (m.get("@odata.type") or ""):
            continue
        to = [r["emailAddress"]["address"] for r in (m.get("toRecipients") or []) + (m.get("ccRecipients") or [])]
        rec = {"id": "outlook:" + m["id"][-24:], "source": "outlook", "to": to,
               "subject": m.get("subject") or "", "date": m["sentDateTime"], "link": m.get("webLink")}
        (OUT / f"outlook_{re.sub(r'[^A-Za-z0-9]', '_', m['id'][-16:])}.json").write_text(json.dumps(rec))
        n += 1
    return n


def gmail(data):
    n = 0
    for m in data.get("messages", []):
        to = [x.strip() for x in re.split(r",(?![^<]*>)", m.get("to") or "") if x.strip()]
        rec = {"id": "gmail:" + m["id"], "source": "gmail", "to": to, "subject": m.get("subject") or "",
               "date": m["date"], "link": "https://mail.google.com/mail/u/0/#all/" + m["threadId"]}
        (OUT / f"gmail_{m['id']}.json").write_text(json.dumps(rec))
        n += 1
    return n


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    kind, path = sys.argv[1], sys.argv[2]
    print({"outlook": outlook, "gmail": gmail}[kind](_load(path)))
