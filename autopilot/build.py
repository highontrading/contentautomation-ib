"""Turn a post.json into Instagram-ready files using the brand templates.

post.json
{
  "id": "story id from candidates.json",
  "format": "single" | "carousel" | "reel",
  "story_title": "original headline, for the posted log",
  "slides": [
    {"layout": "cover", "img": "https://... or local path", "pos": "center 30%", "headline": "Words with [boxed] key words"},
    {"layout": "card",  "img": "https://...", "text": "One fact with *bold* words."},
    {"layout": "video", "text": "One fact.", "clip": {"src": "https://...mp4", "start": 0, "seconds": 10}},
    {"layout": "end"}
  ],
  "caption": "Detailed plain text caption body.",
  "sources": [{"name": "Google", "url": "https://..."}],
  "hashtags": ["AI", "GoogleAI"]
}
A reel is one slide (1080 x 1920), either one clip:
    {"layout": "reel", "text": "Hook line", "clip": {...}}
or a sequence of scenes, each with its own line and a clip OR a still image (stills get a
slow zoom, so a reel never needs a video source):
    {"layout": "reel", "scenes": [{"text": "Hook", "img": "https://...", "seconds": 4},
                                  {"text": "Fact", "clip": {"src": "https://...mp4", "start": 2}, "seconds": 6}]}
Output: work/<id>/out/01.jpg, 02.mp4, ... in slide order, plus work/<id>/manifest.json."""
import base64
import hashlib
import json
import mimetypes
import os
import shutil
import subprocess

from PIL import Image

from . import ROOT, WORK, http

TPL = os.path.join(ROOT, "templates")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
CHROME = shutil.which("google-chrome") or shutil.which("chromium") or "/opt/pw-browsers/chromium"


def _fetch(src, folder, kind):
    """Download a remote image or clip once. Local paths are copied."""
    if not src:
        return None
    if not src.startswith("http"):
        p = src if os.path.isabs(src) else os.path.join(ROOT, src)
        dst = os.path.join(folder, os.path.basename(p))
        if os.path.abspath(p) != os.path.abspath(dst):
            shutil.copy(p, dst)
        return dst
    h = hashlib.sha1(src.encode()).hexdigest()[:10]
    if kind == "clip" and any(d in src for d in ("youtube.com", "youtu.be", "x.com/", "twitter.com/")):
        dst = os.path.join(folder, f"clip-{h}.mp4")
        if not os.path.exists(dst):
            r = subprocess.run(["yt-dlp", "-q", "-f", "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
                                "--merge-output-format", "mp4", "-o", dst, src], capture_output=True, text=True)
            if r.returncode or not os.path.exists(dst):
                raise RuntimeError(f"could not download {src}: {r.stderr.strip()[-200:]}"
                                   " (YouTube blocks cloud servers; use a direct .mp4 from the official page)")
        return dst
    r = http.get(src, headers=UA, timeout=120)
    r.raise_for_status()
    ext = mimetypes.guess_extension((r.headers.get("content-type") or "").split(";")[0]) or os.path.splitext(src.split("?")[0])[1] or ".bin"
    if ext in (".jpe", ".jpeg"):
        ext = ".jpg"
    dst = os.path.join(folder, f"{kind}-{h}{ext}")
    open(dst, "wb").write(r.content)
    if kind == "img" and ext not in (".jpg", ".png"):
        im = Image.open(dst).convert("RGB")
        dst2 = os.path.splitext(dst)[0] + ".jpg"
        im.save(dst2, quality=95)
        dst = dst2
    return dst


def _render(job, folder, name):
    """Screenshot templates/post.html with the job data. Returns the PNG path."""
    w = job.get("w", 1080)
    h = job.get("h", 1920 if job.get("layout") == "reel" else 1350)
    data = base64.urlsafe_b64encode(json.dumps(job).encode()).decode()
    out = os.path.join(folder, name + ".png")
    subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--hide-scrollbars", "--disable-gpu",
                    f"--window-size={w},{h}", "--virtual-time-budget=2500", f"--screenshot={out}",
                    f"file://{folder}/post.html#{data}"], capture_output=True, timeout=120)
    if not os.path.exists(out):
        raise RuntimeError(f"Chrome did not render slide {name}")
    return out


