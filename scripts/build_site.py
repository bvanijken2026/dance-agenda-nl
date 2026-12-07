#!/usr/bin/env python3
"""Bouwt de website in _site/ uit site/ (assets), site/events.json en i18n/*.json.

Maakt echte pagina's in het Nederlands en Engels: per feest, stad, provincie, genre,
genre+stad, club en artiest, plus een .ics-bestand per feest, sitemap.xml en robots.txt.
Voorbije feesten uit data/archief.json houden hun pagina.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import shutil
import unicodedata
import urllib.parse
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "site"
OUT = Path(os.environ.get("OUT_DIR", ROOT / "_site"))
SITE_URL = os.environ.get("SITE_URL", "https://bvanijken2026.github.io/dance-agenda-nl/").rstrip("/") + "/"
BASE_PATH = urllib.parse.urlsplit(SITE_URL).path  # bijv. /dance-agenda-nl/
CONFIG = json.loads((ROOT / "data" / "config.json").read_text()) if (ROOT / "data" / "config.json").exists() else {}
L = {k: json.loads((ROOT / "i18n" / f"{k}.json").read_text()) for k in ("nl", "en")}
TZ = ZoneInfo("Europe/Amsterdam")
GENRE_KEYS = ["house", "hardhouse", "trance", "techno"]
AGG = re.compile(r"djguide\.nl|technoairlines\.com|podiuminfo\.nl|festivalinfo\.nl|rts\.fm|trance-family\.com|partyflock\.nl|ra\.co/|residentadvisor")
SOURCES = json.loads((ROOT / "data" / "sources.json").read_text())["bronnen"] if (ROOT / "data" / "sources.json").exists() else []
e_ = lambda s: html.escape(str(s or ""), quote=True)  # noqa: E731


def slug(s: str) -> str:
    s = (s or "").replace("ø", "o").replace("Ø", "O")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


VENUE_SITE = {}
for _s in SOURCES:
    if _s.get("url") and not re.search(r"thisiseindhoven|uitagenda|discover-utrecht|denhaag\.com", _s["url"]):
        _p = urllib.parse.urlsplit(_s["url"])
        VENUE_SITE[slug(_s["naam"])] = f"{_p.scheme}://{_p.netloc}/"

ICON = {
    "filter": '<path d="M3 5h18M6 12h12M10 19h4"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "weekend": '<path d="M12 3v2M12 19v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M3 12h2M19 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4"/><circle cx="12" cy="12" r="4"/>',
    "agenda": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "festivals": '<path d="M3 21 12 4l9 17z"/><path d="M12 4v17"/>',
    "cities": '<path d="M12 21s-7-6.1-7-11a7 7 0 0 1 14 0c0 4.9-7 11-7 11z"/><circle cx="12" cy="10" r="2.5"/>',
    "more": '<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>',
}


def icon(k: str, size: int = 20) -> str:
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICON[k]}</svg>')


# ------------------------------------------------------------------ helpers per taal

def P(lang: str, kind: str, key: str = "") -> str:
    """Pad (zonder root) van een pagina in een taal."""
    if kind == "combo":
        g, c = key.split("/")
        return ("en/" if lang == "en" else "") + f"{g}/{c}/"
    return L[lang]["paths"][kind] + (f"{key}/" if key else "")


def T(lang: str, k: str, **kw) -> str:
    s = L[lang]["t"][k]
    return s.format(**kw) if kw else s


def nice_date(e: dict, lang: str, short: bool = False) -> str:
    M, D = L[lang]["months"], L[lang]["days"]
    d = dt.date.fromisoformat(e["start"])
    if short:
        return f"{d.day} {M[d.month - 1]}"
    s = f"{D[d.weekday()]} {d.day} {M[d.month - 1]} {d.year}"
    if e.get("end"):
        x = dt.date.fromisoformat(e["end"])
        s += f" {T(lang, 'until')} {D[x.weekday()]} {x.day} {M[x.month - 1]}"
    return s


def join_list(items: list[str], lang: str) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + f" {T(lang, 'and')} " + items[-1]


def ok(u: str | None) -> str | None:
    return u if u and not AGG.search(u) else None


def ticket_url(e: dict) -> str | None:
    return ok(e.get("tickets")) or (ok(e.get("url")) if e.get("url") != e.get("website") else None)


def website_url(e: dict) -> str | None:
    """Site van de organisator, anders van de club."""
    return ok(e.get("website")) or ok(e.get("url")) or VENUE_SITE.get(slug(e.get("venue") or "")) or VENUE_SITE.get(slug(e.get("source") or ""))


def ticketswap_url(e: dict) -> str:
    return e.get("ticketswap") or "https://www.ticketswap.com/search?query=" + urllib.parse.quote(e["name"])


def artist(a: str) -> str:
    return re.sub(r"\s*\(.*?\)", "", a).strip()


def top_venues(items: list[dict], n: int = 3) -> list[str]:
    c = Counter(e["venue"] for e in items if e.get("venue") and not re.search(r"geheim|secret|tba", e["venue"], re.I))
    return [v for v, _ in c.most_common(n)]


def iso_dt(day: str, hhmm: str | None) -> str:
    """Datum + tijd met tijdzone van Amsterdam, bijv. 2026-12-05T13:00+01:00."""
    if not hhmm:
        return day
    d = dt.datetime.fromisoformat(f"{day}T{hhmm}").replace(tzinfo=TZ)
    return d.isoformat(timespec="minutes")


def price_num(p: str | None) -> float | None:
    m = re.search(r"(\d+(?:[.,]\d{1,2})?)", p or "")
    return float(m.group(1).replace(",", ".")) if m else None


# ------------------------------------------------------------------ layout

TABS = [("weekend", "weekend"), ("agenda", "agenda"), ("festivals", "festivals"), ("cities", "cities"), ("clubs", "clubs"), ("genres", "genres")]


def page(lang: str, path: str, alt: str, title: str, body: str, *, desc: str, active: str = "", head: str = "",
         app: dict | None = None, og_image: str = "", noindex: bool = False) -> str:
    """path: pad van deze pagina; alt: pad van dezelfde pagina in de andere taal."""
    depth = path.count("/")
    root = "../" * depth or "./"
    other = "en" if lang == "nl" else "nl"
    nav = L[lang]["nav"]
    form = CONFIG.get("formulier_url")
    contact = CONFIG.get("contact_email")
    canonical = SITE_URL + path
    nl_path, en_path = (path, alt) if lang == "nl" else (alt, path)

    def cur(k: str) -> str:
        return ' aria-current="page"' if k == active else ""
    tabs = "".join(f'<a href="{root}{P(lang, p)}"{cur(k)}>{nav[k]}</a>' for k, p in TABS)
    if form:
        tabs += f'<a href="{e_(form)}" target="_blank" rel="noopener">{T(lang, "add_nav")}</a>'
    switch = (f'<div class="lang" aria-label="{nav["language"]}">'
              + "".join(f'<a href="{root}{nl_path if k == "nl" else en_path}" hreflang="{k}" lang="{k}"'
                        + (' aria-current="true"' if k == lang else "") + f'>{L[k]["name"]}</a>' for k in ("nl", "en"))
              + "</div>")
    bottom = "".join(
        f'<a href="{root}{P(lang, p)}"{cur(k)}>{icon(k)}<span>{nav[k]}</span></a>'
        for k, p in TABS[:4]) + (f'<button type="button" id="moreBtnNav" aria-haspopup="dialog" aria-controls="moreSheet"'
                                 f'{" class=on" if active in ("clubs", "genres") else ""}>{icon("more")}<span>{nav["more"]}</span></button>')
    og = og_image or SITE_URL + "assets/og-default.png"
    app_js = ""
    if app is not None:
        js_t = {k: v for k, v in L[lang]["t"].items() if not k.endswith(("_title", "_desc", "_h1"))}
        i18n = {"lang": lang, "locale": L[lang]["locale"], "paths": L[lang]["paths"], "genres": L[lang]["genres"],
                "months": L[lang]["months"], "t": js_t}
        app_js = ("<script>window.I18N=" + json.dumps(i18n, ensure_ascii=False).replace("</", "<\\/") + "</script>")
    preset = app or {}
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{e_(title)}</title>
<meta name="description" content="{e_(desc)}">
{'<meta name="robots" content="noindex">' if noindex else ''}
<link rel="canonical" href="{e_(canonical)}">
<link rel="alternate" hreflang="nl" href="{e_(SITE_URL + nl_path)}">
<link rel="alternate" hreflang="en" href="{e_(SITE_URL + en_path)}">
<link rel="alternate" hreflang="x-default" href="{e_(SITE_URL + nl_path)}">
<meta property="og:site_name" content="Dance Agenda NL">
<meta property="og:title" content="{e_(title)}">
<meta property="og:description" content="{e_(desc)}">
<meta property="og:url" content="{e_(canonical)}">
<meta property="og:type" content="website">
<meta property="og:locale" content="{L[lang]['og_locale']}">
<meta property="og:locale:alternate" content="{L[other]['og_locale']}">
<meta property="og:image" content="{e_(og)}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{root}assets/favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@300;400;600&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{root}assets/style.css">
{IMGFAIL_JS}
{head}
</head>
<body data-root="{root}" data-lang="{lang}" data-alt="{root}{alt}" data-preset='{e_(json.dumps(preset))}' data-home="{1 if active == 'weekend' and app is not None else 0}">
<a class="skip" href="#main">{'Naar de inhoud' if lang == 'nl' else 'Skip to content'}</a>
<header><div class="wrap"><nav aria-label="{nav['menu']}">
  <a class="logo" href="{root}{P(lang, 'home')}"><span class="dots" aria-hidden="true"><i style="--c:var(--accent)"></i><i style="--c:var(--trance)"></i><i style="--c:var(--techno)"></i></span>Dance Agenda NL</a>
  <div class="tabs">{tabs}</div>
  <form class="hsearch" role="search" action="{root}{P(lang, 'agenda')}" method="get"><label>{icon('search', 16)}<input id="q" name="q" type="search" placeholder="{nav['search']}" aria-label="{nav['search_label']}"></label></form>
  {switch}
</nav></div></header>
<div class="langbar" id="langbar" hidden><div class="wrap"><a href="{root}{en_path}" lang="en">Read this site in English →</a><button type="button" class="x" id="langClose" aria-label="Close">×</button></div></div>
<main id="main">
{body}
</main>
<footer><div class="wrap">
  <div class="fgrid">
    <div><h4>Dance Agenda NL</h4><p>{T(lang, 'tagline')}</p></div>
    <div><h4>{T(lang, 'discover')}</h4>{''.join(f'<p><a href="{root}{P(lang, p)}">{nav[k]}</a></p>' for k, p in TABS[1:])}</div>
    {('<div><h4>' + T(lang, 'organiser') + '</h4>' + (f'<p><a href="{e_(form)}" target="_blank" rel="noopener">{T(lang, "add_party")}</a></p>' if form else '') + (f'<p>{T(lang, "contact")} <a href="mailto:{e_(contact)}">{e_(contact)}</a></p>' if contact else '') + '</div>') if (form or contact) else ''}
  </div>
  <p class="small" id="upd" data-d="{UPDATED_ISO}">{T(lang, 'updated', d=UPDATED[lang])}</p>
</div></footer>
<nav class="bottombar" aria-label="{nav['menu']}">{bottom}</nav>
<div class="sheet" id="moreSheet" hidden><div class="backdrop" data-close></div>
  <div class="panel" role="dialog" aria-modal="true" aria-labelledby="moreTitle"><div class="handle" aria-hidden="true"></div>
    <div class="shead"><h2 id="moreTitle">{nav['more']}</h2><button class="x" type="button" data-close aria-label="{T(lang, 'close')}">×</button></div>
    <div class="sbody morelist"><a href="{root}{P(lang, 'clubs')}"{cur('clubs')}>{nav['clubs']}</a><a href="{root}{P(lang, 'genres')}"{cur('genres')}>{nav['genres']}</a>
      <div class="fgroup"><span class="flabel">{nav['language']}</span>{switch}</div></div>
  </div></div>
{app_js}
<script src="{root}assets/app.js" defer></script>
</body>
</html>
"""


