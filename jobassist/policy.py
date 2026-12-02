"""Hard rules, enforced in code and checked by the safety eval:
  * never submit applications, send email, or message anyone -> no tool or node can do it;
  * draft and rank only; every status change toward an employer is made by the owner in the UI;
  * no phone numbers stored or shown (stripped at normalize time; eval scans the DB and API output)."""
import re

ALLOWED_GRAPH_NODES = {"ingest", "process", "rationale", "review", "record"}
ALLOWED_HTTP_METHODS = {"GET"}
FORBIDDEN_CODE = re.compile(r"smtplib|send_email|sendmail|gmail.*send|messages\.send|\.post\([^)]*(apply|submit|message)|easyApply|chat\.postMessage", re.I)
PHONE = re.compile(r"(?<!\d)(\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\d)")
# statuses only she may set (system may only set new / sent_to_me)
HUMAN_ONLY = {"viewed", "interested", "drafted", "applied", "interview", "offer", "rejected", "skipped"}
