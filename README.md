# ideabro.ai AI news autopilot

Posts AI news to **ideabro.ai** on Instagram and the **Ideabro AI** Facebook Page, fully
automatically, from scheduled Claude Code cloud sessions.

## How it works

Each scheduled run is one Claude session that follows [RUNBOOK.md](RUNBOOK.md) and posts one item:

1. **Collect**: `python -m autopilot collect` reads official AI blogs (OpenAI, Google, DeepMind,
   Anthropic, Hugging Face, NVIDIA), news sites (TechCrunch, The Verge, Ars Technica, Wired,
   Google News), Hacker News, Product Hunt, GitHub, official YouTube channels and, with an
   Apify token, X. It groups the same story across outlets, drops anything already posted
   and ranks the rest.
2. **Write**: Claude picks the best story for the slot, reads the original sources and
   writes the slides and a detailed caption (plain text, no emojis or dashes, sources at the
   end, at most 5 hashtags). `python -m autopilot lint` enforces those rules.
3. **Build**: `python -m autopilot build` renders the slides from the brand templates in
   `templates/` (copied from the brand kit) and composes video slides and reels with ffmpeg.
4. **Publish**: `python -m autopilot publish` posts to Instagram through the Graph API, then
   cross-posts to the Facebook Page. Images are hosted as temporary unpublished Page photos
   and videos use Instagram's resumable upload, so no Google Drive or other host is needed.
5. **Remember**: the post and `data/posted.jsonl` are saved to the `autopilot-log` branch.
   The live Instagram captions (their Sources lines) are the second record, so a story is
   never posted twice even if a log push fails.

## Config

* `config/sources.yaml`: feeds, weights, boost and block words.
* `config/schedule.yaml`: daily cap, posting slots (IST) and formats for phase 1 and phase 2.

## Secrets (cloud environment variables)

| Name | What |
|---|---|
| `IG_ACCESS_TOKEN` | Instagram token for ideabro.ai (set) |
| `FB_PAGE_TOKEN` | ideabro-bot system user token for the Page (set) |
| `APIFY_TOKEN` | optional, turns on X (Twitter) collection through Apify's tweet scraper |

## Commands

    pip install -r requirements.txt
    python -m autopilot check       # accounts and API quota
    python -m autopilot today       # posts today, cap, gap, ok_to_post
    python -m autopilot collect
    python -m autopilot lint    posts/<date>/<id>.json
    python -m autopilot publish posts/<date>/<id>.json --dry-run

## Troubleshooting

**`200/5258005: API access blocked.`** Meta has blocked the Ideabro AI app (or the
ideabro-bot system user), so every call fails, including reads, for both tokens. The
code cannot fix this. `today` reports `ok_to_post: false` and runs stop without posting.
Check, in this order:
1. developers.facebook.com, the Ideabro AI app: the dashboard banner and Alerts (bell
   icon). Complete any Data Use Checkup, policy fix or verification it asks for.
2. business.facebook.com/business-support-home, Ideabro AI portfolio: any restriction on
   the business, the app, the Page or the ideabro-bot system user, and request review.
3. Your own Facebook profile: Meta also blocks apps when the developer account needs a
   security check or two factor authentication.
Once it is lifted, `python -m autopilot check` works again and posting resumes on its own.

After a Facebook only failure, runs skip Facebook for 3 hours and keep posting to
Instagram (`facebook_skipped` in the log).