# ------------------------------------------------------------------ lijsten

def has_img(e: dict) -> bool:
    """Alleen zelf gehoste afbeeldingen (site/img/) tonen; geen hotlinks naar andere sites."""
    im = e.get("image") or ""
    return im.startswith("img/") and (SRC / im).exists()


def g0(e: dict) -> str:
    return (e.get("genres") or ["techno"])[0]


def credit(e: dict, lang: str) -> str:
    """Bronvermelding volgens image_type: "Beeld: <feest/organisator>" of "Beeld: <club> (locatie)"."""
    kind, who = e.get("image_type"), e.get("image_credit") or e.get("venue") or e.get("source") or ""
    if not has_img(e) or kind == "gegenereerd" or not who:
        return ""
    return T(lang, "credit_loc" if kind == "locatie" else "credit", src=e_(who))


def variant(e: dict) -> int:
    """0, 1 of 2: zelfde berekening als in app.js, zodat posters naast elkaar verschillen."""
    return sum(ord(c) for c in e.get("id", "")) % 3


def poster_date(e: dict, lang: str) -> str:
    d = dt.date.fromisoformat(e["start"])
    return f'{L[lang]["days"][d.weekday()].capitalize()} {d.day} {L[lang]["months"][d.month - 1]}'


def poster(e: dict, lang: str, small: bool = False) -> str:
    """Gegenereerde posterkaart in de genrekleur (alleen HTML/CSS, geen bestand per feest)."""
    g = g0(e)
    cls = f"poster pg-{g} pv{variant(e)}"
    if small:
        ini = "".join(w[0] for w in re.findall(r"[A-Za-z0-9À-ÿ]+", e["name"])[:2]).upper() or "•"
        return f'<span class="{cls} sm" aria-hidden="true"><b>{e_(ini)}</b></span>'
    where = e.get("venue") or e.get("city") or ""
    return (f'<span class="{cls}" role="img" aria-label="{e_(e["name"])}"><span class="pbox"><b class="pn">{e_(e["name"])}</b>'
            f'<small class="pm">{e_(poster_date(e, lang))}{"<br>" + e_(where) if where else ""}</small></span></span>')


ONERR = ""  # kapotte afbeelding: IMGFAIL_JS vangt de fout op en toont de gegenereerde poster
IMGFAIL_JS = ("<script>document.addEventListener('error',function(v){var i=v.target;if(!i||i.tagName!=='IMG')return;"
              "var p=i.closest('.th,.eimg,.soundcard,.ctile');if(!p)return;p.classList.add('noimg');"
              "p.querySelectorAll('img').forEach(function(x){x.remove()})},true)</script>")


