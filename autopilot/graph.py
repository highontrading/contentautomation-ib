"""Meta Graph API: publish to Instagram (ideabro.ai) and the Ideabro AI Facebook Page.

Media hosting without any third party:
* Images: uploaded to the Page as unpublished, temporary photos. Their fbcdn URL is
  public, Instagram fetches it, and the staging photo is deleted afterwards.
* Videos: sent straight to Instagram with resumable upload (rupload.facebook.com),
  and to Facebook as a normal file upload.

Secrets (environment): IG_ACCESS_TOKEN, FB_PAGE_TOKEN. Either can post to Instagram,
because the system user owns both assets."""
import os
import time

import requests

from . import http

V = os.environ.get("GRAPH_VERSION", "v24.0")
G = f"https://graph.facebook.com/{V}"
IG_USER = os.environ.get("IG_USER_ID", "17841475904525746")
PAGE = os.environ.get("FB_PAGE_ID", "1474222755779099")


class GraphError(RuntimeError):
    code = None


class UploadError(GraphError):
    """Instagram did not receive the video file. Nothing is live; a fresh container is safe."""


RATE_LIMIT_CODES = {4, 17, 32, 613}


def _ig_token():
    t = os.environ.get("IG_ACCESS_TOKEN") or os.environ.get("FB_PAGE_TOKEN")
    if not t:
        raise GraphError("IG_ACCESS_TOKEN is not set in this environment")
    return t


_page_token = None


def page_token():
    global _page_token
    if _page_token:
        return _page_token
    sys_token = os.environ.get("FB_PAGE_TOKEN")
    if not sys_token:
        raise GraphError("FB_PAGE_TOKEN is not set in this environment")
    d = _check(http.get(f"{G}/{PAGE}", params={"fields": "access_token", "access_token": sys_token}, timeout=30))
    _page_token = d.get("access_token") or sys_token
    return _page_token


def _check(r):
    try:
        d = r.json()
    except Exception:
        raise GraphError(f"HTTP {r.status_code}: {r.text[:300]}")
    if "error" in d:
        e = d["error"]
        err = GraphError(f"{e.get('code')}/{e.get('error_subcode')}: {e.get('message')} {e.get('error_user_msg', '')}".strip())
        err.code = e.get("code")
        raise err
    return d


# ---------- reading ----------

def recent_media(n=40):
    d = _check(http.get(f"{G}/{IG_USER}/media", params={"fields": "caption,timestamp,permalink,media_type",
                                                          "limit": n, "access_token": _ig_token()}, timeout=30))
    return d.get("data", [])


def publishing_limit():
    d = _check(http.get(f"{G}/{IG_USER}/content_publishing_limit",
                        params={"fields": "quota_usage,config", "access_token": _ig_token()}, timeout=30))
    x = (d.get("data") or [{}])[0]
    return {"used": x.get("quota_usage", 0), "limit": (x.get("config") or {}).get("quota_total", 100)}


def whoami():
    ig = _check(http.get(f"{G}/{IG_USER}", params={"fields": "username,followers_count,media_count",
                                                    "access_token": _ig_token()}, timeout=30))
    pg = _check(http.get(f"{G}/{PAGE}", params={"fields": "name", "access_token": page_token()}, timeout=30))
    return {"instagram": ig, "facebook_page": pg, "quota": publishing_limit()}


# ---------- hosting ----------

def host_image(path):
    """Upload as an unpublished, temporary Page photo. Returns (public_url, photo_id)."""
    with open(path, "rb") as f:
        d = _check(http.post(f"{G}/{PAGE}/photos", files={"source": f},
                             data={"published": "false", "temporary": "true", "access_token": page_token()}, timeout=120))
    pid = d["id"]
    imgs = _check(http.get(f"{G}/{pid}", params={"fields": "images", "access_token": page_token()}, timeout=30))["images"]
    best = max(imgs, key=lambda i: i.get("width", 0))
    return best["source"], pid


def delete(obj_id):
    try:
        http.delete(f"{G}/{obj_id}", params={"access_token": page_token()}, timeout=30)
    except Exception:
        pass


# ---------- Instagram ----------

def _wait(container, timeout=600, video=False):
    """Poll until the container is ready: 5 s apart at first, slowing to 30 s, to spare the
    app's request limit. For videos, also read video_status: when the upload itself failed,
    status_code stays IN_PROGRESS forever and only uploading_phase shows the error."""
    fields = "status_code,status" + (",video_status" if video else "")
    t0, delay, s = time.time(), 5, None
    while True:
        pause = delay
        try:
            d = _check(http.get(f"{G}/{container}", params={"fields": fields, "access_token": _ig_token()}, timeout=30))
        except GraphError as e:
            if e.code not in RATE_LIMIT_CODES:
                raise
            d, pause = {}, 60  # the upload is unaffected, so wait for the limit to ease
        s = d.get("status_code") or s
        if s in ("FINISHED", "PUBLISHED"):
            return
        up = (d.get("video_status") or {}).get("uploading_phase") or {}
        if up.get("status") == "error":
            raise UploadError(f"Instagram did not receive the video for {container} "
                              f"({up.get('bytes_transferred')} bytes): {up.get('errors')}")
        if s in ("ERROR", "EXPIRED"):
            raise GraphError(f"Instagram could not process media {container}: {d.get('status')}")
        if time.time() - t0 + pause > timeout:
            raise GraphError(f"Instagram media {container} still {s} after {round(time.time() - t0)}s")
        time.sleep(pause)
        delay = min(delay * 1.5, 30)


