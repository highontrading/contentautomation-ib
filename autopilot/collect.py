"""Collect AI news from every source in config/sources.yaml, drop what was already
posted, group duplicates of the same story and rank what is left.

Writes work/candidates.json: a list of stories, best first, each with all the links
that cover it, so the caption can cite more than one source."""
import email.utils
import html
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests
import yaml

from . import ROOT, WORK, http, state

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
STOP = set("a an and are as at be by for from has have how in into is it its new of on or that the this to with will you your ai".split())


def _date(s):
    if not s:
        return None
    s = s.strip()
    try:
        return email.utils.parsedate_to_datetime(s).astimezone(timezone.utc)
    except Exception:
        pass
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)
    except Exception:
        return None


def _text(el, *names):
    for n in names:
        x = el.find(n)
        if x is not None:
            if x.text and x.text.strip():
                return x.text.strip()
            if x.get("href"):
                return x.get("href")
    return ""


def _clean(s):
    s = re.sub(r"<[^>]+>", " ", html.unescape(s or ""))
    return re.sub(r"\s+", " ", s).strip()


def parse_feed(xml_text, source):
    root = ET.fromstring(xml_text)
    ns = {"a": "http://www.w3.org/2005/Atom", "m": "http://search.yahoo.com/mrss/",
          "yt": "http://www.youtube.com/xml/schemas/2015"}
    items = root.findall(".//item") or root.findall(".//a:entry", ns)
    out = []
    for it in items:
        title = _clean(_text(it, "title", "{%s}title" % ns["a"]))
        link = _text(it, "link")
        if not link:
            l = it.find("{%s}link" % ns["a"])
            link = l.get("href") if l is not None else ""
        date = _date(_text(it, "pubDate", "{%s}published" % ns["a"], "{%s}updated" % ns["a"],
                           "{http://purl.org/dc/elements/1.1/}date"))
        summary = _clean(_text(it, "description", "{%s}summary" % ns["a"], "{%s}content" % ns["a"],
                               "{%s}group/{%s}description" % (ns["m"], ns["m"])))
        img = ""
        for tag in ("{%s}content" % ns["m"], "{%s}thumbnail" % ns["m"], "enclosure",
                    "{%s}group/{%s}thumbnail" % (ns["m"], ns["m"])):
            e = it.find(tag)
            if e is not None and e.get("url") and not e.get("url", "").endswith((".mp3", ".m4a")):
                img = e.get("url")
                break
        pub = source["name"]
        if source["name"] == "Google News":
            # Google News titles end with " - Publisher"; keep the publisher as the source.
            m = re.match(r"(.*) - ([^-]+)$", title)
            if m:
                title, pub = m.group(1).strip(), m.group(2).strip()
        if title and link:
            out.append({"title": title, "url": link.strip(), "date": date.isoformat() if date else None,
                        "summary": summary[:600], "image": img, "source": pub})
    return out


def fetch_rss(src):
    r = http.get(src["url"], headers={"User-Agent": UA}, timeout=20)
    r.raise_for_status()
    return parse_feed(r.content, src)


def fetch_youtube(src):
    src = dict(src, url="https://www.youtube.com/feeds/videos.xml?channel_id=" + src["channel_id"])
    items = fetch_rss(src)
    for i in items:
        i["video"] = i["url"]
    return items


def fetch_html_links(src):
    """For news pages without a feed: take article links, dates come from the article later."""
    r = http.get(src["url"], headers={"User-Agent": UA}, timeout=20)
    r.raise_for_status()
    base = re.match(r"https?://[^/]+", src["url"]).group(0)
    seen, out = set(), []
    for href in re.findall(r'href="(%s[a-z0-9][a-z0-9-]{6,})"' % re.escape(src["pattern"]), r.text):
        if href in seen:
            continue
        seen.add(href)
        slug = href.rstrip("/").split("/")[-1]
        out.append({"title": slug.replace("-", " ").capitalize(), "url": base + href, "date": None,
                    "summary": "", "image": "", "source": src["name"], "needs_detail": True})
    return out[:15]


def fetch_github(src):
    since = (datetime.now(timezone.utc) - timedelta(days=src.get("days", 7))).date().isoformat()
    out = []
    for q in src["query"].split(" OR "):
        r = http.get("https://api.github.com/search/repositories",
                     params={"q": f"{q.strip()} created:>{since} stars:>{src.get('min_stars', 300)}",
                             "sort": "stars", "order": "desc", "per_page": 10},
                     headers={"User-Agent": UA, "Accept": "application/vnd.github+json"}, timeout=20)
        r.raise_for_status()
        for repo in r.json().get("items", []):
            out.append({"title": f"{repo['full_name']}: {repo.get('description') or ''}".strip(": "),
                        "url": repo["html_url"], "date": repo["created_at"],
                        "summary": f"{repo['stargazers_count']} stars. {repo.get('description') or ''}",
                        "image": f"https://opengraph.githubassets.com/1/{repo['full_name']}", "source": "GitHub"})
    return out


