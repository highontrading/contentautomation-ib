"""What has already been posted. Two records, merged:
1. data/posted.jsonl in this repo (written after every publish and committed by the run).
2. The live Instagram account: the last 60 captions, whose Sources lines hold the URLs.
   This one survives anything, even a run that failed to commit its log."""
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

from . import ROOT

LOG = os.path.join(ROOT, "data", "posted.jsonl")
_cache = None


def norm_url(u):
    p = urlsplit((u or "").strip())
    return (p.netloc.lower().removeprefix("www.") + p.path.rstrip("/")).lower()


def story_id(url):
    return hashlib.sha1(norm_url(url).encode()).hexdigest()[:12]


def _tok(t):
    stop = set("a an and are as at be by for from has have how in into is it its new of on or that the this to with will you your ai".split())
    return {w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if w not in stop and len(w) > 1}


def read_log():
    if not os.path.exists(LOG):
        return []
    return [json.loads(l) for l in open(LOG) if l.strip()]


def append_log(entry):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    entry = dict(entry, posted_at=datetime.now(timezone.utc).isoformat())
    with open(LOG, "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def posted_index(use_instagram=True):
    global _cache
    if _cache is not None:
        return _cache
    urls, titles = set(), []
    for e in read_log():
        for u in e.get("source_urls", []):
            urls.add(norm_url(u))
        titles.append(_tok(e.get("headline", "") + " " + e.get("story_title", "")))
    if use_instagram:
        try:
            from . import graph
            for m in graph.recent_media(60):
                cap = m.get("caption") or ""
                for u in re.findall(r"https?://\S+", cap):
                    urls.add(norm_url(u.rstrip(".,)")))
                titles.append(_tok(cap.split("\n")[0]))
        except Exception as e:  # no token or API down: the repo log still works
            print("note: could not read recent Instagram posts:", str(e)[:120])
    _cache = {"urls": urls, "titles": [t for t in titles if t]}
    return _cache


def is_posted(item, idx):
    if norm_url(item["url"]) in idx["urls"]:
        return True
    t = _tok(item["title"])
    for p in idx["titles"]:
        if t and p and len(t & p) / len(t | p) >= 0.5:
            return True
    return False


def posted_today(tz_offset_minutes=330):
    """Posts made since local midnight (IST by default), from the Instagram account itself."""
    from datetime import timedelta
    from . import graph
    now = datetime.now(timezone.utc) + timedelta(minutes=tz_offset_minutes)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(minutes=tz_offset_minutes)
    n = 0
    media = graph.recent_media(40)
    for m in media:
        ts = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        if ts >= midnight:
            n += 1
    last = None
    if media:
        ts = max(datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z") for m in media)  # pinned posts come first
        last = round((datetime.now(timezone.utc) - ts).total_seconds() / 60)
    return n, last


def facebook_paused(hours=3):
    """After a Facebook failure, skip Facebook for a few hours instead of failing every run.
    Returns a reason string while paused, else None."""
    from datetime import timedelta
    for e in reversed(read_log()):
        if e.get("facebook_url"):
            return None
        if e.get("facebook_error"):
            t = datetime.fromisoformat(e["posted_at"])
            if datetime.now(timezone.utc) - t < timedelta(hours=hours):
                return f"Facebook failed at {e['posted_at'][:16]}Z ({e['facebook_error'][:80]}); retrying after {hours}h"
            return None
    return None