def initials(e: dict) -> str:
    return "".join(w[0] for w in re.findall(r"[A-Za-z0-9À-ÿ]+", e["name"])[:2]).upper() or "•"


def portrait(e: dict) -> bool:
    return e.get("image_h", 0) > e.get("image_w", 1) * 1.08


def thumb(e: dict, root: str, lang: str = "nl") -> str:
    img = (f'<img src="{root}{e_(e.get("thumb") or e["image"])}" alt="" width="56" height="56" loading="lazy" decoding="async"{ONERR}>'
           if has_img(e) else poster(e, lang, small=True))
    return (f'<span class="th pg-{g0(e)} pv{variant(e)}" style="--c:var(--{g0(e)})" data-i="{e_(initials(e))}" '
            f'aria-hidden="true">{img}</span>')


def cover(e: dict, root: str, alt: str = "", lang: str = "nl", full: bool = False) -> str:
    """Beeld voor kaarten (16:10-uitsnede) of de feestpagina (volledig); anders de posterkaart."""
    if has_img(e):
        if not full and (portrait(e) or e.get("image_type") in ("flyer", "festival")):  # flyer heel tonen, op een vervaagde versie van zichzelf
            bg = e.get("card") if e.get("card") and (SRC / e["card"]).exists() else e["image"]
            return (f'<span class="fit"><img class="fbg" src="{root}{e_(bg)}" alt="" aria-hidden="true" loading="lazy" decoding="async"{ONERR}>'
                    f'<img class="ffg" src="{root}{e_(e["image"])}" alt="{e_(alt)}" width="{e.get("image_w", 800)}" '
                    f'height="{e.get("image_h", 1000)}" loading="lazy" decoding="async"{ONERR}></span>')
        if not full and e.get("card") and (SRC / e["card"]).exists():
            return (f'<img src="{root}{e_(e["card"])}" alt="{e_(alt)}" width="640" height="400" loading="lazy" decoding="async"{ONERR}>')
        return (f'<img src="{root}{e_(e["image"])}" alt="{e_(alt)}" width="{e.get("image_w", 800)}" '
                f'height="{e.get("image_h", 500)}" loading="lazy" decoding="async"{ONERR}>')
    return poster(e, lang)


def static_row(e: dict, lang: str, root: str, show_date: bool = True) -> str:
    d = dt.date.fromisoformat(e["start"])
    D, M = L[lang]["days"], L[lang]["months"]
    where = ", ".join(e_(x) for x in [e.get("venue"), e.get("city")] if x)
    bits = []
    if show_date:
        bits.append(f"{D[d.weekday()][:2]} {d.day} {M[d.month - 1][:3]}")
    if e.get("time_start"):
        bits.append(e_(e["time_start"]))
    bits.append(where)
    tk = ticket_url(e)
    tags = "".join(f'<span class="tag" style="--c:var(--{g})">{L[lang]["genres"][g]}</span>' for g in e["genres"] if g in GENRE_KEYS)
    if e.get("festival"):
        tags += f'<span class="tag f">{T(lang, "festival")}</span>'
    if e.get("sold_out"):
        act = f'<a class="so" href="{e_(ticketswap_url(e))}" target="_blank" rel="noopener">{T(lang, "soldout_short")}</a>'
    else:
        act = f'<a class="tk" href="{e_(tk)}" target="_blank" rel="noopener">{T(lang, "tickets_btn")}</a>' if tk else ""
    return (f'<div class="lrow">{thumb(e, root, lang)}'
            f'<a class="main" href="{root}{P(lang, "event", e["id"])}"><b>{e_(e["name"])}</b>'
            f'<span class="meta">{" · ".join(b for b in bits if b)}</span><span class="rtags">{tags}</span></a>'
            f'<div class="side">{tags}{act}</div></div>')


def static_days(items: list[dict], lang: str, root: str, limit: int = 40) -> str:
    out, cur = "", ""
    D, M = L[lang]["days"], L[lang]["months"]
    for e in items[:limit]:
        if e["start"] != cur:
            if cur:
                out += "</div>"
            cur = e["start"]
            d = dt.date.fromisoformat(cur)
            label = f"{D[d.weekday()]} {d.day} {M[d.month - 1]}"
            out += f'<div class="day"><h3 class="dayh">{label[0].upper() + label[1:]}</h3>'
        out += static_row(e, lang, root, show_date=False)
    return f'<div class="days">{out}</div></div>' if out else f'<p class="empty">{T(lang, "no_upcoming")}</p>'


def card(e: dict, lang: str, root: str, day: bool = False, home: bool = False) -> str:
    d = dt.date.fromisoformat(e["start"])
    when = (L[lang]["days"][d.weekday()].capitalize() + " " if day else "") + nice_date(e, lang, short=True)
    if e.get("end") and not day:
        x = dt.date.fromisoformat(e["end"])
        when += f' – {x.day} {L[lang]["months"][x.month - 1]}'
    g = g0(e)
    tag = f'<span class="tag" style="--c:var(--{g})">{L[lang]["genres"][g]}</span>' if g in GENRE_KEYS else ""
    return (f'<a class="ecard" href="{root}{P(lang, "event", e["id"])}"><span class="eimg pg-{g} pv{variant(e)}" style="--c:var(--{g})" data-n="{e_(e["name"])}">{poster(e, lang) if home and not good_img(e) else cover(e, root, lang=lang)}'
            f'{"<span class=so>" + T(lang, "soldout") + "</span>" if e.get("sold_out") else ""}</span>'
            f'<span class="ebody"><small>{e_(when)}</small><b>{e_(e["name"])}</b>'
            f'<span class="meta">{", ".join(e_(x) for x in [e.get("venue"), e.get("city")] if x)}</span>{tag}</span></a>')


def filter_bar(lang: str, home: bool) -> str:
    """Eén filterbalk met één uitklapmenu (desktop en mobiel). Het menu klapt open onder de balk
    en duwt de inhoud omlaag; alle keuzes zijn ronde pillen in hetzelfde format."""
    days = (f'<div class="frow scroll daytabs" id="dayTabs" role="group" aria-label="{T(lang, "weekend_days")}"></div>'
            if home else "")
    return f'''<div class="bar" id="agenda-bar"><div class="wrap">
  {days}
  <div class="fbar">
    <button class="pill fbtn" type="button" id="fBtn" aria-expanded="false" aria-controls="fpanel">{icon('filter', 16)}<span>{T(lang, 'filters')}</span></button>
    <div class="active scroll" id="activeF"></div>
    <div class="fcount"><span id="count"></span><button class="clear" type="button" data-reset hidden id="clearBtn">{T(lang, 'clear')}</button></div>
  </div>
  <div class="fpanel" id="fpanel" hidden>
    <div class="fcols">
      <div class="fgroup"><span class="flabel">{T(lang, 'when')}</span><div class="pills" id="when" role="group" aria-label="{T(lang, 'when')}"></div></div>
      <div class="fgroup fwhere"><span class="flabel">{T(lang, 'where')}</span><div class="pills" id="cityPills" role="group" aria-label="{T(lang, 'where')}"></div></div>
      <div class="fgroup"><span class="flabel">{T(lang, 'genre')}</span><div class="pills" id="genrePills" role="group" aria-label="{T(lang, 'genre')}"></div></div>
      <div class="fgroup"><span class="flabel">{T(lang, 'type')}</span><div class="pills" id="typePills" role="group" aria-label="{T(lang, 'type')}"></div></div>
    </div>
    <div class="ffoot"><button class="clear" type="button" data-reset>{T(lang, 'clear')}</button><button class="btn" type="button" id="showBtn">{T(lang, 'show_n', n='')}</button></div>
  </div>
</div></div>'''


