#!/usr/bin/env python3
"""Schilderij-server: downloads public-domain paintings in high resolution and prepares them for a 4K TV.

Runs in a container next to nginx (see compose.yml). The TV never stores the files: its screensaver
(ArtDream) fetches index.json and one picture at a time from nginx.

Sources (no API keys needed), mixed by ART_SOURCES:
  art    The Metropolitan Museum of Art Open Access, European Paintings (CC0)
  space  NASA Image and Video Library: Hubble, Webb, nebulae, galaxies (public domain)
  earth  NASA Image and Video Library: Earth from the ISS and from orbit (public domain)
Every picture becomes a 3840x2160 JPEG. Pictures close to 16:9 fill the screen; others are shown whole
on a blurred, darkened copy of themselves, so nothing important is cropped and there are no black bars.
Besides index.json (everything) the server writes index-<kind>.json per source, for one theme only.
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
SOURCES = [x.strip() for x in os.environ.get("ART_SOURCES", "art,space,earth").split(",") if x.strip()]
NASA_QUERIES = {
    "space": ["hubble galaxy", "webb nebula", "james webb space telescope", "hubble nebula", "star cluster", "carina nebula"],
    "earth": ["earth from space station", "earth observation", "aurora from space", "earth limb", "blue marble"],
}
NASA = "https://images-api.nasa.gov"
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
    # Close to 16:9: fill the screen.
    if abs(img.width / img.height - W / H) < 0.18:
        s = max(W / img.width, H / img.height)
        img = img.resize((max(W, round(img.width * s)), max(H, round(img.height * s))), Image.LANCZOS)
        left, top = (img.width - W) // 2, (img.height - H) // 2
        return img.crop((left, top, left + W, top + H))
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


def nasa_candidates(kind):
    out = []
    for q in NASA_QUERIES[kind]:
        url = f"{NASA}/search?media_type=image&q={urllib.parse.quote(q)}"
        try:
            for it in json.loads(get(url))["collection"]["items"]:
                d = (it.get("data") or [{}])[0]
                out.append((d.get("nasa_id"), d.get("title", ""), d.get("date_created", "")[:4], it.get("href")))
        except Exception as e:
            print("nasa search failed", q, e, file=sys.stderr)
        time.sleep(0.5)
    random.shuffle(out)
    return out


def nasa_original(manifest_url):
    files = json.loads(get(manifest_url))
    for f in files:  # the original upload, else the largest JPEG offered
        if "~orig." in f and f.lower().endswith((".jpg", ".jpeg", ".png", ".tif", ".tiff")):
            return f.replace("http://", "https://")
    for f in files:
        if "~large." in f:
            return f.replace("http://", "https://")
    return None


def add(items, have, key, kind, img, title, artist, year, source):
    if max(img.width, img.height) < 1800:  # too small to look good on a 4K panel
        return False
    name = f"{key}.jpg"
    frame(img).save(os.path.join(OUT, name), "JPEG", quality=90, optimize=True, progressive=True)
    items.append({"id": key, "kind": kind, "file": name, "title": title, "artist": artist,
                  "year": year, "source": source})
    have.add(key)
    save_index(items)
    print("added", key, title[:60], flush=True)
    return True


def fetch_art(items, have, budget):
    added = 0
    for oid in met_candidates():
        if added >= budget:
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
            if add(items, have, key, "art", img, o.get("title", ""), o.get("artistDisplayName", ""),
                   o.get("objectDate", ""), "The Met (CC0)"):
                added += 1
        except Exception as e:
            print("skip", oid, e, file=sys.stderr, flush=True)
        time.sleep(1)  # be polite to the museum
    return added


def fetch_nasa(items, have, budget, kind):
    added = 0
    for nid, title, year, manifest in nasa_candidates(kind):
        if added >= budget:
            break
        key = f"nasa-{nid}"
        if not nid or not manifest or key in have:
            continue
        try:
            src = nasa_original(manifest)
            if not src:
                continue
            Image.MAX_IMAGE_PIXELS = 400_000_000  # Hubble/Webb originals are huge
            img = Image.open(BytesIO(get(src, timeout=300)))
            img.draft("RGB", (W * 2, H * 2))
            if add(items, have, key, kind, img, title, "NASA", year, "NASA (public domain)"):
                added += 1
        except Exception as e:
            print("skip", nid, e, file=sys.stderr, flush=True)
        time.sleep(1)
    return added


def run():
    os.makedirs(OUT, exist_ok=True)
    items = load_index()
    for i in items:
        i.setdefault("kind", "art")
    have = {i["id"] for i in items}
    room = max(0, MAX_IMAGES - len(items))
    budget = min(PER_RUN, room) // max(1, len(SOURCES))
    added = 0
    for kind in SOURCES:
        if kind == "art":
            added += fetch_art(items, have, budget)
        elif kind in NASA_QUERIES:
            added += fetch_nasa(items, have, budget, kind)
    for kind in {i["kind"] for i in items}:
        sub = [i for i in items if i["kind"] == kind]
        tmp = os.path.join(OUT, f"index-{kind}.json.tmp")
        with open(tmp, "w") as f:
            json.dump(sub, f, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(OUT, f"index-{kind}.json"))
    print(f"done: {added} new, {len(items)} total", flush=True)


if __name__ == "__main__":
    every = int(os.environ.get("ART_EVERY_HOURS", "24"))
    while True:
        run()
        if every <= 0:
            break
        time.sleep(every * 3600)
