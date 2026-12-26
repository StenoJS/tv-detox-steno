#!/usr/bin/env python3
"""Schilderij-server: downloads public-domain paintings in high resolution and prepares them for a 4K TV.

Runs in a container next to nginx (see compose.yml). The TV never stores the files: its screensaver
(ArtDream) fetches index.json and one picture at a time from nginx.

Sources (no API keys needed), mixed by ART_SOURCES:
  art    Art Institute of Chicago, public-domain paintings (CC0), up to 3000 px wide
         (The Met's search API answers 410 Gone since late 2026.)
  space  NASA Image and Video Library: Hubble, Webb, nebulae, galaxies (public domain)
  earth  NASA Image and Video Library: Earth from the ISS and from orbit (public domain)
  pokemon  Official Pokemon artwork via the PokeAPI sprites repository (for home use only), on a
           backdrop in the Pokemon's own colour; capped separately by ART_POKEMON_MAX
  friends  Scenes from a TV series via TMDB (backdrops and episode stills, home use only). Needs
           TMDB_API_KEY (a v3 key or a v4 read token); without it the theme is skipped. More series:
           ART_TMDB_SHOWS="friends:1668,office:2316" (theme name : TMDB series id). Capped per theme by
           ART_TMDB_MAX / ART_TMDB_PER_RUN.
Every picture becomes a 3840x2160 JPEG. Pictures close to 16:9 fill the screen; others are shown whole
on a blurred, darkened copy of themselves, so nothing important is cropped and there are no black bars.
Besides index.json (everything except pokemon and the TMDB series) the server writes index-<kind>.json per source, for one
theme only. Pokemon show only where a TV picks that theme. items.json is the full list the server keeps.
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
    "space": ["galaxy", "nebula", "spiral galaxy", "star forming region", "supernova remnant", "star cluster",
              "planetary nebula", "saturn", "jupiter"],
    "earth": ["earth observation", "aurora", "earth limb", "night lights earth", "sunrise earth"],
}
NASA = "https://images-api.nasa.gov"
POKEMON_MAX = int(os.environ.get("ART_POKEMON_MAX", "400"))
POKEMON_PER_RUN = int(os.environ.get("ART_POKEMON_PER_RUN", "60"))
POKEAPI = "https://pokeapi.co/api/v2"
TMDB = "https://api.themoviedb.org/3"
TMDB_KEY = os.environ.get("TMDB_API_KEY", "").strip()
TMDB_SHOWS = {}
for _pair in os.environ.get("ART_TMDB_SHOWS", "friends:1668").split(","):
    if ":" in _pair:
        _name, _id = _pair.split(":", 1)
        TMDB_SHOWS[_name.strip()] = int(_id)
TMDB_MAX = int(os.environ.get("ART_TMDB_MAX", "400"))
TMDB_PER_RUN = int(os.environ.get("ART_TMDB_PER_RUN", "60"))
# Themes that only show where a TV picks them, never in "all" (index.json).
PERSONAL = {"pokemon"} | set(TMDB_SHOWS)
POKE_ART = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/other/official-artwork/{}.png"
W, H = 3840, 2160
AIC = "https://api.artic.edu/api/v1"
UA = {"User-Agent": "schilderij-tv-art/1.0", "AIC-User-Agent": "schilderij-tv-art (home use)"}


def get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def aic_candidates():
    out, seen = [], set()
    for q in QUERIES:
        url = (f"{AIC}/artworks/search?q={urllib.parse.quote(q)}&query[term][is_public_domain]=true"
               "&fields=id,title,artist_title,date_display,image_id,classification_title,thumbnail&limit=100")
        try:
            for a in json.loads(get(url)).get("data", []):
                t = a.get("thumbnail") or {}
                if a["id"] in seen or not a.get("image_id") or a.get("classification_title") != "painting":
                    continue
                if max(t.get("width") or 0, t.get("height") or 0) < 2000:
                    continue
                seen.add(a["id"])
                out.append(a)
        except Exception as e:
            print("aic search failed", q, e, file=sys.stderr)
        time.sleep(1)
    random.shuffle(out)
    return out


# Only real pictures: JPL Photojournal (PIA...) science images for space, crew Earth photos for earth.
def nasa_ok(kind, nid, title):
    t = title.lower()
    if any(w in t for w in ("briefing", "launch", "town hall", "conference", "meeting", "rocket", "test",
                            "engineer", "technician", "clean room", "history", "model", "mockup")):
        return False
    if kind == "space":
        return nid.startswith("PIA")
    if kind == "earth":
        return nid.lower().startswith("iss") and ("earth" in t or "aurora" in t)
    return False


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


def frame_pokemon(img):
    """The artwork has a transparent background: put it on a dark radial glow in its own main colour."""
    img = img.convert("RGBA")
    box = img.getbbox()
    if box:
        img = img.crop(box)
    small = img.resize((64, 64))
    px = [p for p in small.getdata() if p[3] > 200 and 40 < sum(p[:3]) < 700]
    r, g, b = (sum(p[i] for p in px) // len(px) for i in range(3)) if px else (90, 90, 140)
    # Glow: a small gradient image, scaled up smoothly.
    gw, gh = 160, 90
    glow = Image.new("RGB", (gw, gh))
    for y in range(gh):
        for x in range(gw):
            d = min(1.0, (((x - gw / 2) / (gw / 2)) ** 2 + ((y - gh / 2) / (gh / 2)) ** 2) ** 0.5)
            f = 0.55 * (1 - d) ** 1.6 + 0.06
            glow.putpixel((x, y), (int(r * f), int(g * f), int(b * f)))
    bg = glow.resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(30))
    s = min(H * 0.72 / img.height, W * 0.6 / img.width)
    fg = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)
    # A soft shadow under the artwork.
    shadow = Image.new("RGBA", fg.size, (0, 0, 0, 0))
    shadow.putalpha(fg.getchannel("A").point(lambda a: int(a * 0.5)))
    pos = ((W - fg.width) // 2, (H - fg.height) // 2 - 60)
    bg.paste(shadow.filter(ImageFilter.GaussianBlur(40)), (pos[0] + 30, pos[1] + 40), shadow.filter(ImageFilter.GaussianBlur(40)))
    bg.paste(fg, pos, fg)
    return bg


def load_index():
    for name in ("items.json", "index.json"):
        try:
            with open(os.path.join(OUT, name)) as f:
                return json.load(f)
        except Exception:
            pass
    return []


def write_json(name, data):
    tmp = os.path.join(OUT, name + ".tmp")
    with open(tmp, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(OUT, name))


def save_index(items):
    write_json("items.json", items)
    write_json("index.json", [i for i in items if i.get("kind") not in PERSONAL])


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
    for a in aic_candidates():
        if added >= budget:
            break
        key = f"aic-{a['id']}"
        if key in have:
            continue
        try:
            img = Image.open(BytesIO(get(f"https://www.artic.edu/iiif/2/{a['image_id']}/full/!3000,3000/0/default.jpg",
                                         timeout=120)))
            if add(items, have, key, "art", img, a.get("title", ""), a.get("artist_title") or "",
                   a.get("date_display") or "", "Art Institute of Chicago (CC0)"):
                added += 1
        except Exception as e:
            print("skip", key, e, file=sys.stderr, flush=True)
        time.sleep(1)  # be polite to the museum
    return added


def fetch_nasa(items, have, budget, kind):
    added = 0
    for nid, title, year, manifest in nasa_candidates(kind):
        if added >= budget:
            break
        key = f"nasa-{nid}"
        if not nid or not manifest or key in have or not nasa_ok(kind, nid, title):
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


def fetch_pokemon(items, have):
    count = sum(1 for i in items if i["kind"] == "pokemon")
    budget = min(POKEMON_PER_RUN, max(0, POKEMON_MAX - count))
    if budget <= 0:
        return 0
    try:
        species = json.loads(get(f"{POKEAPI}/pokemon-species?limit=2000"))["results"]
    except Exception as e:
        print("pokeapi list failed", e, file=sys.stderr, flush=True)
        return 0
    todo = []
    for s in species:
        num = int(s["url"].rstrip("/").split("/")[-1])
        if f"pokemon-{num}" not in have:
            todo.append((num, s["name"]))
    random.shuffle(todo)
    added = 0
    for num, slug in todo[:budget]:
        key = f"pokemon-{num}"
        try:
            img = Image.open(BytesIO(get(POKE_ART.format(num))))
            name = " ".join(w.capitalize() for w in slug.split("-"))
            frame_pokemon(img).save(os.path.join(OUT, f"{key}.jpg"), "JPEG", quality=90, optimize=True, progressive=True)
            items.append({"id": key, "kind": "pokemon", "file": f"{key}.jpg", "title": name,
                          "artist": f"#{num:04d}", "year": "", "source": "PokeAPI (thuisgebruik)"})
            have.add(key)
            save_index(items)
            write_json("index-pokemon.json", [i for i in items if i["kind"] == "pokemon"])
            added += 1
            print("added", key, name, flush=True)
        except Exception as e:
            print("skip", key, e, file=sys.stderr, flush=True)
        time.sleep(0.3)
    return added


def tmdb(path):
    """GET a TMDB API path with the key: a v4 read token goes in a header, a v3 key in the URL."""
    url = TMDB + path
    if len(TMDB_KEY) > 40:
        req = urllib.request.Request(url, headers={**UA, "Authorization": "Bearer " + TMDB_KEY})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    return json.loads(get(url + ("&" if "?" in url else "?") + "api_key=" + TMDB_KEY))


def tmdb_candidates(show_id):
    """(key, title, file path) for the series' backdrops and every episode still, without text on them."""
    out = []
    for b in tmdb(f"/tv/{show_id}/images?include_image_language=null").get("backdrops", []):
        out.append((b["file_path"], "", b["file_path"]))
    show = tmdb(f"/tv/{show_id}")
    for season in show.get("seasons", []):
        n = season.get("season_number", 0)
        if n <= 0:
            continue
        try:
            eps = tmdb(f"/tv/{show_id}/season/{n}").get("episodes", [])
        except Exception as e:
            print("tmdb season failed", n, e, file=sys.stderr, flush=True)
            continue
        for ep in eps:
            label = f"S{n:02d}E{ep.get('episode_number', 0):02d} · {ep.get('name', '')}"
            try:
                stills = tmdb(f"/tv/{show_id}/season/{n}/episode/{ep['episode_number']}/images").get("stills", [])
            except Exception:
                stills = [{"file_path": ep["still_path"]}] if ep.get("still_path") else []
            for st in stills:
                out.append((st["file_path"], label, st["file_path"]))
            time.sleep(0.25)
    return out


