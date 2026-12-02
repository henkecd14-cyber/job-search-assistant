"""Target filters that mirror her Dice alerts: remote US, >= the pay floor in Settings, track A or B."""
import re

TRACK_A_TITLE = re.compile(r"\b(ai|a\.i\.|ml|llm|genai|gen ai|generative|machine learning|agentic|agents?|forward[- ]deploy(?:ed|ment)|fde|"
                           r"applied ai|ai/ml|prompt|rag|automation|intelligent automation|nlp|conversational)\b", re.I)
ROLE = re.compile(r"engineer|developer|architect|scientist|lead|consultant|specialist|head|manager|founding|swe|builder", re.I)
TRACK_A_TECH = re.compile(r"\b(python|llms?|rag|langgraph|langchain|agentic|ai agents?|retrieval[- ]augmented|openai|claude|gemini|genai|generative ai)\b", re.I)
TRACK_B_PLATFORM = re.compile(r"\b(advent geneva|ss&c geneva|geneva|addepar|advent apx|apx|axys)\b", re.I)
TRACK_B_ANGLE = re.compile(r"\b(automation|automate|python|implementation|integration|data engineer(?:ing)?|developer|engineer|migration|conversion|etl|api)\b", re.I)
EXCLUDE_TITLE = re.compile(r"\b(business analyst|operations officer|file clerk|clerk|customer service|data entry|recruiter|sales(?! ?force)|account executive|"
                           r"intern|internship|junior|teacher|nurse|bookkeeper|staff accountant)\b", re.I)
CLEARANCE = re.compile(r"\b(security clearance|ts/sci|top secret|secret clearance|active clearance|clearance required|public trust)\b", re.I)


def classify_track(title, text):
    t = title or ""
    if TRACK_B_PLATFORM.search(t + " " + text[:4000]) and TRACK_B_ANGLE.search(t + " " + text[:4000]) and not re.search(r"geneva,? switzerland", t + " " + text[:300], re.I):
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
    rs = job.get("remote_scope")
    remote_ok = rs in ("us", "global")
    remote_msg = {"us": "remote US", "global": "remote (global; US eligible?)",
                  "onsite": "onsite/hybrid", "non_us": "remote outside US", "unknown": "remote not stated"}.get(rs, rs)
    if getattr(cfg, "remote_only", True):
        flag("remote", True if remote_ok else False, remote_msg)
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
        flag("employment", False, "part-time")
    if CLEARANCE.search(text):
        flag("clearance", False, f"requires '{CLEARANCE.search(text).group(0)}'")
    return ok, flags
