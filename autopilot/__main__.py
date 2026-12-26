"""Command line for the autopilot. Run from the repo root:

  python -m autopilot check                 tokens, accounts and today's API quota
  python -m autopilot collect               fetch and rank news into work/candidates.json
  python -m autopilot lint posts/x/post.json    check the caption rules
  python -m autopilot build posts/x/post.json   render slides and clips into work/<id>/out
  python -m autopilot publish posts/x/post.json [--dry-run] [--no-facebook] [--force]
  python -m autopilot today                 posts made today (IST) and the daily cap
  python -m autopilot sync pull | push "message"   load or save data/ and posts/ on the autopilot-log branch
"""
import argparse
import json
import os
import sys

import yaml

from . import ROOT, WORK, build, caption, collect, graph, state, sync


def _schedule():
    return yaml.safe_load(open(os.path.join(ROOT, "config", "schedule.yaml")))


def cmd_check(a):
    print(json.dumps(graph.whoami(), indent=1))


def cmd_collect(a):
    out = collect.collect(max_age_hours=a.hours)
    bad = [f for f in out["feeds"] if f["error"]]
    print(f"{len(out['stories'])} new stories from {len(out['feeds']) - len(bad)} working feeds")
    for f in bad:
        print(f"  feed skipped: {f['source']}: {f['error']}")
    for s in out["stories"][: a.top]:
        srcs = ", ".join(sorted({x["name"] for x in s["sources"]}))
        vid = " [video]" if any(x.get("video") for x in s["sources"]) else ""
        print(f"{s['score']:6.2f}  {s['id']}  {s['newest_age_h']:>4}h  {s['title'][:90]}{vid}\n        {srcs}  {s['sources'][0]['url']}")


def cmd_lint(a):
    post = json.load(open(a.post))
    errs = caption.lint(post)
    if errs:
        print("Caption problems:\n  " + "\n  ".join(errs))
        sys.exit(1)
    print("Caption OK\n\n" + caption.build(post))


def cmd_build(a):
    print(json.dumps(build.build(a.post), indent=1))


def cmd_today(a):
    sch = _schedule()
    try:
        graph.whoami()
    except graph.GraphError as e:  # e.g. 200/5258005 "API access blocked": no point going further
        print(json.dumps({"ok_to_post": False, "meta_api_error": str(e)[:200],
                          "fix": "Meta has blocked the app or tokens; Sir must fix it in Meta (see README, Troubleshooting)"}))
        return
    n, last = state.posted_today()
    q = graph.publishing_limit()
    ok = n < sch["daily_cap"] and q["used"] <= 90 and (last is None or last >= sch["min_gap_minutes"])
    print(json.dumps({"posted_today_ist": n, "daily_cap": sch["daily_cap"], "minutes_since_last_post": last,
                      "min_gap_minutes": sch["min_gap_minutes"], "api_quota_24h": q, "ok_to_post": ok}))


def cmd_publish(a):
    post = json.load(open(a.post))
    errs = caption.lint(post)
    if errs:
        sys.exit("Not publishing, caption problems:\n  " + "\n  ".join(errs))
    text = caption.build(post)
    sched = _schedule()
    if not a.force:
        if any(state.is_posted({"url": s["url"], "title": post.get("story_title", "")}, state.posted_index())
               for s in post["sources"] if s.get("url")):
            sys.exit("Not publishing: this story is already on the account (use --force to override)")
        if not a.dry_run and state.posted_today()[0] >= sched["daily_cap"]:
            sys.exit(f"Not publishing: daily cap of {sched['daily_cap']} reached")
    m = build.build(a.post)
    files = m["files"]
    if a.dry_run:
        print("DRY RUN, nothing posted. Files:\n  " + "\n  ".join(files) + "\n\nCaption:\n" + text)
        return
    result = {"id": m["id"], "format": post.get("format"), "headline": next((s.get("headline", "") for s in post["slides"] if s.get("headline")), ""),
              "story_title": post.get("story_title", ""), "source_urls": [s["url"] for s in post["sources"] if s.get("url")]}
    ig_id, ig_link = graph.ig_post(files, text)
    result.update(instagram_id=ig_id, instagram_url=ig_link)
    print("Instagram:", ig_link)
    fb_pause = state.facebook_paused(hours=3)
    if fb_pause:
        result["facebook_skipped"] = fb_pause
        print("Facebook skipped:", fb_pause)
    elif sched.get("facebook", True) and not a.no_facebook:
        try:
            fb_id, fb_link = graph.fb_post(files, text)
            result.update(facebook_id=fb_id, facebook_url=fb_link)
            print("Facebook:", fb_link)
        except Exception as e:  # Instagram is live already; never fail the run for Facebook
            result["facebook_error"] = str(e)[:300]
            print("Facebook failed:", e)
    state.append_log(result)
    json.dump(result, open(os.path.join(WORK, m["id"], "result.json"), "w"), indent=1)


def cmd_sync(a):
    if a.action == "pull":
        sync.pull()
    else:
        sync.push(a.message or "Update autopilot log")


def main():
    p = argparse.ArgumentParser(prog="autopilot")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").set_defaults(f=cmd_check)
    c = sub.add_parser("collect")
    c.add_argument("--hours", type=float, default=36)
    c.add_argument("--top", type=int, default=15)
    c.set_defaults(f=cmd_collect)
    for name, f in (("lint", cmd_lint), ("build", cmd_build)):
        x = sub.add_parser(name)
        x.add_argument("post")
        x.set_defaults(f=f)
    x = sub.add_parser("publish")
    x.add_argument("post")
    x.add_argument("--dry-run", action="store_true")
    x.add_argument("--no-facebook", action="store_true")
    x.add_argument("--force", action="store_true")
    x.set_defaults(f=cmd_publish)
    sub.add_parser("today").set_defaults(f=cmd_today)
    x = sub.add_parser("sync")
    x.add_argument("action", choices=["pull", "push"])
    x.add_argument("message", nargs="?")
    x.set_defaults(f=cmd_sync)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