def _has_audio(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    return bool(r.stdout.strip())


def _compose(card_png, clip, out, start=0, seconds=10, clip_y=560, keep_audio=False, height=1350):
    """Lay the clip over the black area of the card, below the text. Keeps the clip's
    aspect ratio: wide clips fill the width, tall clips are centred."""
    room = height - clip_y - (120 if height == 1350 else 140)
    vf = (f"[1:v]scale='if(gt(a,1080/{room}),1080,-2)':'if(gt(a,1080/{room}),-2,{room})',fps=30,setsar=1[v];"
          f"[0:v][v]overlay=(W-w)/2:{clip_y}:shortest=1,format=yuv420p[o]")
    cmd = ["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", card_png, "-ss", str(start), "-t", str(seconds), "-i", clip]
    audio = keep_audio and _has_audio(clip)
    if not audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
    cmd += ["-filter_complex", vf, "-map", "[o]", "-map", "1:a" if audio else "2:a", "-shortest",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "30", "-c:a", "aac", "-b:a", "128k",
            "-ar", "44100", "-movflags", "+faststart", out]
    subprocess.run(cmd, check=True, capture_output=True)
    return out


def _landscape(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        w, h = map(int, r.stdout.strip().split(",")[:2])
        return w > h
    except Exception:
        return True


def _still_clip(img, out, seconds, room):
    """Turn a still image into a clip with a slow push-in, sized to fit the clip area."""
    w, h = Image.open(img).size
    cw = 1080
    ch = min(room, int(cw * h / w) // 2 * 2)
    frames = int(seconds * 30)
    vf = (f"scale={cw * 2}:{ch * 2}:force_original_aspect_ratio=increase,crop={cw * 2}:{ch * 2},"
          f"zoompan=z='1+0.10*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={cw}x{ch}:fps=30")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", img, "-vf", vf, "-frames:v", str(frames),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", out],
                   check=True, capture_output=True)
    return out


def _reel_scenes(s, folder, name, out):
    """Build each scene (card + clip or animated still) and join them into one reel."""
    parts = []
    for j, sc in enumerate(s["scenes"], 1):
        sc = dict(sc)
        card = {"layout": "reel", "text": sc.get("text", ""), "clipY": sc.get("clipY", 780)}
        png = _render(card, folder, f"slide-{name}-{j}")
        secs = sc.get("seconds", 5)
        if sc.get("clip"):
            c = sc["clip"]
            src = _fetch(c.get("src"), folder, "clip")
            start, audio = c.get("start", 0), c.get("audio", False)
        elif sc.get("img"):
            src = _still_clip(_fetch(sc["img"], folder, "img"), os.path.join(folder, f"still-{name}-{j}.mp4"),
                              secs, 1920 - card["clipY"] - 140)
            start, audio = 0, False
        else:
            raise RuntimeError(f"reel scene {j} needs a clip or an img")
        parts.append(_compose(png, src, os.path.join(folder, f"scene-{name}-{j}.mp4"), start, secs,
                              card["clipY"], keep_audio=audio, height=1920))
    ins = sum((["-i", p] for p in parts), [])
    fc = "".join(f"[{i}:v][{i}:a]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=1[v][a]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "30", "-c:a", "aac", "-b:a", "128k",
                    "-movflags", "+faststart", out], check=True, capture_output=True)
    return out


def _jpg(png, out):
    Image.open(png).convert("RGB").save(out, quality=94, subsampling=0)
    return out


def build(post_path):
    post = json.load(open(post_path))
    pid = post.get("id") or os.path.basename(os.path.dirname(os.path.abspath(post_path)))
    folder = os.path.join(WORK, pid)
    out_dir = os.path.join(folder, "out")
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir, exist_ok=True)
    for f in ("post.html", "logo-white.png"):
        shutil.copy(os.path.join(TPL, f), folder)

    slides = post["slides"]
    total = len(slides)
    files = []
    for k, s in enumerate(slides, 1):
        name = f"{k:02d}"
        s = dict(s)
        lay = s.get("layout", "cover")
        if lay == "end":
            files.append(_jpg(os.path.join(TPL, "end-card.png"), os.path.join(out_dir, name + ".jpg")))
            continue
        if total > 1 and lay in ("video", "card"):
            s.setdefault("index", k)
            s.setdefault("total", total)
        if lay == "reel" and (s.get("scenes") or (s.get("img") and not s.get("clip"))):
            if not s.get("scenes"):
                s["scenes"] = [{"text": s.get("text", ""), "img": s["img"], "seconds": s.get("seconds", 8)}]
            files.append(_reel_scenes(s, folder, name, os.path.join(out_dir, name + ".mp4")))
            continue
        if s.get("img"):
            s["img"] = os.path.basename(_fetch(s["img"], folder, "img"))
        png = _render(s, folder, "slide-" + name)
        if lay in ("video", "reel"):
            c = s.get("clip") or {}
            clip = _fetch(c.get("src"), folder, "clip")
            if not clip:
                raise RuntimeError(f"slide {k} is a {lay} slide but has no clip")
            reel = lay == "reel"
            if reel and "clipY" not in s and _landscape(clip):
                s["clipY"] = 780  # centre a 16:9 clip on the 9:16 frame, text sits above it
                png = _render(s, folder, "slide-" + name)
            files.append(_compose(png, clip, os.path.join(out_dir, name + ".mp4"), c.get("start", 0),
                                  c.get("seconds", 30 if reel else 10), s.get("clipY", 660 if reel else 560),
                                  keep_audio=c.get("audio", reel), height=1920 if reel else 1350))
        else:
            files.append(_jpg(png, os.path.join(out_dir, name + ".jpg")))
    manifest = {"id": pid, "format": post.get("format"), "files": files}
    json.dump(manifest, open(os.path.join(folder, "manifest.json"), "w"), indent=1)
    return manifest
