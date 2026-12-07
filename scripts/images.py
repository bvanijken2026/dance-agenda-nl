#!/usr/bin/env python3
"""Zorg dat elk feest een afbeelding heeft, en host die zelf als WebP.

Volgorde per feest (het eerste dat lukt, wordt gebruikt):
  a. flyer        de afbeelding van het feest zelf (og:image of beeld van de feest- of ticketpagina)
  b. festival     voor een festival(editie): het algemene beeld van het festival   -> img/festival-<slug>.webp
  c. organisator  het beeld van de organisator (Luminosity, Hotline, Free Your Mind ...) -> img/org-<slug>.webp
  d. locatie      het beeld van de club of locatie                                  -> img/locatie-<slug>.webp
  e. gegenereerd  geen bestand: de site tekent een posterkaart in de genrekleur

Clubs, organisatoren en festivals staan in data/sources.json ("bronnen", met "soort"). Een optioneel
veld "image" daar (URL van een officieel beeld) gaat voor op wat het script zelf vindt; anders wordt de
og:image van de eigen website gebruikt.

Kwaliteit: een flyer wordt afgekeurd (en het volgende stapje gekozen) als hij smaller is dan 600px,
een logo is (vooral één kleur, transparant, of vierkant met weinig kleur), of een beeld van de locatie
zelf. Een beeld dat vooral tekst op een egale achtergrond is (line-up-lijst) mag blijven, maar krijgt
image_ok=false: niet in de collage of op de beeldkaarten van de homepage. Alles komt in data/nakijken.md.

Per beeld drie bestanden: <naam>.webp (max. 800px breed), <naam>-card.webp (16:10) en
<naam>-thumb.webp (vierkant). De uitsnedes liggen op de drukste plek van het beeld, zodat er geen
halve tekst aan de rand staat.

Gebruik: python scripts/images.py [--zonder-zoeken]   (vereist Pillow en numpy)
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
DATA = ROOT / "data"
EVENTS = SRC / "events.json"
SOURCES = DATA / "sources.json"
MANUAL = DATA / "manual.json"
MANIFEST = IMG / "bronnen.json"   # bestandsnaam -> {"src", "ow", "oh", "flags"}; "_afgekeurd": {url: reden}
REVIEW = DATA / "nakijken.md"
STATS = DATA / "beeld-statistiek.json"
MAX_W, THUMB, CARD = 800, 200, (640, 400)
MIN_SIDE, FLYER_MIN_W, MAX_BYTES = 200, 600, 15_000_000
GENERIC_MIN = 3
TYPES = ("flyer", "festival", "organisator", "locatie", "gegenereerd")
PREFIX = {"festival": "festival", "organisator": "org", "club": "locatie"}
UA = "Mozilla/5.0 (compatible; DanceAgendaNL/1.0; +https://bvanijken2026.github.io/dance-agenda-nl/)"
LINK_FIELDS = ("url", "tickets", "website")


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "").replace("ø", "o").replace("Ø", "O")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def contains(hay: str, needle: str) -> bool:
    """needle komt als hele woorden voor in hay (beide al slug)."""
    return bool(needle) and f"-{needle}-" in f"-{hay}-"


def source_of(e: dict) -> str | None:
    """Bron-URL van de afbeelding, ook als het feest al een lokaal pad heeft."""
    img = e.get("image") or ""
    if img.startswith("http"):
        return img
    if e.get("image_type") not in (None, "flyer"):  # beeld van festival/organisator/locatie is geen flyer
        return None
    return e.get("image_src")


def generic_urls(events: list[dict]) -> set[str]:
    seen: dict[str, set] = defaultdict(set)
    for e in events:
        u = source_of(e)
        if u:
            seen[u].add(e["id"])
    return {u for u, ids in seen.items() if len(ids) >= GENERIC_MIN}


def homepage(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    return f"{p.scheme}://{p.netloc}/"


def is_root(url: str) -> bool:
    return urllib.parse.urlsplit(url).path in ("", "/")


# ---------------------------------------------------------------- clubs, organisatoren, festivals

def load_entities() -> list[dict]:
    out = []
    for b in json.loads(SOURCES.read_text())["bronnen"]:
        soort = b.get("soort", "club")
        if soort not in PREFIX:
            continue
        keys = [slug(b["naam"])] + [slug(a) for a in b.get("alias", [])]
        out.append({"naam": b["naam"], "soort": soort, "keys": [k for k in keys if k],
                    "site": b.get("site") or homepage(b["url"]), "image": b.get("image"),
                    "file": f"{PREFIX[soort]}-{slug(b['naam'])}"})
    return out


def venue_entity(e: dict, ents: list[dict]) -> dict | None:
    v = slug(e.get("venue") or "")
    if not v:
        return None
    for x in ents:
        if x["soort"] != "club":
            continue
        for k in x["keys"]:
            if v == k or v.startswith(k + "-") or k.startswith(v + "-"):
                return x
    return None


def org_entity(e: dict, ents: list[dict]) -> dict | None:
    """Festival of organisator: op naam van het feest, anders op de bron waar het feest vandaan komt."""
    name, src = slug(e.get("name", "")), slug(e.get("source", ""))
    best = None
    for x in ents:
        if x["soort"] == "club":
            continue
        for k in x["keys"]:
            if contains(name, k) and (best is None or len(k) > best[0]):
                best = (len(k), x)
    if best:
        return best[1]
    return next((x for x in ents if x["soort"] != "club" and src in x["keys"]), None)


# ---------------------------------------------------------------- downloaden en beoordelen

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


def open_image(data: bytes):
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as ex:  # noqa: BLE001
        raise ValueError("geen afbeelding") from ex
    return ImageOps.exif_transpose(im)


def assess(im) -> list[str]:
    """Kwaliteitskenmerken: 'smal' (< 600px), 'logo', 'tekst' (tekst op egale achtergrond)."""
    import numpy as np
    from PIL import ImageFilter
    flags = []
    w, h = im.size
    if w < FLYER_MIN_W:
        flags.append("smal")
    if "A" in im.getbands():
        alpha = np.asarray(im.getchannel("A").resize((96, 96)))
        if (alpha < 128).mean() > 0.25:
            return flags + ["logo"]
    rgb = im.convert("RGB")
    a = np.asarray(rgb.resize((96, 96)), dtype=np.int32) // 32
    share = np.sort(np.bincount((a[..., 0] * 64 + a[..., 1] * 8 + a[..., 2]).ravel(), minlength=512) / a[..., 0].size)[::-1]
    n90 = int(np.searchsorted(np.cumsum(share), 0.9) + 1)
    sat = float(np.asarray(rgb.convert("HSV").resize((96, 96)))[..., 1].mean()) / 255
    edge = float((np.asarray(rgb.convert("L").resize((192, 192)).filter(ImageFilter.FIND_EDGES)) > 60).mean())
    square = 0.85 <= w / h <= 1.18
    if share[0] >= 0.85 or (n90 <= 4 and sat < 0.1 and edge < 0.11) or (square and n90 <= 6 and sat < 0.15):
        flags.append("logo")
    elif ((share[0] >= 0.6 and sat < 0.2 and edge >= 0.08) or (share[0] + share[1] >= 0.8 and n90 <= 6 and edge >= 0.1)
          or (share[0] >= 0.45 and share[0] + share[1] >= 0.6 and n90 <= 8 and edge >= 0.15)):
        flags.append("tekst")
    return flags


def smart_crop(im, ratio: float):
    """Uitsnede met verhouding ratio (b/h) op de drukste plek; snijdt liefst niet door tekst of details."""
    import numpy as np
    w, h = im.size
    if abs(w / h - ratio) < 0.01:
        return im
    small = im.convert("L")
    scale = 200 / max(w, h)
    small = small.resize((max(1, round(w * scale)), max(1, round(h * scale))))
    g = np.asarray(small, dtype=np.float32)
    e = np.zeros_like(g)
    e[:, 1:] += np.abs(np.diff(g, axis=1))
    e[1:, :] += np.abs(np.diff(g, axis=0))
    if w / h > ratio:      # te breed: kies een horizontale positie
        prof, full, win = e.sum(axis=0), g.shape[1], max(1, round(g.shape[0] * ratio))
    else:                  # te hoog: kies een verticale positie
        prof, full, win = e.sum(axis=1), g.shape[0], max(1, round(g.shape[1] / ratio))
    win = min(win, full)
    cs = np.concatenate([[0], np.cumsum(prof)])
    best, bpos = None, 0
    mean = prof.mean() + 1e-6
    for p in range(0, full - win + 1):
        inside = cs[p + win] - cs[p]
        cut = (prof[p] if p > 0 else 0) + (prof[p + win - 1] if p + win < full else 0)
        center = abs((p + win / 2) - full / 2) / full
        score = inside / (mean * win) - 2.0 * cut / mean / 2 - 0.6 * center
        if best is None or score > best:
            best, bpos = score, p
    f = (w if w / h > ratio else h) / full
    if w / h > ratio:
        cw = round(h * ratio)
        x = min(max(0, round(bpos * f)), w - cw)
        return im.crop((x, 0, x + cw, h))
    ch = round(w / ratio)
    y = min(max(0, round(bpos * f)), h - ch)
    return im.crop((0, y, w, y + ch))


def write_variants(im, base: Path) -> tuple[int, int]:
    from PIL import Image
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
    smart_crop(im, CARD[0] / CARD[1]).resize(CARD, Image.LANCZOS).save(base.parent / f"{base.name}-card.webp", "WEBP", quality=78, method=6)
    smart_crop(im, 1.0).resize((THUMB, THUMB), Image.LANCZOS).save(base.parent / f"{base.name}-thumb.webp", "WEBP", quality=78, method=6)
    return im.size


def save(data: bytes, base: Path) -> dict:
    """Sla een beeld op in drie formaten; geeft {"ow","oh","flags"} terug. Fout bij < 200px of geen beeld."""
    im = open_image(data)
    if min(im.size) < MIN_SIDE:
        raise ValueError(f"te klein ({im.size[0]}×{im.size[1]})")
    meta = {"ow": im.size[0], "oh": im.size[1], "flags": assess(im)}
    write_variants(im, base)
    return meta


def size_of(p: Path) -> tuple[int, int] | None:
    try:
        from PIL import Image
        with Image.open(p) as im:
            return im.size
    except Exception:  # noqa: BLE001
        return None


def entry(manifest: dict, name: str) -> dict:
    v = manifest.get(name)
    return {"src": v} if isinstance(v, str) else (v or {})


ASSESS_VERSION = 2
OLD_FILES: dict[str, Path] = {}  # bron-URL -> eerder opgeslagen bestand (oude clubbeelden)


def ensure(name: str, src: str, manifest: dict, fetch) -> dict:
    """Zorg dat img/<name>.webp (+card/thumb) van bron src bestaat. Geeft de metadata, of gooit een fout."""
    base = IMG / name
    m = entry(manifest, name)
    files_ok = all((IMG / f"{name}{s}.webp").exists() for s in ("", "-card", "-thumb"))
    if m.get("src") == src and files_ok and "flags" in m:
        if m.get("av") != ASSESS_VERSION:  # beoordeling verbeterd: opnieuw beoordelen uit het opgeslagen bestand
            from PIL import Image
            with Image.open(IMG / f"{name}.webp") as im:
                im.load()
                m["flags"] = [f for f in m["flags"] if f == "smal"] + [f for f in assess(im) if f != "smal"]
            m["av"] = ASSESS_VERSION
            manifest[name] = m
        return m
    old = IMG / f"{name}.webp" if m.get("src") == src and (IMG / f"{name}.webp").exists() else OLD_FILES.get(src)
    if old and old.exists():
        # al eerder gedownload (oude versie): uitsnedes en beoordeling maken uit het opgeslagen bestand
        from PIL import Image
        with Image.open(old) as im:
            im.load()
            ow = m.get("ow") or (im.width if im.width < MAX_W else max(im.width, FLYER_MIN_W))
            meta = {"ow": ow, "oh": m.get("oh") or im.height, "flags": assess(im)}
            if ow >= FLYER_MIN_W:
                meta["flags"] = [f for f in meta["flags"] if f != "smal"]
            write_variants(im, base)
    else:
        meta = save(fetch(src), base)
    manifest[name] = {"src": src, **meta, "av": ASSESS_VERSION}
    return manifest[name]


# ---------------------------------------------------------------- de volgorde per feest

def host(url: str) -> str:
    return urllib.parse.urlsplit(url).netloc.lower().removeprefix("www.")


def venue_photo(src: str, e: dict, ent: dict | None) -> bool:
    """Is dit een foto van de locatie zelf (zoals het gebouw van TivoliVredenburg)? Het bestand staat op de
    site van de locatie, heeft de naam van de locatie in de bestandsnaam en niets uit de naam van het feest."""
    if not ent or host(src).split(".")[-2:] != host(ent["site"]).split(".")[-2:]:
        return False
    file = slug(urllib.parse.unquote(urllib.parse.urlsplit(src).path.rsplit("/", 1)[-1])).replace("-", "")
    if not any(k.replace("-", "") in file for k in ent["keys"]):
        return False
    words = [w for w in slug(e.get("name", "")).split("-") if len(w) >= 4 and not any(w in k for k in ent["keys"])]
    return not any(w in file for w in words)


def process(events: list[dict], fetch=download) -> dict:
    """Kiest per feest het beeld volgens de vaste volgorde en zet de velden in events."""
    manifest = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    rejected: dict = manifest.setdefault("_afgekeurd", {})
    for k, v in list(manifest.items()):
        if k.startswith("club-"):
            manifest.pop(k)
        src = v if isinstance(v, str) else (v or {}).get("src") if isinstance(v, dict) else None
        if src and (IMG / f"{k}.webp").exists():
            OLD_FILES.setdefault(src, IMG / f"{k}.webp")
    ents = load_entities()
    cache = json.loads((DATA / "afbeeldingen.json").read_text()) if (DATA / "afbeeldingen.json").exists() else {}
    generic = generic_urls(events)
    stats, failed, review = Counter(), [], []
    ent_extra: dict[str, list[str]] = defaultdict(list)  # extra kandidaten per club/organisator (algemene beelden)
    ent_home = {x["file"]: (cache.get(x["site"]) or {}).get("images") or [] for x in ents}
    home_imgs = {u: f for f, us in ent_home.items() for u in us[:1]}

    def try_entity(x: dict) -> dict | None:
        cands = ([x["image"]] if x.get("image") else []) + ent_extra[x["file"]] + ent_home[x["file"]]
        for src in dict.fromkeys(cands):
            if src in rejected and src != x.get("image"):
                continue
            try:
                m = ensure(x["file"], src, manifest, fetch)
                own = src == x.get("image") or host(src).split(".")[-2:] == host(x["site"]).split(".")[-2:]
                if "logo" in m["flags"] and not own:
                    raise ValueError("logo van een andere partij")
                return {"name": x["file"], **m}
            except Exception as ex:  # noqa: BLE001
                if isinstance(ex, ValueError):  # alleen blijvende fouten onthouden, geen netwerkfouten
                    rejected[src] = str(ex)
                failed.append((x["file"], x["naam"], f"{src} · {ex}"))
        return None

    ent_cache: dict[str, dict | None] = {}

    def entity_image(x: dict | None) -> dict | None:
        if not x:
            return None
        if x["file"] not in ent_cache:
            ent_cache[x["file"]] = try_entity(x)
        return ent_cache[x["file"]]

    plan = []
    for e in events:
        src = source_of(e)
        cands = [src] if src else []
        cands += [c for c in e.pop("image_cands", []) if c not in cands]
        for k in ("image", "thumb", "card", "image_w", "image_h", "image_src", "image_type", "image_credit", "image_ok"):
            e.pop(k, None)
        venue, org = venue_entity(e, ents), org_entity(e, ents)
        flyers = []
        for c in cands:
            if c in generic or c in home_imgs:
                owner = home_imgs.get(c)
                target = next((x for x in ents if x["file"] == owner), None) or (org if org and slug(e.get("source", "")) in org["keys"] else venue) or org
                if target and host(c).split(".")[-2:] == host(target["site"]).split(".")[-2:]:
                    ent_extra[target["file"]].append(c)
                    review.append((e["id"], e["name"], f"{c} · algemeen beeld van {target['naam']}, geen flyer"))
                else:
                    review.append((e["id"], e["name"], f"{c} · algemeen beeld (bij {GENERIC_MIN}+ feesten) van een andere partij, niet gebruikt"))
            elif venue_photo(c, e, venue):
                if venue:
                    ent_extra[venue["file"]].insert(0, c)
                review.append((e["id"], e["name"], f"{c} · foto van de locatie, geen flyer"))
            else:
                flyers.append(c)
        plan.append((e, flyers, venue, org))

    for e, flyers, venue, org in plan:
        chosen = None
        for c in flyers[:3]:
            if rejected.get(c):
                review.append((e["id"], e["name"], f"{c} · {rejected[c]}"))
                continue
            try:
                m = ensure(e["id"], c, manifest, fetch)
            except Exception as ex:  # noqa: BLE001
                if isinstance(ex, ValueError):
                    rejected[c] = str(ex)
                failed.append((e["id"], e["name"], f"{c} · {ex}"))
                stats["mislukt"] += 1
                continue
            bad = [f for f in m["flags"] if f in ("smal", "logo")]
            if bad:
                reason = {"smal": f"smaller dan {FLYER_MIN_W}px ({m['ow']}px)", "logo": "logo"}[bad[0]]
                rejected[c] = reason
                review.append((e["id"], e["name"], f"{c} · afgekeurd als flyer: {reason}"))
                manifest.pop(e["id"], None)
                for s in ("", "-card", "-thumb"):
                    (IMG / f"{e['id']}{s}.webp").unlink(missing_ok=True)
                continue
            chosen = ("flyer", {"name": e["id"], **m}, (org or {}).get("naam") or (e.get("source") if e.get("source") not in (None, "", "handmatig") else e["name"]))
            break
        if not chosen and org:
            m = entity_image(org)
            if m:
                chosen = ("festival" if e.get("festival") else "organisator", m, org["naam"])
        if not chosen and venue:
            m = entity_image(venue)
            if m:
                chosen = ("locatie", m, venue["naam"])
        if not chosen:
            e["image_type"] = "gegenereerd"
            stats["gegenereerd"] += 1
            continue
        kind, m, credit = chosen
        name = m["name"]
        wh = size_of(IMG / f"{name}.webp")
        if not wh:
            e["image_type"] = "gegenereerd"
            stats["gegenereerd"] += 1
            continue
        e["image"], e["card"], e["thumb"] = f"img/{name}.webp", f"img/{name}-card.webp", f"img/{name}-thumb.webp"
        e["image_w"], e["image_h"] = wh
        e["image_src"] = m["src"]
        e["image_type"], e["image_credit"] = kind, credit
        e["image_ok"] = not any(f in m.get("flags", []) for f in ("logo", "tekst", "smal"))
        stats[kind] += 1
        if kind == "flyer" and "tekst" in m.get("flags", []):
            review.append((e["id"], e["name"], f"{m['src']} · vooral tekst (line-up): alleen op de feestpagina"))

    IMG.mkdir(parents=True, exist_ok=True)
    used = {Path(e["image"]).stem for e in events if e.get("image")}
    for f in IMG.glob("*.webp"):  # bestanden die geen feest meer gebruikt (ook oude clubbeelden)
        if re.sub(r"-(card|thumb)$", "", f.stem) not in used:
            f.unlink()
    for k in [k for k in manifest if k != "_afgekeurd" and k not in used]:
        manifest.pop(k)
    (IMG / "clubs.json").unlink(missing_ok=True)
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    stats["feesten"] = len(events)
    return {"stats": stats, "failed": failed, "review": review, "generic": sorted(generic), "used": used}


# ---------------------------------------------------------------- zoeken (alleen in GitHub Actions)

def sync_manual(events: list[dict]) -> int:
    """Neem links uit data/manual.json over in events.json (zonder de rest van de update te draaien)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import update
    by_key = {update.key_of(m): m for m in json.loads(MANUAL.read_text())}
    n = 0
    for e in events:
        m = by_key.get(e.get("id")) if e.get("source") == "handmatig" else None
        for f in LINK_FIELDS:
            if m and m.get(f) and not update.AGG.search(m[f]) and e.get(f) != m[f]:
                e[f] = m[f]
                n += 1
    return n


