"""Target filters: remote US, >= the pay floor in Settings, track A or B.

Track A = AI / solutions / senior software engineering (incl. AI architect, forward-deployed, solutions engineer).
Track B = fund operations / investment-tech roles (Geneva, APX, Addepar, fund ops and portfolio accounting).
"Remote not stated" is kept and flagged "check location" (it used to be a silent drop).
Part-time is allowed; full-time is also welcome.
"""
import re

TRACK_A_TITLE = re.compile(r"\b(ai|a\.i\.|ml|llm|genai|gen ai|generative|machine learning|agentic|agents?|forward[- ]deploy(?:ed|ment)|fde|"
                           r"applied ai|ai/ml|prompt|rag|automation|intelligent automation|nlp|conversational|"
                           r"solutions? (?:engineer|architect|consultant)|sales engineer|customer engineer|"
                           r"(?:senior|sr\.?|staff|principal|lead) (?:software|backend|python|full[- ]?stack|platform) (?:engineer|developer)|"
                           r"(?:software|backend|python|full[- ]?stack) engineer)\b", re.I)
ROLE = re.compile(r"engineer|developer|architect|scientist|lead|consultant|specialist|head|manager|founding|swe|builder", re.I)
TRACK_A_TECH = re.compile(r"\b(python|llms?|rag|langgraph|langchain|agentic|ai agents?|retrieval[- ]augmented|openai|claude|gemini|genai|generative ai)\b", re.I)
TRACK_B_PLATFORM = re.compile(r"\b(advent geneva|ss&c geneva|geneva|addepar|advent apx|apx|axys|eagle pace|enfusion|black ?diamond|clearwater)\b", re.I)
TRACK_B_TITLE = re.compile(r"\b(fund (?:operations|ops|accounting|administration|controller|accountant)|investment operations|portfolio (?:operations|accounting)|"
                           r"middle office|reconciliation|fund (?:systems|technology)|investment (?:technology|systems)|wealth (?:operations|technology)|"
                           r"financial systems|finance (?:systems|automation|transformation)|fintech)\b", re.I)
TRACK_B_ANGLE = re.compile(r"\b(automation|automate|python|implementation|integration|data engineer(?:ing)?|developer|engineer|migration|conversion|etl|api)\b", re.I)
EXCLUDE_TITLE = re.compile(r"\b(business analyst|operations officer|file clerk|clerk|customer service|data entry|recruiter|sales(?! ?force)|account executive|"
                           r"intern|internship|junior|teacher|nurse|bookkeeper|staff accountant)\b", re.I)
# sales engineer / salesforce are fine; plain sales roles are not
EXCLUDE_TITLE = re.compile(EXCLUDE_TITLE.pattern.replace("sales(?! ?force)", "sales(?! ?force| engineer)"), re.I)
CLEARANCE = re.compile(r"\b(security clearance|ts/sci|ts ?/ ?sci|top secret|secret clearance|active clearance|clearance required|public trust|"
                       r"polygraph|dod secret|tssci)\b", re.I)
CLEARANCE_TITLE = re.compile(r"\b(ts/sci|ts ?/ ?sci|tssci|top secret|secret|clearance|cleared|polygraph|public trust)\b", re.I)


def classify_track(title, text):
    t = title or ""
    if TRACK_B_PLATFORM.search(t + " " + text[:4000]) and TRACK_B_ANGLE.search(t + " " + text[:4000]) and not re.search(r"geneva,? switzerland", t + " " + text[:300], re.I):
        b = True
    elif TRACK_B_TITLE.search(t):
        b = True
    else:
        b = False
    a = bool(TRACK_A_TITLE.search(t) and ROLE.search(t)) and (bool(TRACK_A_TECH.search(t + " " + text)) or len(text) < 400)
    if a and b:
        return "A+B"
    return "A" if a else "B" if b else "none"


def apply(job, cfg):
    """job: dict with title, description, remote_scope, employment, pay_max, pay_unit, pay_annual.
    Returns (passed: bool, flags: list[{code, ok, msg}])."""
    flags, ok = [], True
    text = job.get("description") or ""

    def flag(code, passed, msg):
        nonlocal ok
        flags.append({"code": code, "ok": passed, "msg": msg})
        if passed is False:
            ok = False

    if EXCLUDE_TITLE.search(job["title"]):
        flag("role_type", False, f"excluded role type: '{EXCLUDE_TITLE.search(job['title']).group(0)}'")
    allowed = set(getattr(cfg, "tracks", ("A", "B")) or ("A", "B"))
    track = job.get("track") or "none"
    parts = set(track.split("+")) if track != "none" else set()
    if not (parts & allowed):
        wanted = " or ".join(sorted(allowed))
        flag("track", False, f"not track {wanted} (job is {track})")
    else:
        flag("track", True, f"track {track}")
    rs = job.get("remote_scope") or "unknown"
    remote_ok = rs in ("us", "global")
    remote_msg = {"us": "remote US", "global": "remote (global; US eligible?)",
                  "onsite": "onsite/hybrid", "non_us": "remote outside US",
                  "unknown": "remote not stated: check location"}.get(rs, rs)
    if getattr(cfg, "remote_only", True):
        # unknown is kept and marked (None = warning, not a fail); onsite / non-US still fail
        flag("remote", True if remote_ok else (None if rs == "unknown" else False), remote_msg)
    else:
        flag("remote", True if remote_ok else None, remote_msg)  # recorded, but not a hard fail
    if job.get("pay_max") is None:
        if cfg.pay_unknown == "drop":
            flag("pay", False, "pay not listed")
        else:
            flag("pay", None, "pay not listed (kept; ask recruiter)")
    else:
        if job["pay_unit"] == "hour":
            good = float(job["pay_max"]) >= cfg.min_hourly
            flag("pay", good, f"${float(job['pay_max']):.0f}/hr {'>=' if good else '<'} ${cfg.min_hourly:.0f}/hr")
        else:
            good = float(job["pay_max"]) >= cfg.min_annual
            flag("pay", good, f"${float(job['pay_max'])/1000:.0f}k {'>=' if good else '<'} ${cfg.min_annual/1000:.0f}k")
    if job.get("employment") == "part_time":
        flag("employment", True, "part-time (fits keeping CREA consulting on the side)")
    m = CLEARANCE_TITLE.search(job.get("title") or "") or CLEARANCE.search(text)
    if m:
        flag("clearance", False, f"requires '{m.group(0)}'")
    return ok, flags
