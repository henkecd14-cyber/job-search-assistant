"""Dedupe: (1) canonical URL / source id, (2) normalized company|title key, (3) fuzzy title within the same company."""
from difflib import SequenceMatcher
from .normalize import canonical_url, dedupe_key, norm_company, norm_title


def same_job(a, b, threshold=0.88):
    if a["canonical_url"] and a["canonical_url"] == b["canonical_url"]:
        return True
    ca, cb = norm_company(a["company"]), norm_company(b["company"])
    if not ca or ca != cb:
        return False
    ta, tb = norm_title(a["title"]), norm_title(b["title"])
    return ta == tb or SequenceMatcher(None, ta, tb).ratio() >= threshold


def group(records):
    """records: list of dicts (normalized). Returns list of clusters (lists of records)."""
    clusters, by_url, by_key = [], {}, {}
    for r in records:
        r.setdefault("canonical_url", canonical_url(r["url"]))
        r.setdefault("dedupe_key", dedupe_key(r["company"], r["title"]))
        idx = by_url.get(r["canonical_url"])
        if idx is None and r.get("alias_url"):
            idx = by_url.get(r["alias_url"])
        if idx is None:
            idx = by_key.get(r["dedupe_key"]) if norm_company(r["company"]) else None
        if idx is None:
            for i, c in enumerate(clusters):
                if same_job(c[0], r):
                    idx = i
                    break
        if idx is None:
            clusters.append([r])
            idx = len(clusters) - 1
        else:
            clusters[idx].append(r)
        by_url[r["canonical_url"]] = idx
        if r.get("alias_url"):
            by_url[r["alias_url"]] = idx
        by_key.setdefault(r["dedupe_key"], idx)
    return clusters


def merge(cluster):
    """Pick the richest record as primary; union sources; keep every sighting."""
    primary = max(cluster, key=lambda r: (len(r.get("description") or ""), r.get("pay_max") is not None, r["source"] != "dice_gmail"))
    m = dict(primary)
    m["sources"] = sorted({r["source"] for r in cluster})
    m["sightings"] = [{"source": r["source"], "source_id": r["source_id"], "url": r["url"]} for r in cluster]
    m["sent_to_me"] = any(r.get("sent_to_me") for r in cluster)
    m["locations"] = sorted({r["location"] for r in cluster if r.get("location")})
    for k in ("pay_min", "pay_max", "pay_unit", "pay_annual"):
        if m.get("pay_max") is None:
            alt = next((r for r in cluster if r.get("pay_max") is not None), None)
            if alt:
                m.update({kk: alt[kk] for kk in ("pay_min", "pay_max", "pay_unit", "pay_annual")})
    if m.get("remote_scope") != "us" and any(r.get("remote_scope") == "us" for r in cluster):
        m["remote_scope"] = "us"
    return m