def app_body(lang: str, root: str, h1: str, lead: str, items: list[dict], *, kicker: str = "", home: bool = False,
             intro: str = "", fest: bool = False, after: str = "") -> str:
    initial = "".join(card(e, lang, root) for e in items[:40]) if fest else static_days(items, lang, root)
    if fest:
        initial = f'<div class="cgrid">{initial}</div>'
    return f'''<div class="wrap phead">
  {f'<p class="kicker">{e_(kicker)}</p>' if kicker else ''}
  <h1>{e_(h1)}</h1>
  {f'<p class="lead" id="lead">{lead}</p>' if lead else ''}
  {f'<p class="intro">{intro}</p>' if intro else ''}
</div>
{filter_bar(lang, home)}
<section id="agenda"><div class="wrap">
  <h2 class="vh" id="resTitle"></h2>
  <div id="list">{initial}</div>
  <div class="more"><button class="btn" id="moreBtn" type="button" hidden></button></div>
  {after}
</div></section>'''


def plain_body(root: str, lang: str, h1: str, sub: str, inner: str, crumbs: str = "") -> str:
    return f'''<section><div class="wrap">
  {crumbs}
  <h1 class="ph1">{e_(h1)}</h1>{f'<p class="sub">{sub}</p>' if sub else ''}
  {inner}
</div></section>'''


# ------------------------------------------------------------------ feestpagina

def event_page(e: dict, lang: str, upcoming: list[dict], past: bool) -> str:
    path = P(lang, "event", e["id"])
    alt = P("en" if lang == "nl" else "nl", "event", e["id"])
    root = "../" * path.count("/")
    tk = ticket_url(e)
    place = ", ".join(x for x in [e.get("venue"), e.get("address") or e.get("city")] if x)
    maps = "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote(place) if place else ""
    time = f"{e['time_start']}{' – ' + e['time_end'] if e.get('time_end') else ''}" if e.get("time_start") else ""
    vkey = slug(e.get("venue") or "")
    tags = "".join(f'<span class="tag" style="--c:var(--{g})">{L[lang]["genres"][g]}</span>' for g in e["genres"] if g in GENRE_KEYS)
    if e.get("festival"):
        tags += f'<span class="tag f">{T(lang, "festival")}</span>'
    if past:
        tags += f'<span class="so">{T(lang, "past")}</span>'
    elif e.get("sold_out"):
        tags += f'<span class="so">{T(lang, "soldout")}</span>'
    elif e.get("almost_sold_out"):
        tags += f'<span class="alm">{T(lang, "almost")}</span>'

    def fact(k, v):
        return f"<div><dt>{T(lang, k)}</dt><dd>{v}</dd></div>" if v else ""

    loc = ""
    if place:
        loc = (f'<a class="plink" href="{root}{P(lang, "venue", vkey)}">{e_(e.get("venue"))}</a><br>' if e.get("venue") and vkey in VENUES else
               (f'{e_(e.get("venue"))}<br>' if e.get("venue") else ""))
        loc += f'<a href="{e_(maps)}" target="_blank" rel="noopener">{e_(e.get("address") or e.get("city"))}</a>'
    web, tsw = website_url(e), ticketswap_url(e)
    btns, share = "", ""
    ck = slug(e.get("city") or "")
    city_link = f'{root}{P(lang, "city", ck)}' if ck in CITIES else f'{root}{P(lang, "agenda")}'
    if past:
        btns = f'<a class="btn" href="{city_link}">{T(lang, "past_link", city=e_(e.get("city") or "Nederland"))}</a>'
    else:
        if e.get("sold_out"):
            btns += f'<a class="btn" href="{e_(tsw)}" target="_blank" rel="noopener">{T(lang, "soldout_swap")}</a>'
        elif tk:
            btns += f'<a class="btn" href="{e_(tk)}" target="_blank" rel="noopener">{T(lang, "tickets")}</a>'
        if web:
            btns += f'<a class="btn line" href="{e_(web)}" target="_blank" rel="noopener">{T(lang, "website")}</a>'
        if not e.get("sold_out"):
            btns += f'<a class="btn line" href="{e_(tsw)}" target="_blank" rel="noopener">{T(lang, "ticketswap")}</a>'
        if ok(e.get("instagram")):
            btns += f'<a class="btn line" href="{e_(e["instagram"])}" target="_blank" rel="noopener">{T(lang, "instagram")}</a>'
        if not tk and not e.get("sold_out"):
            btns += f'<p class="note">{T(lang, "tickets_follow")}</p>'
        share_txt = f"{e['name']} · {nice_date(e, lang)}{', ' + e['venue'] if e.get('venue') else ''} {SITE_URL}{path}"
        share = (f'<div class="share"><a href="https://wa.me/?text={urllib.parse.quote(share_txt)}" target="_blank" rel="noopener">{T(lang, "whatsapp")}</a>'
                 f'<a href="{root}{P("nl", "event", e["id"])}event.ics" download="{e["id"]}.ics">{T(lang, "ics")}</a></div>')
    lineup = e.get("lineup") or []
    lu = ('<ul class="lineup">' + "".join(
        (f'<li><a href="{root}{P(lang, "artist", slug(artist(a)))}">{e_(a)}</a></li>' if slug(artist(a)) in ARTISTS else f"<li>{e_(a)}</li>")
        for a in lineup) + "</ul>") if lineup else ""
    tt = "".join(f'<tr><td>{e_(t.get("tijd"))}</td><td>{e_(t.get("artiest"))}</td></tr>' for t in e.get("timetable") or [])
    img = cover(e, root, T(lang, "flyer_of" if e.get("image_type") == "flyer" else "image_of", name=e["name"]), lang, full=True
                ).replace(' loading="lazy"', ' fetchpriority="high"')
    cred = f'<p class="credit">{credit(e, lang)}</p>' if credit(e, lang) else ""
    rel = [x for x in upcoming if x["id"] != e["id"] and x.get("city") == e.get("city")][:4]
    same_city = bool(rel)
    if not rel and past:
        rel = [x for x in upcoming if set(x["genres"]) & set(e["genres"])][:4]
    left = f"<h2>{T(lang, 'lineup')}</h2>{lu}" if lu else ""
    if e.get("description"):
        left += f'<h2 class="mt">{T(lang, "about")}</h2><p class="desc">{e_(e["description"])}</p>'
    right = f'<div><h2>{T(lang, "timetable")}</h2><div class="tscroll"><table class="tt">{tt}</table></div></div>' if tt else ""
    crumb_city = f' › <a href="{city_link}">{e_(e.get("city"))}</a>' if e.get("city") else ""
    more_title = T(lang, "more_in", city=e_(e.get("city"))) if same_city else L[lang]["nav"]["agenda"]
    body = f"""<section id="detail"><div class="wrap">
  {f'<p class="pastbar" role="status">{T(lang, "past")}</p>' if past else ''}
  <p class="crumbs"><a href="{root}{P(lang, 'agenda')}">{L[lang]['nav']['agenda']}</a>{crumb_city}</p>
  <div class="dhero"><div><div class="dimg{' gen' if not has_img(e) else ''}" style="--c:var(--{g0(e)})">{img}</div>{cred}</div>
  <div class="dinfo"><div class="tags">{tags}</div>
  <h1>{e_(e['name'])}</h1>
  <dl class="facts">{fact('date', e_(nice_date(e, lang)))}{fact('time', e_(time))}{fact('location', loc)}{'' if past else fact('price', e_(e.get('price')))}{fact('age', e_(e.get('age')))}</dl>
  <div class="acts">{btns}</div>
  {share}
  </div></div>
  {f'<div class="dgrid"><div>{left}</div>{right}</div>' if left or right else ''}
  {f'<div class="mt2"><h2>{more_title}</h2><div class="dlist">' + ''.join(static_row(x, lang, root) for x in rel) + '</div></div>' if rel else ''}
</div></section>"""
    head = "" if past else f'<script type="application/ld+json">{json_ld(e, lang)}</script>'
    with_ = T(lang, "with", names=", ".join(artist(a) for a in lineup[:5])) if lineup else ""
    desc = T(lang, "event_desc", name=e["name"], date=nice_date(e, lang),
             venue=(", " + e["venue"]) if e.get("venue") else "", city=e.get("city") or "", **{"with": with_})
    return page(lang, path, alt, T(lang, "event_title", name=e["name"], city=e.get("city") or "Nederland"), body, desc=desc,
                active="festivals" if e.get("festival") else "agenda", head=head, og_image=SITE_URL + e["image"] if has_img(e) else "", noindex=past)