def fetch_tmdb(items, have, kind):
    if not TMDB_KEY:
        print(f"{kind}: no TMDB_API_KEY set, skipped", flush=True)
        return 0
    count = sum(1 for i in items if i["kind"] == kind)
    budget = min(TMDB_PER_RUN, max(0, TMDB_MAX - count))
    if budget <= 0:
        return 0
    try:
        show = tmdb(f"/tv/{TMDB_SHOWS[kind]}")
        cands = tmdb_candidates(TMDB_SHOWS[kind])
    except Exception as e:
        print("tmdb failed", kind, e, file=sys.stderr, flush=True)
        return 0
    series = show.get("name", kind)
    random.shuffle(cands)
    added = 0
    for path, label, fp in cands:
        if added >= budget:
            break
        key = f"{kind}-{os.path.splitext(os.path.basename(path))[0]}"
        if key in have:
            continue
        try:
            img = Image.open(BytesIO(get("https://image.tmdb.org/t/p/original" + fp, timeout=120)))
            # Episode stills are often 1920x1080: fine for a 1080p or 4K TV after upscaling in frame().
            if max(img.width, img.height) < 1280:
                continue
            frame(img).save(os.path.join(OUT, f"{key}.jpg"), "JPEG", quality=90, optimize=True, progressive=True)
            items.append({"id": key, "kind": kind, "file": f"{key}.jpg", "title": label or series,
                          "artist": series if label else "", "year": "", "source": "TMDB (thuisgebruik)"})
            have.add(key)
            save_index(items)
            added += 1
            print("added", key, (label or series)[:60], flush=True)
        except Exception as e:
            print("skip", key, e, file=sys.stderr, flush=True)
        time.sleep(0.3)
    write_json(f"index-{kind}.json", [i for i in items if i["kind"] == kind])
    return added


