#!/usr/bin/env python3
"""Download de flyers van site/events.json en host ze zelf als WebP.

- Per feest: site/img/<id>.webp (max. 800px breed) en site/img/<id>-thumb.webp (160x160, bijgesneden).
- In events.json komt "image" (lokaal pad), "thumb", "image_w"/"image_h" en "image_src" (de bron, niet getoond).
- Een afbeeldings-URL die bij 3 of meer feesten voorkomt is een logo of algemene clubfoto, geen flyer:
  die wordt alleen gebruikt op de clubpagina (site/img/clubs.json).
- Mislukt een download (fout, geen afbeelding, kleiner dan 200px) dan komt hij in data/nakijken.md
  en toont de site het genre-kleurvlak.
- Er wordt alleen gedownload als het bestand nog niet bestaat (of als de bron veranderd is).

Gebruik: python scripts/images.py  (vereist Pillow)
"""
from __future__ import annotations

import io
import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "site"
IMG = SRC / "img"
EVENTS = SRC / "events.json"
MANIFEST = IMG / "bronnen.json"   # id -> bron-URL van het opgeslagen bestand
CLUBS = IMG / "clubs.json"         # club-slug -> lokaal pad (algemene clubafbeelding)
REVIEW = ROOT / "data" / "nakijken.md"
MAX_W, THUMB, MIN_SIDE, MAX_BYTES = 800, 160, 200, 15_000_000
GENERIC_MIN = 3
UA = "Mozilla/5.0 (compatible; DanceAgendaNL/1.0; +https://bvanijken2026.github.io/dance-agenda-nl/)"


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "").replace("ø", "o")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def source_of(e: dict) -> str | None:
    """Bron-URL van de afbeelding, ook als het feest al een lokaal pad heeft."""
    img = e.get("image") or ""
    if img.startswith("http"):
        return img
    return e.get("image_src")


def generic_urls(events: list[dict]) -> set[str]:
    seen: dict[str, set] = defaultdict(set)
    for e in events:
        u = source_of(e)
        if u:
            seen[u].add(e["id"])
    return {u for u, ids in seen.items() if len(ids) >= GENERIC_MIN}


def download(url: str) -> bytes:
    url = urllib.parse.quote(url, safe=":/?#[]@!$&'()*+,;=%~")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/avif,image/webp,image/*,*/*;q=0.5"})
    with urllib.request.urlopen(req, timeout=25) as r:
        ctype = r.headers.get("Content-Type", "")
        if ctype and not ctype.startswith("image/") and "octet-stream" not in ctype:
            raise ValueError(f"geen afbeelding ({ctype.split(';')[0]})")
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("bestand te groot")
    return data


def save(data: bytes, base: Path, thumb: bool = True) -> tuple[int, int]:
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as ex:  # noqa: BLE001
        raise ValueError("geen afbeelding") from ex
    im = ImageOps.exif_transpose(im)
    if min(im.size) < MIN_SIDE:
        raise ValueError(f"te klein ({im.size[0]}×{im.size[1]})")
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA" if "A" in im.getbands() or im.mode == "P" else "RGB")
    if im.mode == "RGBA":
        bg = Image.new("RGB", im.size, (30, 31, 33))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    if im.width > MAX_W:
        im = im.resize((MAX_W, round(im.height * MAX_W / im.width)), Image.LANCZOS)
    base.parent.mkdir(parents=True, exist_ok=True)
    im.save(base.with_suffix(".webp"), "WEBP", quality=80, method=6)
    if thumb:
        ImageOps.fit(im, (THUMB, THUMB), Image.LANCZOS).save(base.parent / f"{base.name}-thumb.webp", "WEBP", quality=78, method=6)
    return im.size


def size_of(p: Path) -> tuple[int, int] | None:
    try:
        from PIL import Image
        with Image.open(p) as im:
            return im.size
    except Exception:  # noqa: BLE001
        return None


