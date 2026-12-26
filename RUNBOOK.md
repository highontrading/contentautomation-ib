# Autopilot run: what each scheduled session does

Every scheduled run is one Claude Code cloud session that posts **one** item to
ideabro.ai on Instagram and the Ideabro AI Facebook Page. There is no approval step:
the run publishes on its own. Follow these steps in order and stop early when a step
says so. Work from the repo root.

## 0. Setup (about 20 seconds)

    pip install -q -r requirements.txt
    python -m autopilot sync pull    # loads data/posted.jsonl and posts/ from the autopilot-log branch
    python -m autopilot check        # must show ideabro.ai and the Ideabro AI Page

If `check` fails because a token is missing or expired, stop and report it. Never
print a token.

## 1. Should this run post?

    python -m autopilot today

Stop without posting when `ok_to_post` is false. If it shows `meta_api_error`, Meta is
blocking the API: report that one line and stop, do not retry. Otherwise it is false when the IST day's `daily_cap` is reached,
more than 90 of Instagram's 100 API posts per 24 hours are used, or the newest post is
younger than `min_gap_minutes` (config/schedule.yaml). In hourly mode the run also
stops quietly when nothing new and worth posting turned up since the last post: skipping
an hour is better than posting a repeat or a weak story.

## 2. Find the story

    python -m autopilot collect

This ranks fresh stories (last 36 hours) that are not on the account yet. Pick the
best one for the slot. Prefer, in order: a major launch or model release from an
official source, a big product update, funding or deal news over 100 million dollars,
a viral demo, a useful new tool or open source repo. Skip local news, stock market
pieces, opinion columns and anything that is only a rumour from one small site.
Before you choose, look at the last few captions on the account (`today` shows the
count, the log is data/posted.jsonl) so the same company does not appear twice in a row.

Then research the story properly: open the official announcement and at least one
independent news source with WebFetch, and get the facts right (names, numbers,
prices, availability, dates). Never invent a number or a quote.

## 3. Get the visuals (BRAND.md in templates/ is the rule book)

* Real visuals first: the article's og:image, official screenshots, official product
  photos, or official demo clips. Look for direct `.mp4` links in the announcement page
  source (Google, OpenAI, NVIDIA and others host them on their own CDN).
* YouTube downloads are blocked on cloud servers, so a YouTube-only clip cannot be
  used. X videos work when they come from the collector (Apify gives direct links).
* No usable photo? Generate a realistic image with Higgsfield (`generate_image`),
  describing the real product or scene. Never fake a screenshot of a real product UI.
* Nothing on the image may name the source, date or "verified". The source goes in
  the caption.

## 4. Write posts/YYYY-MM-DD/<story id>.json

The schema is at the top of autopilot/build.py. By format:

| Slot format | slides |
|---|---|
| single | 1 slide: `cover` with `"swipe": false` |
| carousel | `cover`, then 3 to 5 `card` slides (one fact each), then `end` |
| video_carousel | `cover`, then 2 to 4 `video` slides (clips 5 to 15 s), then `end` |
| reel | 1 slide: `reel`. Either one clip of 8 to 45 s with a hook line, or (most stories) `scenes`: 4 to 7 scenes of 3 to 6 s, each with one short line and a clip or a still image. Stills get a slow zoom, so a reel needs no video source. Set `"audio": true` on a clip only when it is an official clip |

**Choosing the format (hourly mode).** Reels come first: Sir wants more reels, and
`mix` gives them half of the day. Make a reel unless the story really reads better as
slides; a scene reel built from official images and screenshots is fine when there is no
clip. Otherwise pick what fits: a video carousel when there is a strong official clip, a carousel when there are several facts
or features to explain, a single post for one sharp headline (funding, a quote, a
number). Then balance the day: read today's formats in data/posted.jsonl and lean
toward whichever is furthest below its share in `mix` (config/schedule.yaml). Two reels
in a row is fine; never use any other format three times in a row. If a video carousel has no usable clip, make a
scene reel instead.

Headline (cover): 6 to 12 words, punchy, uppercase is automatic, put the 1 to 3 key
words in [brackets] so they get the white box. Card text: one or two short sentences,
key words in *asterisks* for bold.

### The caption (Sir's rules, checked by `lint`)

* Very detailed and professional, 900 to 1600 characters of body text, in short
  paragraphs separated by a blank line.
* Structure: a strong first line that states the news; what was announced and by
  whom; how it works and the key numbers; who can use it, when, and the price; why it
  matters; one closing line that invites a comment or a follow.
* Plain text only. No emojis, no dashes of any kind (use commas, periods or colons),
  no bullet points, no markdown, no hashtags in the body.
* `sources`: every outlet you used, official source first, as name and URL. The
  caption builder prints them at the end under "Sources:".
* `hashtags`: 3 to 5, no more, for example AI plus the company and product.

## 5. Check, build, look, publish

    python -m autopilot lint posts/<date>/<id>.json          # fix until it says OK
    python -m autopilot publish posts/<date>/<id>.json --dry-run

Open the rendered files in work/<id>/out (for videos, grab a frame with ffmpeg) and look
at them. Fix and rebuild if text overflows, a photo is cropped badly or a clip is black.
Then publish for real:

    python -m autopilot publish posts/<date>/<id>.json

It refuses a story that is already on the account and stops at the daily cap. If
Instagram fails, retry once; if it fails again, stop and report the error. Facebook
failures do not undo the Instagram post and are recorded in the log.

## 6. Save the record

    python -m autopilot sync push "Post: <headline>"

This commits only data/ and posts/ to the autopilot-log branch. Do not commit them to
any other branch and do not open a pull request for them. If the push is refused, carry
on: the live Instagram captions are the main "already posted" record, so nothing is
posted twice.

Report one line: the Instagram link, the Facebook link and the headline.
