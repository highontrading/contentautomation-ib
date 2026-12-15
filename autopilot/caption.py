"""Caption rules for ideabro.ai, from Sir:
* Detailed and professional. It explains everything in the post.
* Plain text. No emojis, no dashes (em dash, en dash, spaced hyphen or hyphen bullets).
  Hyphens inside a name such as GPT-5 or open-weight are allowed.
* Sources at the end, then at most 5 hashtags.

A caption is assembled from post.json as:
    body paragraphs
    (blank line)
    Sources:
    Name: https://...
    (blank line)
    #tag1 #tag2 ...
"""
import re

MAX_LEN = 2200          # Instagram limit
MIN_BODY = 600          # "very detailed"
MAX_TAGS = 5

EMOJI = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF⬀-⯿️‍←-⇿⌀-⏿✀-➿]")
DASHES = re.compile(r"[‒–—―−]|\s-\s|^\s*-|--|\s-$", re.M)


def build(post):
    body = post["caption"].strip()
    srcs = post.get("sources", [])
    tags = [t if t.startswith("#") else "#" + t for t in post.get("hashtags", [])]
    parts = [body]
    if srcs:
        lines = ["Sources:"] + [f"{s['name']}: {s['url']}" if s.get("url") else s["name"] for s in srcs]
        parts.append("\n".join(lines))
    if tags:
        parts.append(" ".join(tags))
    return "\n\n".join(parts)


def lint(post):
    """Return a list of problems. Empty list = OK to publish."""
    errs = []
    body = (post.get("caption") or "").strip()
    full = build(post)
    no_urls = re.sub(r"https?://\S+", "", full)
    if len(body) < MIN_BODY:
        errs.append(f"caption body is {len(body)} characters; write at least {MIN_BODY} so it explains the post in detail")
    if len(full) > MAX_LEN:
        errs.append(f"caption is {len(full)} characters; Instagram allows {MAX_LEN}")
    e = EMOJI.findall(full)
    if e:
        errs.append(f"remove emojis/symbols: {''.join(sorted(set(e)))}")
    d = DASHES.findall(no_urls)
    if d:
        errs.append(f"remove dashes ({len(d)} found); use a comma, period or colon instead")
    tags = post.get("hashtags", [])
    if len(tags) > MAX_TAGS:
        errs.append(f"{len(tags)} hashtags; use at most {MAX_TAGS}")
    if re.search(r"#\w", body):
        errs.append("hashtags belong in the hashtags list, not in the caption body")
    if not post.get("sources"):
        errs.append("add at least one source (name and URL)")
    if "•" in full or re.search(r"^\s*[*•]", full, re.M):
        errs.append("no bullet symbols; write in sentences")
    if re.search(r"[*_]{2}|`", full):
        errs.append("no markdown formatting; Instagram shows it literally")
    return errs