def find_images(events: list[dict], max_fetch: int = 250) -> str:
    """Zoek flyers op de officiële feest-/ticketpagina's en algemene beelden op de sites van clubs,
    organisatoren en festivals. Gebruikt de cache data/afbeeldingen.json."""
    import datetime as dt
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import update
    cache = json.loads(update.IMAGES.read_text()) if update.IMAGES.exists() else {}
    retry = (dt.date.today() - dt.timedelta(days=14)).isoformat()
    generic = generic_urls(events)
    fetched = found = 0

    def cands_of(u: str) -> list[str]:
        nonlocal fetched
        c = cache.get(u)
        if c and c.get("v", 1) >= 3 and c.get("checked", "") >= retry:
            return c.get("images") or []
        if fetched >= max_fetch or not update.allowed(u):
            return (c or {}).get("images") or []
        fetched += 1
        try:
            cands = update.image_candidates(update.fetch(u), u)
        except Exception:  # noqa: BLE001
            cands = []
        cache[u] = {"images": cands, "image": cands[0] if cands else None, "checked": dt.date.today().isoformat(), "v": 3}
        return cands

    for x in load_entities():
        cands_of(x["site"])
    for e in events:
        src = source_of(e)
        if src and src not in generic:
            continue
        pages = [x for x in (e.get(f) for f in LINK_FIELDS) if x and not update.AGG.search(x) and not is_root(x)]
        cands: list[str] = []
        for u in dict.fromkeys(pages):
            cands += [i for i in cands_of(u) if i not in generic and i not in cands]
        if cands:
            e["image_cands"] = cands[:4]
            found += 1
    update.IMAGES.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    return f"Beelden gezocht: voor {found} feesten kandidaten gevonden ({fetched} pagina's bekeken)"