def json_ld(e: dict, lang: str) -> str:
    start = iso_dt(e["start"], e.get("time_start"))
    end_day = e.get("end")
    if not end_day and e.get("time_end") and e.get("time_start"):
        end_day = (dt.date.fromisoformat(e["start"]) + dt.timedelta(days=1)).isoformat() if e["time_end"] < e["time_start"] else e["start"]
    addr = {k: v for k, v in {"@type": "PostalAddress", "streetAddress": (e.get("address") or "").split(",")[0].strip() or None,
                              "addressLocality": e.get("city"), "addressCountry": "NL"}.items() if v}
    ld = {
        "@context": "https://schema.org", "@type": "Festival" if e.get("festival") else "MusicEvent",
        "name": e["name"], "startDate": start,
        "eventStatus": "https://schema.org/EventScheduled",
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "location": {"@type": "Place", "name": e.get("venue") or e.get("city"), "address": addr},
        "url": SITE_URL + P(lang, "event", e["id"]),
        "inLanguage": lang,
    }
    if end_day:
        ld["endDate"] = iso_dt(end_day, e.get("time_end"))
    if e.get("description"):
        ld["description"] = e["description"][:500]
    if e.get("lineup"):
        ld["performer"] = [{"@type": "PerformingGroup", "name": artist(a)} for a in e["lineup"][:20]]
    ld["image"] = [SITE_URL + e["image"]] if has_img(e) else [SITE_URL + "assets/og-default.png"]
    tk = ticket_url(e)
    if tk or e.get("sold_out"):
        offer = {"@type": "Offer", "url": tk or ticketswap_url(e),
                 "availability": "https://schema.org/SoldOut" if e.get("sold_out") else "https://schema.org/InStock"}
        if price_num(e.get("price")) is not None:
            offer["price"] = price_num(e.get("price"))
            offer["priceCurrency"] = "EUR"
        ld["offers"] = offer
    web = website_url(e)
    if web:
        ld["organizer"] = {"@type": "Organization", "name": e.get("venue") or e["name"], "url": web}
    return json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")


def ics(e: dict) -> str:
    def d(s):
        return s.replace("-", "")
    start = dt.date.fromisoformat(e["start"])
    end = dt.date.fromisoformat(e.get("end") or e["start"]) + dt.timedelta(days=1)
    if e.get("time_start"):
        st = f"DTSTART;TZID=Europe/Amsterdam:{d(e['start'])}T{e['time_start'].replace(':', '')}00"
        et_date = start + dt.timedelta(days=1) if e.get("time_end") and e["time_end"] < e["time_start"] else start
        if e.get("end"):
            et_date = dt.date.fromisoformat(e["end"])
        et = (f"DTEND;TZID=Europe/Amsterdam:{et_date.strftime('%Y%m%d')}T{e['time_end'].replace(':', '')}00"
              if e.get("time_end") else f"DTEND;TZID=Europe/Amsterdam:{d(e['start'])}T{e['time_start'].replace(':', '')}00")
    else:
        st, et = f"DTSTART;VALUE=DATE:{d(e['start'])}", f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}"
    esc = lambda s: str(s or "").replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")  # noqa: E731
    loc = ", ".join(x for x in [e.get("venue"), e.get("address") or e.get("city")] if x)
    return "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Dance Agenda NL//NL", "CALSCALE:GREGORIAN", "BEGIN:VEVENT",
        f"UID:{e['id']}@dance-agenda-nl", f"DTSTAMP:{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        st, et, f"SUMMARY:{esc(e['name'])}", f"LOCATION:{esc(loc)}", f"URL:{SITE_URL}{P('nl', 'event', e['id'])}",
        "END:VEVENT", "END:VCALENDAR", ""])


# ------------------------------------------------------------------ bouwen

UPDATED: dict[str, str] = {}
UPDATED_ISO = ""
VENUES: dict[str, list] = {}
CITIES: dict[str, list] = {}
ARTISTS: dict[str, list] = {}
PAGES: list[tuple[str, str]] = []  # (nl-pad, en-pad)


def write(rel: str, content: str) -> None:
    p = OUT / rel / "index.html" if (rel == "" or rel.endswith("/")) else OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)


def both(kind: str, key: str, make) -> None:
    """Schrijf een pagina in beide talen. make(lang, path, alt) -> html."""
    nl, en = P("nl", kind, key), P("en", kind, key)
    write(nl, make("nl", nl, en))
    write(en, make("en", en, nl))
    PAGES.append((nl, en))


def weekend_range(today: dt.date) -> tuple[str, str]:
    wd = today.weekday()  # ma=0
    s = today + dt.timedelta(days=4 - wd) if wd <= 3 else today - dt.timedelta(days=wd - 4)
    return max(s, today).isoformat(), (s + dt.timedelta(days=2)).isoformat()


def intro_for(items: list[dict], lang: str, place: str, cities: bool = False) -> str:
    clubs = top_venues(items)
    if len(items) < 3 or not clubs:
        return ""
    s = T(lang, "city_intro", place=e_(place), n=len(items), clubs=e_(join_list(clubs, lang)))
    if cities:
        cc = [c for c, _ in Counter(e.get("city") for e in items if e.get("city")).most_common(2)]
        if cc:
            s += " " + T(lang, "intro_cities", cities=e_(join_list(cc, lang)))
    else:
        gc = Counter(g for e in items for g in e["genres"] if g in GENRE_KEYS).most_common(2)
        if gc:
            s += " " + T(lang, "intro_genres", genres=join_list([L[lang]["genres"][g].lower() for g, _ in gc], lang))
    return s


def good_img(e: dict) -> bool:
    """Beeld dat op de homepage mag: zelf gehost en geen logo, line-up-lijst of te klein beeld."""
    return has_img(e) and e.get("image_ok", True) is not False