def ig_image(path, caption=None, carousel_item=False):
    url, pid = host_image(path)
    data = {"image_url": url, "access_token": _ig_token()}
    if carousel_item:
        data["is_carousel_item"] = "true"
    elif caption:
        data["caption"] = caption
    c = _check(http.post(f"{G}/{IG_USER}/media", data=data, timeout=60))["id"]
    _wait(c)
    return c, pid


UPLOAD_ATTEMPTS = 2


def _upload(container, path):
    """Send the file once. Plain requests, not the shared session, whose automatic retries
    would silently send the file again to the same container."""
    try:
        with open(path, "rb") as f:
            r = requests.post(f"https://rupload.facebook.com/ig-api-upload/{V}/{container}", data=f,
                              headers={"Authorization": f"OAuth {_ig_token()}", "offset": "0",
                                       "file_size": str(os.path.getsize(path))}, timeout=600)
    except requests.RequestException as e:
        raise UploadError(f"upload to {container} broke off: {type(e).__name__}")
    try:
        ok = r.json().get("success") is True
    except ValueError:
        ok = False
    if not ok:  # failures come back as {"debug_info": ...}, without an "error" key
        raise UploadError(f"upload to {container} refused: HTTP {r.status_code} {r.text[:300]}")


def ig_video(path, caption=None, carousel_item=False, reel=True, cover_offset_ms=None, share_to_feed=True):
    data = {"upload_type": "resumable", "access_token": _ig_token()}
    if carousel_item:
        data.update(media_type="VIDEO", is_carousel_item="true")
    else:
        data.update(media_type="REELS", share_to_feed="true" if share_to_feed else "false")
        if caption:
            data["caption"] = caption
        if cover_offset_ms is not None:
            data["thumb_offset"] = str(cover_offset_ms)
    for attempt in range(1, UPLOAD_ATTEMPTS + 1):
        c = _check(http.post(f"{G}/{IG_USER}/media", data=data, timeout=60))["id"]
        try:
            _upload(c, path)
            _wait(c, video=True)
            return c
        except UploadError as e:
            print(f"Video upload {attempt} of {UPLOAD_ATTEMPTS} failed: {e}")
            if attempt == UPLOAD_ATTEMPTS:
                raise
            time.sleep(15)


def ig_publish(container):
    d = _check(http.post(f"{G}/{IG_USER}/media_publish", data={"creation_id": container, "access_token": _ig_token()}, timeout=120))
    mid = d["id"]
    link = _check(http.get(f"{G}/{mid}", params={"fields": "permalink", "access_token": _ig_token()}, timeout=30)).get("permalink")
    return mid, link


def ig_post(slides, caption):
    """slides: list of local paths (.png/.jpg/.mp4). One slide = single post or reel; 2 to 20 = carousel."""
    staged = []
    try:
        if len(slides) == 1:
            p = slides[0]
            if p.endswith(".mp4"):
                c = ig_video(p, caption=caption)
            else:
                c, pid = ig_image(p, caption=caption)
                staged.append(pid)
            return ig_publish(c)
        kids = []
        for p in slides[:20]:
            if p.endswith(".mp4"):
                kids.append(ig_video(p, carousel_item=True))
            else:
                c, pid = ig_image(p, carousel_item=True)
                kids.append(c)
                staged.append(pid)
        c = _check(http.post(f"{G}/{IG_USER}/media", data={"media_type": "CAROUSEL", "children": ",".join(kids),
                                                             "caption": caption, "access_token": _ig_token()}, timeout=60))["id"]
        _wait(c)
        return ig_publish(c)
    finally:
        for pid in staged:
            delete(pid)


# ---------- Facebook Page ----------

def fb_post(slides, caption):
    """Images become a photo or multi photo post. A reel becomes a Page video.
    Pages cannot mix photos and videos in one post, so a video carousel goes to
    Facebook as a multi photo post of its still slides (cover, cards, end card)."""
    vids = [p for p in slides if p.endswith(".mp4")]
    imgs = [p for p in slides if not p.endswith(".mp4")]
    if len(slides) == 1 and vids:
        with open(vids[0], "rb") as f:
            d = _check(http.post(f"https://graph-video.facebook.com/{V}/{PAGE}/videos", files={"source": f},
                                 data={"description": caption, "access_token": page_token()}, timeout=900))
        return d["id"], f"https://www.facebook.com/{d['id']}"
    if len(imgs) == 1:
        with open(imgs[0], "rb") as f:
            d = _check(http.post(f"{G}/{PAGE}/photos", files={"source": f},
                                 data={"message": caption, "access_token": page_token()}, timeout=120))
        return d.get("post_id", d["id"]), f"https://www.facebook.com/{d.get('post_id', d['id'])}"
    ids = []
    for p in imgs[:10]:
        with open(p, "rb") as f:
            ids.append(_check(http.post(f"{G}/{PAGE}/photos", files={"source": f},
                                        data={"published": "false", "access_token": page_token()}, timeout=120))["id"])
    data = {"message": caption, "access_token": page_token()}
    for k, i in enumerate(ids):
        data[f"attached_media[{k}]"] = '{"media_fbid":"%s"}' % i
    d = _check(http.post(f"{G}/{PAGE}/feed", data=data, timeout=120))
    return d["id"], f"https://www.facebook.com/{d['id']}"