# ---------------------------------------------------------------- verslag

def write_review(res: dict, events: list[dict]) -> None:
    s = res["stats"]
    n = s["feesten"] or 1
    lines = ["# Nakijken: afbeeldingen en genres", "",
             f"Alle {s['feesten']} feesten hebben een beeld. Per soort:", ""]
    lines += [f"- {t}: {s[t]} ({round(100 * s[t] / n)}%)" for t in TYPES]
    lines.append("")
    if res["review"]:
        lines += ["## Afgekeurd als flyer of verplaatst", "",
                  "Deze beelden zijn niet als flyer gebruikt. Een logo, te smal beeld of foto van de locatie valt terug",
                  "op festival, organisator, locatie of de gegenereerde posterkaart.", "",
                  "| Feest | Beeld en reden |", "|---|---|"]
        lines += [f"| {nm} (`{i}`) | {r.replace('|', '/')} |" for i, nm, r in res["review"]]
        lines.append("")
    if res["failed"]:
        lines += ["## Mislukte downloads", "", "| Feest of bron | Bron en fout |", "|---|---|"]
        lines += [f"| {nm} (`{i}`) | {err.replace('|', '/')} |" for i, nm, err in res["failed"]]
        lines.append("")
    twijfel = [e for e in events if e.get("genre_zeker") is False]
    if twijfel:
        lines += ["## Genre onzeker", "",
                  "Het genre komt van de club of organisator (genres in data/sources.json) en daarna van de artiesten",
                  "(data/artiesten.json). Bij deze feesten gaf dat geen zeker antwoord. Klopt het niet? Zet het id in",
                  "data/overrides.json onder 'correcties' (bijv. {\"genres\": [\"house\"]}) of onder 'verbergen'.", "",
                  "| Feest | Bron | Genre nu |", "|---|---|---|"]
        lines += [f"| {e['name'].replace('|', '/')} (`{e['id']}`) | {e.get('source') or ''} | {', '.join(e.get('genres') or [])} |" for e in twijfel]
        lines.append("")
    gen = [e for e in events if e.get("image_type") == "gegenereerd"]
    if gen:
        lines += ["## Gegenereerde posterkaart (geen beeld gevonden)", "",
                  "Een officieel beeld voor deze feesten, hun organisator of locatie mag in data/sources.json",
                  "als veld \"image\" bij de club, organisator of het festival.", ""]
        lines += [f"- {e['name']} · {e.get('venue') or ''} (`{e['id']}`)" for e in gen]
        lines.append("")
    old = REVIEW.read_text() if REVIEW.exists() else ""
    links = old[old.find("## Officiële links"):] if "## Officiële links" in old else ""
    REVIEW.write_text("\n".join(lines) + ("\n" + links if links else ""))


def main() -> int:
    data = json.loads(EVENTS.read_text())
    events = data["events"]
    if "--zonder-zoeken" not in sys.argv:
        print(f"Links uit manual.json overgenomen: {sync_manual(events)}")
        print(find_images(events))
    res = process(events)
    EVENTS.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    write_review(res, events)
    s = res["stats"]
    STATS.write_text(json.dumps({t: s[t] for t in TYPES} | {"feesten": s["feesten"]}, indent=1) + "\n")
    print(f"Beelden: {s['feesten']} feesten · " + ", ".join(f"{t} {s[t]}" for t in TYPES)
          + f" · {len(res['review'])} afgekeurd/verplaatst, {len(res['failed'])} mislukt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