def run():
    os.makedirs(OUT, exist_ok=True)
    items = load_index()
    for i in items:
        i.setdefault("kind", "art")
    # Drop pictures an older, looser filter let in.
    keep = []
    for i in items:
        if not os.path.exists(os.path.join(OUT, i["file"])):
            print("missing, dropped", i["id"], flush=True)
        elif i["id"].startswith("nasa-") and not nasa_ok(i["kind"], i["id"][5:], i.get("title", "")):
            try:
                os.remove(os.path.join(OUT, i["file"]))
            except OSError:
                pass
            print("removed", i["id"], i.get("title", "")[:60], flush=True)
        else:
            keep.append(i)
    items[:] = keep
    save_index(items)
    have = {i["id"] for i in items}
    room = max(0, MAX_IMAGES - sum(1 for i in items if i["kind"] not in PERSONAL))
    budget = min(PER_RUN, room) // max(1, len([k for k in SOURCES if k not in PERSONAL]))
    added = 0
    for kind in SOURCES:
        if kind == "art":
            added += fetch_art(items, have, budget)
        elif kind == "pokemon":
            added += fetch_pokemon(items, have)
        elif kind in TMDB_SHOWS:
            added += fetch_tmdb(items, have, kind)
        elif kind in NASA_QUERIES:
            added += fetch_nasa(items, have, budget, kind)
    for kind in set(SOURCES) | {i["kind"] for i in items}:
        write_json(f"index-{kind}.json", [i for i in items if i["kind"] == kind])
    print(f"done: {added} new, {len(items)} total", flush=True)


if __name__ == "__main__":
    every = int(os.environ.get("ART_EVERY_HOURS", "24"))
    while True:
        run()
        if every <= 0:
            break
        time.sleep(every * 3600)