def process(events: list[dict], fetch=download) -> dict:
    """Werkt events bij (lokale paden) en geeft statistieken + lijst om na te kijken."""
    manifest = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    clubs = json.loads(CLUBS.read_text()) if CLUBS.exists() else {}
    generic = generic_urls(events)
    failed: list[tuple[str, str, str]] = []
    stats = Counter()
    club_src: dict[str, str] = {}
    for e in events:
        src = source_of(e)
        for k in ("image", "thumb", "image_w", "image_h", "image_src"):
            e.pop(k, None)
        if not src:
            continue
        e["image_src"] = src
        if src in generic:
            stats["algemeen"] += 1
            vk = slug(e.get("venue") or e.get("source") or "")
            if vk:
                club_src.setdefault(vk, src)
            continue
        base = IMG / e["id"]
        webp = base.with_suffix(".webp")
        if not (webp.exists() and manifest.get(e["id"]) == src):
            try:
                save(fetch(src), base)
                manifest[e["id"]] = src
                stats["gedownload"] += 1
            except Exception as ex:  # noqa: BLE001
                failed.append((e["id"], e["name"], f"{src} · {ex}"))
                stats["mislukt"] += 1
                continue
        wh = size_of(webp)
        if not wh:
            continue
        e["image"], e["thumb"] = f"img/{e['id']}.webp", f"img/{e['id']}-thumb.webp"
        e["image_w"], e["image_h"] = wh
        stats["met_afbeelding"] += 1
    for vk, src in club_src.items():
        base = IMG / f"club-{vk}"
        if base.with_suffix(".webp").exists() and manifest.get(f"club-{vk}") == src:
            clubs[vk] = f"img/club-{vk}.webp"
            continue
        try:
            save(fetch(src), base, thumb=False)
            manifest[f"club-{vk}"] = src
            clubs[vk] = f"img/club-{vk}.webp"
        except Exception as ex:  # noqa: BLE001
            failed.append((f"club-{vk}", vk, f"{src} · {ex}"))
    IMG.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    CLUBS.write_text(json.dumps(clubs, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    stats["feesten"] = len(events)
    return {"stats": stats, "failed": failed, "generic": sorted(generic)}


def find_flyers(events: list[dict], max_fetch: int = 250) -> str:
    """Feesten zonder flyer (of met alleen een algemene clubafbeelding): zoek een afbeelding op de
    officiële feest-, ticket- of organisatorpagina die niet bij veel andere feesten voorkomt."""
    import datetime as dt
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import update
    cache = json.loads(update.IMAGES.read_text()) if update.IMAGES.exists() else {}
    retry = (dt.date.today() - dt.timedelta(days=14)).isoformat()
    generic = generic_urls(events)
    fetched = found = 0
    for e in events:
        src = source_of(e)
        if src and src not in generic:
            continue
        pages = [x for x in (e.get("url"), e.get("tickets"), e.get("website")) if x and not update.AGG.search(x)]
        for u in pages:
            c = cache.get(u)
            if c and c.get("v", 1) >= 3 and c.get("checked", "") >= retry:
                cands = c.get("images") or []
            else:
                if fetched >= max_fetch or not update.allowed(u):
                    continue
                fetched += 1
                try:
                    cands = update.image_candidates(update.fetch(u), u)
                except Exception:  # noqa: BLE001
                    cands = []
                cache[u] = {"images": cands, "image": cands[0] if cands else None, "checked": dt.date.today().isoformat(), "v": 3}
            pick = next((i for i in cands if i not in generic), None)
            if pick:
                e["image"] = pick
                e.pop("image_src", None)
                found += 1
                break
    update.IMAGES.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    return f"Flyers gezocht: {found} gevonden ({fetched} pagina's bekeken)"


def write_review(res: dict) -> None:
    s = res["stats"]
    lines = ["# Nakijken: afbeeldingen", "",
             f"{s['met_afbeelding']} van {s['feesten']} feesten hebben een eigen afbeelding. "
             f"{s['gedownload']} nieuw gedownload, {s['mislukt']} mislukt, {s['algemeen']} keer een algemene clubafbeelding overgeslagen.", ""]
    if res["failed"]:
        lines += ["## Mislukte downloads", "", "| Feest | Bron en fout |", "|---|---|"]
        lines += [f"| {n} (`{i}`) | {err.replace('|', '/')} |" for i, n, err in res["failed"]]
        lines.append("")
    if res["generic"]:
        lines += ["## Algemene afbeeldingen (logo of clubfoto, niet als flyer gebruikt)", ""]
        lines += [f"- {u}" for u in res["generic"]]
        lines.append("")
    REVIEW.write_text("\n".join(lines))


def main() -> int:
    data = json.loads(EVENTS.read_text())
    if "--zonder-zoeken" not in sys.argv:
        print(find_flyers(data["events"]))
    res = process(data["events"])
    EVENTS.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    write_review(res)
    s = res["stats"]
    print(f"Afbeeldingen: {s['met_afbeelding']} van {s['feesten']} feesten, {s['gedownload']} nieuw, "
          f"{s['mislukt']} mislukt, {len(res['generic'])} algemene afbeelding(en) overgeslagen")
    return 0


if __name__ == "__main__":
    sys.exit(main())
