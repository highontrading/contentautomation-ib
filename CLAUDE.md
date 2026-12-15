# Notes for Claude

* A scheduled autopilot run follows RUNBOOK.md exactly and posts at most one item.
* The brand rules are templates/BRAND.md. Keep templates/ in step with the brand kit in the
  project files (brand-kit/), which is the source of truth.
* Caption rules are enforced by autopilot/caption.py. Never publish a post that fails `lint`.
* Never print or commit IG_ACCESS_TOKEN, FB_PAGE_TOKEN or APIFY_TOKEN.
* Post records go only to the autopilot-log branch via `python -m autopilot sync push`.