def fetch_apify_x(src):
    token = os.environ.get("APIFY_TOKEN")
    if not token:
        raise RuntimeError("skipped: set the APIFY_TOKEN secret to read X")
    body = {"twitterHandles": src["handles"], "maxItems": src.get("max_items", 60), "sort": "Latest",
            "onlyVerifiedUsers": False, "start": (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()}
    r = http.post(f"https://api.apify.com/v2/acts/{src['actor']}/run-sync-get-dataset-items",
                  params={"token": token}, json=body, timeout=240)
    r.raise_for_status()
    out = []
    for t in r.json():
        if t.get("likeCount", 0) < src.get("min_likes", 0) or t.get("isRetweet"):
            continue
        media = (t.get("extendedEntities") or t.get("entities") or {}).get("media") or []
        vid = ""
        for m in media:
            vs = sorted((m.get("video_info") or {}).get("variants", []), key=lambda v: v.get("bitrate", 0))
            if vs:
                vid = vs[-1]["url"]
        author = (t.get("author") or {}).get("userName", "")
        out.append({"title": _clean(t.get("text", ""))[:200], "url": t.get("url") or t.get("twitterUrl"),
                    "date": (_date(t.get("createdAt")) or datetime.now(timezone.utc)).isoformat(),
                    "summary": _clean(t.get("text", "")), "image": media[0].get("media_url_https", "") if media else "",
                    "video": vid, "source": f"X @{author}", "likes": t.get("likeCount", 0)})
    return out


FETCHERS = {"rss": fetch_rss, "youtube": fetch_youtube, "github": fetch_github,
            "apify_x": fetch_apify_x, "html_links": fetch_html_links}


def _tokens(title):
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if w not in STOP and len(w) > 1}


def _same_story(a, b, rare):
    ta, tb = a["_tok"], b["_tok"]
    if not ta or not tb:
        return False
    shared = ta & tb
    j = len(shared) / len(ta | tb)
    # A rare word both titles use (a product name like "Skydive") is a strong signal.
    return j >= 0.34 or len(shared) >= 3 or (len(shared) >= 2 and bool(shared & rare))


def collect(max_age_hours=36, limit=25):
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config", "sources.yaml")))
    jobs = []
    for group, g in cfg.items():
        if not isinstance(g, dict) or "feeds" not in g:
            continue
        for f in g["feeds"]:
            jobs.append((group, g["weight"], f))

    report, items = [], []

    def run(job):
        group, w, f = job
        kind = f.get("kind", "rss")
        try:
            got = FETCHERS[kind](f)
            return job, got, None
        except Exception as e:
            return job, [], str(e)[:160]

    with ThreadPoolExecutor(8) as ex:
        for (group, w, f), got, err in ex.map(run, jobs):
            report.append({"source": f.get("name"), "group": group, "items": len(got), "error": err})
            for i in got:
                i["group"], i["weight"] = group, w
                items.append(i)

    posted = state.posted_index()
    now = datetime.now(timezone.utc)
    boost = [k.lower() for k in cfg.get("boost_keywords", [])]
    block = [k.lower() for k in cfg.get("block_keywords", [])]
    fresh = []
    for i in items:
        if state.is_posted(i, posted):
            continue
        txt = (i["title"] + " " + i.get("summary", "")).lower()
        if any(b in txt for b in block):
            continue
        d = _date(i["date"]) if i.get("date") else None
        age = (now - d).total_seconds() / 3600 if d else 12.0
        if age > max_age_hours or age < -2:
            continue
        i["age_h"] = round(age, 1)
        i["_tok"] = _tokens(i["title"])
        i["_kw"] = sum(1 for k in boost if k in txt)
        fresh.append(i)

    # Group the same story across sources.
    from collections import Counter
    df = Counter(t for i in fresh for t in i["_tok"])
    rare = {t for t, n in df.items() if n <= 6 and len(t) >= 5}
    stories = []
    for i in sorted(fresh, key=lambda x: -x["weight"]):
        for s in stories:
            if any(_same_story(x, i, rare) for x in s["items"][:6]):
                s["items"].append(i)
                break
        else:
            stories.append({"items": [i]})

    for s in stories:
        its = s["items"]
        lead = max(its, key=lambda x: ("news.google.com" not in x["url"], x["weight"], -x["age_h"]))
        n_sources = len({x["source"] for x in its})
        score = (max(x["weight"] for x in its) * 2 + min(n_sources, 5) * 1.5 + min(lead["_kw"], 4)
                 + max(0, 24 - min(x["age_h"] for x in its)) / 6 + (1 if any(x.get("video") for x in its) else 0)
                 + min(sum(x.get("likes", 0) for x in its) / 5000, 3))
        s.update({"id": state.story_id(lead["url"]), "title": lead["title"], "score": round(score, 2),
                  "sources": [{"name": x["source"], "url": x["url"], "title": x["title"], "date": x["date"],
                               "summary": x.get("summary", ""), "image": x.get("image", ""),
                               "video": x.get("video", "")} for x in sorted(its, key=lambda x: ("news.google.com" in x["url"], -x["weight"]))],
                  "newest_age_h": min(x["age_h"] for x in its)})
        del s["items"]
    stories.sort(key=lambda s: -s["score"])
    os.makedirs(WORK, exist_ok=True)
    out = {"generated": now.isoformat(), "feeds": report, "stories": stories[:limit]}
    json.dump(out, open(os.path.join(WORK, "candidates.json"), "w"), indent=1)
    return out