def best_images(items: list[dict], n: int) -> list[dict]:
    """Feesten met een goed beeld, flyers eerst, uitgelichte eerst, daarna de grootste afbeeldingen, op datum."""
    withimg = [e for e in items if good_img(e)]
    rank = {"flyer": 0, "festival": 1, "organisator": 2, "locatie": 3}
    withimg.sort(key=lambda e: (rank.get(e.get("image_type"), 2), not e.get("featured"),
                                -(e.get("image_w", 0) * e.get("image_h", 0)) // 200000, e["start"]))
    return withimg[:n]


def sound_image(items: list[dict], g: str, used: set) -> dict | None:
    """Beste beeld voor een genretegel: een staande flyer van een komend feest met dit als hoofdgenre,
    dan een flyer of festivalbeeld met dit genre, dan een foto van de club. Nooit een logo of tekstbeeld."""
    rank = {"flyer": 0, "festival": 1, "locatie": 2}
    c = [e for e in items if good_img(e) and e.get("image_type") in rank and e["image"] not in used]
    c.sort(key=lambda e: (rank[e["image_type"]], g0(e) != g, not portrait(e), len(e.get("genres", [])) > 1, e["start"]))
    return c[0] if c else None


def city_image(items: list[dict]) -> dict | None:
    """Foto van een club in de stad (locatiebeeld), anders de beste flyer van een feest daar."""
    loc = [e for e in items if has_img(e) and e.get("image_type") == "locatie"]
    if loc:
        from collections import Counter
        top = Counter(e["image"] for e in loc).most_common(1)[0][0]
        return next(e for e in loc if e["image"] == top)
    fl = [e for e in items if good_img(e) and e.get("image_type") in ("flyer", "festival")]
    fl.sort(key=lambda e: (not e.get("featured"), e["start"]))
    return fl[0] if fl else None


def collage_pick(events: list[dict], today: dt.date) -> list[dict]:
    """4-5 flyers of festivalbeelden (3 als er minder dan 4 goede zijn): liefst staand en van dit of
    volgend weekend; nooit twee keer hetzelfde beeld."""
    ws, _ = weekend_range(today)
    soon = (dt.date.fromisoformat(ws) + dt.timedelta(days=9)).isoformat()
    cands = [e for e in events if good_img(e) and e.get("image_type") in ("flyer", "festival")]
    cands.sort(key=lambda e: (e["start"] > soon, e.get("image_h", 0) < e.get("image_w", 1), not e.get("featured"), e["start"]))
    out, seen = [], set()
    for e in cands:
        if e["image"] not in seen:
            out.append(e)
            seen.add(e["image"])
        if len(out) == 5:
            break
    return out if len(out) >= 4 else out[:3]


def landing_body(lang: str, root: str, events: list[dict], wk: list[dict], nc: int) -> str:
    nav = L[lang]["nav"]
    # a. hero met collage van echte flyers en festivalbeelden
    col = collage_pick(events, dt.date.today())
    tilt = ["-5", "4", "-2", "6", "-3"]
    collage = "".join(
        f'<a class="fly f{i}" href="{root}{P(lang, "event", e["id"])}" style="--r:{tilt[i]}deg" title="{e_(e["name"])}">'
        f'<img src="{root}{e_(e["image"])}" alt="{e_(T(lang, "flyer_of", name=e["name"]))}" width="{e["image_w"]}" height="{e["image_h"]}"'
        f'{" loading=lazy" if i > 1 else ""} decoding="async"></a>' for i, e in enumerate(col))
    hero = f'''<section class="lhero"><div class="wrap lgrid">
  <div class="lcopy">
    <p class="kicker">{T(lang, "home_kicker")}</p>
    <h1>{T(lang, "home_h1")}</h1>
    <p class="lead">{e_(T(lang, "home_line", n=len(wk), c=nc))}</p>
    <form class="bigsearch" role="search" action="{root}{P(lang, "agenda")}" method="get"><label>{icon("search", 20)}<input name="q" type="search" placeholder="{T(lang, "hero_search")}" aria-label="{T(lang, "hero_search")}"></label><button class="btn" type="submit">{nav["search"]}</button></form>
    <div class="ctas"><a class="btn" href="{root}{P(lang, "weekend")}">{T(lang, "see_weekend")}</a><a class="btn line" href="{root}{P(lang, "agenda")}">{T(lang, "whole_agenda")}</a></div>
  </div>
  {f'<div class="collage n{len(col)}">{collage}</div>' if col else ''}
</div></section>'''
    # b. dit weekend: 6 beeldkaarten (met afbeelding eerst)
    rank = {"flyer": 0, "festival": 1, "organisator": 2, "locatie": 3}
    pick = sorted(wk, key=lambda e: (not good_img(e), rank.get(e.get("image_type"), 4), not e.get("featured"), e["start"]))[:6]
    weekend = f'''<section class="lsec"><div class="wrap">
  <div class="head"><h2>{T(lang, "sec_weekend")}</h2><a class="more-link" href="{root}{P(lang, "weekend")}">{T(lang, "all_weekend", n=len(wk))}</a></div>
  <div class="cgrid">{"".join(card(e, lang, root, day=True, home=True) for e in pick)}</div>
</div></section>''' if pick else ""
    # c. kies je sound
    gcards, used = "", set()
    for g in GENRE_KEYS:
        items = [e for e in events if g in e["genres"]]
        bg = sound_image(items, g, used)
        if bg:
            used.add(bg["image"])
        img = f'<img src="{root}{e_(bg["image"])}" alt="" loading="lazy" decoding="async"{ONERR}>' if bg else ""
        gcards += (f'<a class="soundcard" href="{root}{P(lang, "genre", g)}" style="--c:var(--{g})">{img}'
                   f'<span class="sc-in"><b>{L[lang]["genres"][g]}</b><small>{T(lang, "n_upcoming", n=len(items))}</small></span></a>')
    sound = f'''<section class="lsec soft"><div class="wrap">
  <div class="head"><h2>{T(lang, "sec_sound")}</h2><a class="more-link" href="{root}{P(lang, "genres")}">{nav["genres"]} →</a></div>
  <div class="sounds">{gcards}</div>
</div></section>'''
    # d. festivals
    fests = [e for e in events if e.get("festival")][:12]
    fest = f'''<section class="lsec"><div class="wrap">
  <div class="head"><h2>{T(lang, "sec_fests")}</h2><a class="more-link" href="{root}{P(lang, "festivals")}">{T(lang, "all_fests")}</a></div>
  <div class="hscroll">{"".join(card(e, lang, root, home=True) for e in fests)}</div>
</div></section>''' if fests else ""
    # e. steden
    top = sorted(CITIES.items(), key=lambda kv: -len(kv[1]))[:8]
    tiles = ""
    for k, v in top:
        ci = city_image(v)
        bg = (f'<img src="{root}{e_(ci.get("card") if ci.get("card") and (SRC / ci["card"]).exists() else ci["image"])}" alt="" '
              f'loading="lazy" decoding="async"{ONERR}>') if ci else ""
        tiles += (f'<a class="ctile{" hasimg" if ci else ""}" href="{root}{P(lang, "city", k)}">{bg}<span class="ct-in">'
                  f'<b>{e_(v[0]["city"])}</b><small>{T(lang, "n_upcoming", n=len(v))}</small></span></a>')
    cities = f'''<section class="lsec soft"><div class="wrap">
  <div class="head"><h2>{T(lang, "sec_cities")}</h2><a class="more-link" href="{root}{P(lang, "cities")}">{T(lang, "all_cities")}</a></div>
  <div class="ctiles">{tiles}</div>
</div></section>'''
    return hero + weekend + sound + fest + cities


def main() -> None:
    global UPDATED_ISO
    data = json.loads((SRC / "events.json").read_text())
    today = dt.date.today()
    tiso = today.isoformat()
    events = [e for e in data["events"] if (e.get("end") or e["start"]) >= tiso]
    for e in events:
        e.setdefault("id", f"{e['start']}-{slug(e['name']).replace('-', '')[:24]}")
    ids = {e["id"] for e in events}
    arch_file = ROOT / "data" / "archief.json"
    archive = [e for e in (json.loads(arch_file.read_text()).values() if arch_file.exists() else [])
               if (e.get("end") or e["start"]) < tiso and e["id"] not in ids]
    u = dt.datetime.fromisoformat(data["bijgewerkt"].replace("Z", "+00:00"))
    UPDATED_ISO = u.isoformat()
    for lang in L:
        UPDATED[lang] = f"{u.day} {L[lang]['months'][u.month - 1]}"
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    shutil.copytree(SRC / "assets", OUT / "assets")
    if (SRC / "img").exists():
        shutil.copytree(SRC / "img", OUT / "img", ignore=shutil.ignore_patterns("*.json"))
    pub = json.loads(json.dumps(data))
    for e in pub["events"]:
        if not has_img(e):
            for k in ("image", "thumb", "card", "image_w", "image_h", "image_credit", "image_ok"):
                e.pop(k, None)
            e["image_type"] = "gegenereerd"
        e.pop("image_src", None)
        e.pop("source_url", None)
    (OUT / "events.json").write_text(json.dumps(pub, ensure_ascii=False, separators=(",", ":")))
    PAGES.clear()
    for d in (VENUES, CITIES, ARTISTS):
        d.clear()

    for e in events:
        if e.get("venue") and not re.search(r"geheim|secret|tba", e["venue"], re.I):
            VENUES.setdefault(slug(e["venue"]), []).append(e)
        if e.get("city"):
            CITIES.setdefault(slug(e["city"]), []).append(e)
        for a in e.get("lineup") or []:
            if slug(artist(a)):
                ARTISTS.setdefault(slug(artist(a)), []).append(e)
    provs: dict[str, list] = {}
    for e in events:
        if e.get("region") and e["region"] != "Onbekend":
            provs.setdefault(e["region"], []).append(e)

    # Dit weekend (home)
    ws, we = weekend_range(today)
    wk = [e for e in events if (e.get("end") or e["start"]) >= ws and e["start"] <= we]
    nc = len({e.get("city") for e in wk if e.get("city")})

    def weekend_page(lang, path, alt):
        root = "../" * path.count("/")
        after = f'<div class="more"><a class="btn line" href="{root}{P(lang, "agenda")}?wanneer=next">{T(lang, "next_weekend")}</a></div>'
        body = app_body(lang, root, T(lang, "weekend_h1"), e_(T(lang, "home_line", n=len(wk), c=nc)), wk,
                        kicker=T(lang, "home_kicker"), home=True, after=after)
        return page(lang, path, alt, T(lang, "weekend_title"), body, desc=T(lang, "weekend_desc", n=len(wk), c=nc),
                    active="weekend", app={"when": "weekend"})
    both("weekend", "", weekend_page)

    def landing(lang, path, alt):
        root = "../" * path.count("/") or "./"
        return page(lang, path, alt, T(lang, "home_title"), landing_body(lang, root, events, wk, nc),
                    desc=T(lang, "home_desc"), active="")
    both("home", "", landing)

    def agenda(lang, path, alt):
        root = "../" * path.count("/")
        body = app_body(lang, root, T(lang, "agenda_h1"), "", events)
        return page(lang, path, alt, T(lang, "agenda_title"), body, desc=T(lang, "agenda_desc", n=len(events)),
                    active="agenda", app={"when": "all"})
    both("agenda", "", agenda)

    fests = [e for e in events if e.get("festival")]
    fyear = Counter(e["start"][:4] for e in fests).most_common(1)[0][0] if fests else str(today.year)

    def festivals(lang, path, alt):
        root = "../" * path.count("/")
        body = app_body(lang, root, T(lang, "fest_h1", year=fyear), "", fests, fest=True)
        return page(lang, path, alt, T(lang, "fest_title", year=fyear), body,
                    desc=T(lang, "fest_desc", n=len(fests), names=join_list([e["name"] for e in fests[:3]], lang)),
                    active="festivals", app={"when": "all", "type": "fest"})
    both("festivals", "", festivals)

    for ck, items in CITIES.items():
        def city(lang, path, alt, items=items):
            c = items[0]["city"]
            root = "../" * path.count("/")
            clubs = top_venues(items)
            body = app_body(lang, root, T(lang, "city_h1", city=c), "", items, intro=intro_for(items, lang, c))
            return page(lang, path, alt, T(lang, "city_title", city=c), body, active="cities",
                        desc=T(lang, "city_desc", n=len(items), city=c,
                               clubs=T(lang, "clubs_incl", list=join_list(clubs, lang)) if clubs else ""),
                        app={"when": "weekend" if any(x in wk for x in items) else "all", "place": "c:" + c})
        both("city", ck, city)

    for p, items in provs.items():
        def prov(lang, path, alt, p=p, items=items):
            root = "../" * path.count("/")
            clubs = top_venues(items)
            body = app_body(lang, root, T(lang, "prov_h1", prov=p), "", items, intro=intro_for(items, lang, p, cities=True))
            return page(lang, path, alt, T(lang, "prov_title", prov=p), body, active="cities",
                        desc=T(lang, "city_desc", n=len(items), city=p,
                               clubs=T(lang, "clubs_incl", list=join_list(clubs, lang)) if clubs else ""),
                        app={"when": "all", "place": "p:" + p})
        both("province", slug(p), prov)

    combos = []
    for g in GENRE_KEYS:
        items = [e for e in events if g in e["genres"]]

        def genre(lang, path, alt, g=g, items=items):
            root = "../" * path.count("/")
            gp = L[lang]["genre_parties"][g]
            clubs = top_venues(items)
            intro = intro_for(items, lang, "Nederland" if lang == "nl" else "the Netherlands", cities=True)
            body = app_body(lang, root, T(lang, "genre_h1", gp=gp), e_(L[lang]["genre_txt"][g]), items, intro=intro)
            return page(lang, path, alt, T(lang, "genre_title", gp=gp), body, active="genres",
                        desc=T(lang, "genre_desc", n=len(items), gpl=gp.lower(),
                               clubs=T(lang, "clubs_incl", list=join_list(clubs, lang)) if clubs else ""),
                        app={"when": "all", "g": [g]})
        both("genre", g, genre)
        for ck, citems in CITIES.items():
            combo = [e for e in citems if g in e["genres"]]
            if len(combo) >= 3:
                combos.append((g, ck, combo[0]["city"]))

                def gc(lang, path, alt, g=g, combo=combo):
                    c = combo[0]["city"]
                    root = "../" * path.count("/")
                    gp = L[lang]["genre_parties"][g]
                    clubs = top_venues(combo)
                    desc = T(lang, "genre_desc", n=len(combo), gpl=gp.lower(),
                             clubs=T(lang, "clubs_incl", list=join_list(clubs, lang)) if clubs else "")
                    desc = desc.replace(" in Nederland" if lang == "nl" else " in the Netherlands", f" in {c}")
                    body = app_body(lang, root, T(lang, "combo_h1", gp=gp, city=c), "", combo, intro=intro_for(combo, lang, c))
                    return page(lang, path, alt, T(lang, "combo_title", gp=gp, city=c), body, active="genres", desc=desc,
                                app={"when": "all", "g": [g], "place": "c:" + c})
                both("combo", f"{g}/{ck}", gc)

    for vk, items in VENUES.items():
        def venue(lang, path, alt, items=items, vk=vk):
            v = items[0]
            root = "../" * path.count("/")
            sub = e_(", ".join(x for x in [v.get("address"), v.get("city")] if x)) + " · " + T(lang, "upcoming_n", n=len(items))
            if vk in VENUE_SITE:
                sub += f' · <a href="{e_(VENUE_SITE[vk])}" target="_blank" rel="noopener">{T(lang, "website")}</a>'
            crumbs = f'<p class="crumbs"><a href="{root}{P(lang, "clubs")}">{L[lang]["nav"]["clubs"]}</a></p>'
            loc = next((x for x in items if x.get("image_type") == "locatie" and has_img(x)), None)
            banner = (f'<div class="vbanner"><img src="{root}{e_(loc["card"] or loc["image"])}" alt="{e_(v["venue"])}" loading="lazy"></div>'
                      f'<p class="credit">{credit(loc, lang)}</p>' if loc else "")
            body = plain_body(root, lang, T(lang, "venue_h1", venue=v["venue"], city=v.get("city") or ""), sub,
                              banner + static_days(items, lang, root, 200), crumbs)
            nxt = T(lang, "venue_next", name=items[0]["name"], date=nice_date(items[0], lang, short=True))
            return page(lang, path, alt, T(lang, "venue_title", venue=v["venue"], city=v.get("city") or ""), body, active="clubs",
                        desc=T(lang, "venue_desc", n=len(items), venue=v["venue"], city=v.get("city") or "", next=nxt))
        both("venue", vk, venue)

    for ak, items in ARTISTS.items():
        name = next(artist(a) for a in items[0]["lineup"] if slug(artist(a)) == ak)

        def art(lang, path, alt, name=name, items=items):
            root = "../" * path.count("/")
            body = plain_body(root, lang, T(lang, "artist_h1", a=name), T(lang, "upcoming_n", n=len(items)),
                              static_days(items, lang, root, 200))
            return page(lang, path, alt, T(lang, "artist_title", a=name), body, active="agenda",
                        desc=T(lang, "artist_desc", a=name, n=len(items), venue=items[0].get("venue") or items[0].get("city") or "",
                               date=nice_date(items[0], lang, short=True)))
        both("artist", ak, art)

    for e in events:
        both("event", e["id"], lambda lang, path, alt, e=e: event_page(e, lang, events, past=False))
        write(P("nl", "event", e["id"]) + "event.ics", ics(e))
    for e in archive:
        both("event", e["id"], lambda lang, path, alt, e=e: event_page(e, lang, events, past=True))

    def tiles(rows):
        return '<ul class="plist">' + "".join(f'<li><a href="{h}">{e_(t)}<small>{n}</small></a></li>' for h, t, n in rows) + "</ul>"

    def clubs(lang, path, alt):
        root = "../" * path.count("/")
        rows = sorted(((f'{root}{P(lang, "venue", k)}', f"{v[0]['venue']}, {v[0].get('city') or ''}", len(v)) for k, v in VENUES.items()),
                      key=lambda r: r[1].lower())
        return page(lang, path, alt, T(lang, "clubs_title"), plain_body(root, lang, T(lang, "clubs_h1"), T(lang, "clubs_sub"), tiles(rows)),
                    active="clubs", desc=T(lang, "clubs_desc", n=len(VENUES)))
    both("clubs", "", clubs)

    def cities(lang, path, alt):
        root = "../" * path.count("/")
        sub = T(lang, "cities_sub") + " " + " · ".join(f'<a href="{root}{P(lang, "province", slug(p))}">{e_(p)}</a>' for p in sorted(provs))
        rows = sorted(((f'{root}{P(lang, "city", k)}', v[0]["city"], len(v)) for k, v in CITIES.items()), key=lambda r: r[1].lower())
        return page(lang, path, alt, T(lang, "cities_title"), plain_body(root, lang, T(lang, "cities_h1"), sub, tiles(rows)),
                    active="cities", desc=T(lang, "cities_desc"))
    both("cities", "", cities)

    def genres(lang, path, alt):
        root = "../" * path.count("/")
        cards = "".join(
            f'<a class="gcard" href="{root}{P(lang, "genre", g)}" style="--c:var(--{g})"><h2>{L[lang]["genre_parties"][g]}'
            f'<small>{sum(g in e["genres"] for e in events)}</small></h2><p>{L[lang]["genre_txt"][g]}</p></a>' for g in GENRE_KEYS)
        extra = ("<div class='mt2'>" + tiles((f'{root}{P(lang, "combo", f"{g}/{k}")}', f'{L[lang]["genre_parties"][g]} in {c}',
                                               sum(g in e["genres"] for e in CITIES[k])) for g, k, c in combos) + "</div>") if combos else ""
        return page(lang, path, alt, T(lang, "genres_title"),
                    plain_body(root, lang, T(lang, "genres_h1"), T(lang, "genres_sub"), f'<div class="genres">{cards}</div>{extra}'),
                    active="genres", desc=T(lang, "genres_desc"))
    both("genres", "", genres)

    nf = f"""<section><div class="wrap"><h1 class="ph1">{T('nl', 'nf_h1')}</h1>
<p class="sub">{T('nl', 'nf_text')} <a href="{BASE_PATH}">{T('nl', 'nf_link')}</a> · <a href="{BASE_PATH}en/" lang="en">{T('en', 'nf_link')}</a></p></div></section>"""
    (OUT / "404.html").write_text(page("nl", "", "en/", T("nl", "nf_title") + " · Dance Agenda NL", nf, desc="", noindex=True)
                                  .replace('data-root="./"', f'data-root="{BASE_PATH}"').replace('data-alt="./', f'data-alt="{BASE_PATH}')
                                  .replace('href="./', f'href="{BASE_PATH}').replace('src="./', f'src="{BASE_PATH}')
                                  .replace('action="./', f'action="{BASE_PATH}'))

    lastmod = u.date().isoformat()
    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    past_paths = {P("nl", "event", e["id"]) for e in archive}
    for nl, en in PAGES:
        if nl in past_paths:
            continue
        alts = (f'<xhtml:link rel="alternate" hreflang="nl" href="{e_(SITE_URL + nl)}"/>'
                f'<xhtml:link rel="alternate" hreflang="en" href="{e_(SITE_URL + en)}"/>'
                f'<xhtml:link rel="alternate" hreflang="x-default" href="{e_(SITE_URL + nl)}"/>')
        for p in (nl, en):
            sm.append(f"<url><loc>{e_(SITE_URL + p)}</loc><lastmod>{lastmod}</lastmod>{alts}</url>")
    sm.append("</urlset>")
    (OUT / "sitemap.xml").write_text("\n".join(sm) + "\n")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}sitemap.xml\n")
    print(f"{len(PAGES) * 2} pagina's gebouwd in {OUT} ({len(archive)} voorbije feesten)")


if __name__ == "__main__":
    main()
