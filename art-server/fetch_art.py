#!/usr/bin/env python3
"""Schilderij-server: downloads public-domain paintings in high resolution and prepares them for a 4K TV.

Runs in a container next to nginx (see compose.yml). The TV never stores the files: its screensaver
(ArtDream) fetches index.json and one picture at a time from nginx.

Source: The Metropolitan Museum of Art Open Access API (CC0, no key needed).
Every picture becomes a 3840x2160 JPEG: the painting whole, centred on a blurred, darkened copy of
itself, so nothing is cropped and there are no black bars.
"""
import json
import os
import random
import sys
import time
import urllib.parse
import urllib.request
from io import BytesIO

from PIL import Image, ImageFilter, ImageEnhance

OUT = os.environ.get("ART_DIR", "/art")
MAX_IMAGES = int(os.environ.get("ART_MAX", "250"))
PER_RUN = int(os.environ.get("ART_PER_RUN", "40"))
QUERIES = [q.strip() for q in os.environ.get("ART_QUERIES", "landscape,portrait,still life,sea,flowers,city").split(",") if q.strip()]
W, H = 3840, 2160
MET = "https://collectionapi.metmuseum.org/public/collection/v1"
UA = {"User-Agent": "schilderij-tv-art/1.0"}


def get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def met_candidates():
    ids = set()
    for q in QUERIES:
        # departmentId 11 = European Paintings; 21 = Modern and Contemporary Art is mostly not public domain.
        url = f"{MET}/search?hasImages=true&departmentId=11&q={urllib.parse.quote(q)}"
        try:
            ids.update(json.loads(get(url)).get("objectIDs") or [])
        except Exception as e:
            print("search failed", q, e, file=sys.stderr)
        time.sleep(0.5)
    ids = list(ids)
    random.shuffle(ids)
    return ids


def frame(img):
    img = img.convert("RGB")
    # Background: the painting itself, scaled to cover, blurred and darkened.
    s = max(W / img.width, H / img.height)
    bg = img.resize((max(W, int(img.width * s)), max(H, int(img.height * s))), Image.LANCZOS)
    left, top = (bg.width - W) // 2, (bg.height - H) // 2
    bg = bg.crop((left, top, left + W, top + H)).filter(ImageFilter.GaussianBlur(60))
    bg = ImageEnhance.Brightness(bg).enhance(0.35)
    # Foreground: the whole painting, as large as fits with a small margin.
    s = min(W * 0.94 / img.width, H * 0.92 / img.height)
    fg = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)
    bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
    return bg


def load_index():
    try:
        with open(os.path.join(OUT, "index.json")) as f:
            return json.load(f)
    except Exception:
        return []


def save_index(items):
    tmp = os.path.join(OUT, "index.json.tmp")
    with open(tmp, "w") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(OUT, "index.json"))


def run():
    os.makedirs(OUT, exist_ok=True)
    items = load_index()
    have = {i["id"] for i in items}
    added = 0
    for oid in met_candidates():
        if added >= PER_RUN or len(items) >= MAX_IMAGES:
            break
        key = f"met-{oid}"
        if key in have:
            continue
        try:
            o = json.loads(get(f"{MET}/objects/{oid}"))
            if not o.get("isPublicDomain") or not o.get("primaryImage"):
                continue
            if "Paintings" not in (o.get("classification") or ""):
                continue
            img = Image.open(BytesIO(get(o["primaryImage"], timeout=120)))
            if max(img.width, img.height) < 1800:  # too small to look good on a 4K panel
                continue
            name = f"{key}.jpg"
            frame(img).save(os.path.join(OUT, name), "JPEG", quality=90, optimize=True, progressive=True)
            items.append({"id": key, "file": name, "title": o.get("title", ""),
                          "artist": o.get("artistDisplayName", ""), "year": o.get("objectDate", ""),
                          "source": "The Met (CC0)"})
            have.add(key)
            added += 1
            save_index(items)
            print("added", key, o.get("title", "")[:60], flush=True)
        except Exception as e:
            print("skip", oid, e, file=sys.stderr, flush=True)
        time.sleep(1)  # be polite to the museum
    print(f"done: {added} new, {len(items)} total", flush=True)


if __name__ == "__main__":
    every = int(os.environ.get("ART_EVERY_HOURS", "24"))
    while True:
        run()
        if every <= 0:
            break
        time.sleep(every * 3600)
