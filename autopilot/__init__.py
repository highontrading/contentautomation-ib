"""ideabro.ai AI news autopilot: collect news, build branded posts, publish to Instagram and Facebook."""
import os

import requests
from requests.adapters import HTTPAdapter, Retry

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.environ.get("AUTOPILOT_WORK", os.path.join(ROOT, "work"))

http = requests.Session()
http.mount("https://", HTTPAdapter(max_retries=Retry(total=3, backoff_factor=1.5,
                                                     status_forcelist=[429, 500, 502, 503, 504],
                                                     allowed_methods=None)))
