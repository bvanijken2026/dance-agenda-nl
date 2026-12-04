#!/usr/bin/env python3
"""Bouwt de website in _site/ uit site/ (assets) en site/events.json.

Maakt echte pagina's voor Google: per feest, stad, provincie, genre, club en artiest,
plus een .ics-bestand per feest, sitemap.xml en robots.txt.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import shutil
import sys
import unicodedata
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "site"
OUT = Path(os.environ.get("OUT_DIR", ROOT / "_site"))
SITE_URL = os.environ.get("SITE_URL", "https://bvanijken2026.github.io/dance-agenda-nl/").rstrip("/") + "/"
CONFIG = json.loads((ROOT / "data" / "config.json").read_text()) if (ROOT / "data" / "config.json").exists() else {}

GENRES = {"house": "House", "hardhouse": "Hard house", "trance": "Trance", "techno": "Techno"}
GENRE_TXT = {
    "house": "Warme grooves, disco en deep house tot tech house.",
    "hardhouse": "Snelle, harde bounce en hard groove.",
    "trance": "Euforische melodieën, van uplifting tot psytrance.",
    "techno": "Donker, hypnotiserend en rauw, van club tot loods.",
}
MONTHS = "januari februari maart april mei juni juli augustus september oktober november december".split()
DAYS = "maandag dinsdag woensdag donderdag vrijdag zaterdag zondag".split()
AGG = re.compile(r"djguide\.nl|technoairlines\.com|podiuminfo\.nl|festivalinfo\.nl|rts\.fm|trance-family\.com|partyflock\.nl|ra\.co/|residentadvisor")
SOURCES = json.loads((ROOT / "data" / "sources.json").read_text())["bronnen"] if (ROOT / "data" / "sources.json").exists() else []
VENUE_SITE = {}
for _s in SOURCES:
    if _s.get("url") and not re.search(r"thisiseindhoven|uitagenda|discover-utrecht|denhaag\.com", _s["url"]):
        _p = urllib.parse.urlsplit(_s["url"])
        VENUE_SITE[re.sub(r"[^a-z0-9]+", "-", _s["naam"].lower()).strip("-")] = f"{_p.scheme}://{_p.netloc}/"
ICON_FILTER = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M3 5h18M6 12h12M10 19h4"/></svg>'
ICON_SEARCH = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>'
e_ = lambda s: html.escape(str(s or ""), quote=True)  # noqa: E731


def slug(s: str) -> str:
    s = (s or "").replace("ø", "o").replace("Ø", "O")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def artist(a: str) -> str:
    return re.sub(r"\s*\(.*?\)", "", a).strip()


def nice_date(e: dict) -> str:
    d = dt.date.fromisoformat(e["start"])
    s = f"{DAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]} {d.year}"
    if e.get("end"):
        x = dt.date.fromisoformat(e["end"])
        s += f" t/m {DAYS[x.weekday()]} {x.day} {MONTHS[x.month - 1]}"
    return s


def ok(u: str | None) -> str | None:
    return u if u and not AGG.search(u) else None


def ticket_url(e: dict) -> str | None:
    return ok(e.get("tickets")) or (ok(e.get("url")) if e.get("url") != e.get("website") else None)


def website_url(e: dict) -> str | None:
    """Site van de organisator, anders van de club."""
    return ok(e.get("website")) or ok(e.get("url")) or VENUE_SITE.get(slug(e.get("venue") or "")) or VENUE_SITE.get(slug(e.get("source") or ""))


def ticketswap_url(e: dict) -> str:
    return e.get("ticketswap") or "https://www.ticketswap.com/search?query=" + urllib.parse.quote(e["name"])


# ------------------------------------------------------------------ layout

def page(title: str, body: str, *, root: str, desc: str = "", path: str = "", head: str = "",
         preset: dict | None = None, home: bool = False, app: bool = False, active: str = "") -> str:
    def cur(k: str) -> str:
        return ' aria-current="page"' if k == active else ""
    form = CONFIG.get("formulier_url")
    nav_add = f'<a href="{e_(form)}" target="_blank" rel="noopener">Feest toevoegen</a>' if form else ""
    foot_add = (f'<p><a href="{e_(form)}" target="_blank" rel="noopener">Zet je feest gratis in de agenda</a></p>'
                if form else "")
    contact = CONFIG.get("contact_email")
    foot_contact = f'<p>Fout gezien? Mail <a href="mailto:{e_(contact)}">{e_(contact)}</a></p>' if contact else ""
    canonical = SITE_URL + path
    return f"""<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{e_(title)}</title>
<meta name="description" content="{e_(desc)}">
<link rel="canonical" href="{e_(canonical)}">
<meta property="og:title" content="{e_(title)}">
<meta property="og:description" content="{e_(desc)}">
<meta property="og:url" content="{e_(canonical)}">
<meta property="og:type" content="website">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@300;400;600&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{root}assets/style.css">
{head}
</head>
<body data-root="{root}" data-preset='{e_(json.dumps(preset or {}))}' data-home="{1 if home else 0}">
<header><div class="wrap"><nav aria-label="Hoofdmenu">
  <a class="logo" href="{root}"><span class="dots" aria-hidden="true"><i style="--c:var(--accent)"></i><i style="--c:var(--trance)"></i><i style="--c:var(--techno)"></i></span>Dance Agenda NL</a>
  <div class="tabs">
    <a href="{root}"{cur('agenda')}>Agenda</a>
    <a href="{root}festivals/"{cur('festivals')}>Festivals</a>
    <a href="{root}steden/"{cur('steden')}>Steden</a>
    <a href="{root}clubs/"{cur('clubs')}>Clubs</a>
    {nav_add}
  </div>
  <form class="hsearch" role="search" action="{root}" method="get"><label>{ICON_SEARCH}<input id="q" name="q" type="search" placeholder="Zoeken" aria-label="Zoek feest, artiest of club"></label></form>
</nav></div></header>
{body}
<footer id="over"><div class="wrap">
  <div class="fgrid">
    <div><h4>Dance Agenda NL</h4><p>Alle house, hard house, trance en techno feesten in Nederland op één plek, met directe links naar tickets.</p></div>
    <div><h4>Ontdek</h4><p><a href="{root}festivals/">Festivals</a></p><p><a href="{root}steden/">Per stad</a></p><p><a href="{root}clubs/">Per club</a></p><p><a href="{root}genres/">Per genre</a></p></div>
    {('<div><h4>Organisator?</h4>' + foot_add + foot_contact + '</div>') if (foot_add or foot_contact) else ''}
  </div>
  <p class="small" id="upd">Elke week bijgewerkt. Laatst bijgewerkt op {UPDATED}.</p>
</div></footer>
{'<script src="' + root + 'assets/app.js" defer></script>' if app else ''}
</body>
</html>
"""


def agenda_body(h1: str, intro: str, *, home: bool) -> str:
    hero_extra = ""
    if home:
        hero_extra = """
  <div class="collage" aria-hidden="true">
    <div class="ph ph1">""" + ART1 + """</div>
    <div class="ph ph2">""" + ART2 + """</div>
  </div>"""
    ctas = ('<div class="ctas"><a class="btn" href="#agenda">Bekijk dit weekend</a>'
            '<button class="btn ghost" type="button" data-w="all">Hele agenda →</button></div>') if home else ""
    extra = ""
    if home:
        extra = """
<section class="soft weeks" id="volgend"><div class="wrap">
  <div class="head"><div><h2>Volgend weekend</h2><p class="sub" id="nextSub"></p></div></div>
  <div id="nextList"></div>
  <div class="more" id="nextMoreWrap"><button class="btn line" id="nextMore" type="button" data-w="next" hidden>Alles van volgend weekend</button></div>
</div></section>
<section id="festivals"><div class="wrap">
  <div class="head"><div><h2>Festivals die eraan komen</h2><p class="sub">De grote dagen van het jaar, op datum.</p></div>
  <a class="btn ghost" href="festivals/">Alle festivals →</a></div>
  <div class="fests" id="festList"></div>
</div></section>
<section class="soft" id="steden"><div class="wrap">
  <div class="head"><div><h2>Uitgaan per stad</h2><p class="sub">Kies je stad en zie direct wat er te doen is.</p></div><a class="btn ghost" href="steden/">Alle steden →</a></div>
  <div class="tiles" id="cityTiles"></div>
</div></section>"""
    return f"""<main id="top">
<div class="wrap hero">
  <div>
    <h1>{e_(h1)}</h1>
    <div class="rule"></div>
    <p>{e_(intro)}</p>
    {ctas}
    <div class="stats" id="stats"></div>
  </div>{hero_extra}
</div>

<div class="bar" id="agenda-bar"><div class="wrap">
  <div class="row">
    <div class="seg" role="group" aria-label="Wanneer" id="when"></div>
    <select id="mwhen" class="mwhen" aria-label="Wanneer"></select>
    <button class="fbtn" id="mfBtn" type="button" aria-expanded="false" aria-controls="fpanel">{ICON_FILTER}<span>Filters</span></button>
    <div class="active" id="activeF"></div>
  </div>
  <div class="fpanel" id="fpanel" hidden>
    <div class="fgroup"><span class="flabel">Stad of provincie</span><select id="place" aria-label="Stad of provincie"></select></div>
    <div class="fgroup"><span class="flabel">Genre</span><div class="chips" id="genreChips"></div></div>
    <div class="fgroup"><span class="flabel">Soort</span><div class="seg small" role="group" aria-label="Soort" id="typeSeg"></div></div>
    <div class="fgroup fend"><button class="clear" type="button" data-reset>Wis filters</button><button class="btn" type="button" id="fDone">Toon feesten</button></div>
  </div>
</div></div>

<section id="agenda"><div class="wrap">
  <div class="head"><div><h2 id="resTitle">Dit weekend</h2><p class="sub" id="resSub"></p></div></div>
  <div id="list"><p class="empty">Agenda laden…</p></div>
  <div class="more"><button class="btn" id="moreBtn" type="button" hidden>Meer feesten laden</button></div>
</div></section>
{extra}
</main>"""


# ------------------------------------------------------------------ event page

def event_page(e: dict, events: list[dict]) -> str:
    root = "../../"
    tk = ticket_url(e)
    place = ", ".join(x for x in [e.get("venue"), e.get("address") or e.get("city")] if x)
    maps = "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote(place) if place else ""
    time = f"{e['time_start']}{' – ' + e['time_end'] if e.get('time_end') else ''}" if e.get("time_start") else ""
    vkey = slug(e.get("venue") or e.get("city") or "")
    share_txt = f"{e['name']} · {nice_date(e)}{', ' + e['venue'] if e.get('venue') else ''} {SITE_URL}feest/{e['id']}/"
    tags = "".join(f'<span class="tag" style="--c:var(--{g})">{GENRES[g]}</span>' for g in e["genres"] if g in GENRES)
    if e.get("festival"):
        tags += '<span class="tag f">Festival</span>'
    if e.get("sold_out"):
        tags += '<span class="so">Uitverkocht</span>'
    elif e.get("almost_sold_out"):
        tags += '<span class="alm">Bijna uitverkocht</span>'

    def fact(k, v):
        return f"<div><dt>{k}</dt><dd>{v}</dd></div>" if v else ""

    loc = ""
    if place:
        loc = (f'<a class="plink" href="{root}locatie/{vkey}/">{e_(e.get("venue"))}</a><br>' if e.get("venue") else "")
        loc += f'<a href="{e_(maps)}" target="_blank" rel="noopener">{e_(e.get("address") or e.get("city"))}</a>'
    web = website_url(e)
    tsw = ticketswap_url(e)
    btns = ""
    if e.get("sold_out"):
        btns += f'<a class="btn" href="{e_(tsw)}" target="_blank" rel="noopener">Uitverkocht · Zoek op TicketSwap</a>'
    elif tk:
        btns += f'<a class="btn" href="{e_(tk)}" target="_blank" rel="noopener">Tickets</a>'
    if web:
        btns += f'<a class="btn {"line" if (tk or e.get("sold_out")) else ""}" href="{e_(web)}" target="_blank" rel="noopener">Website</a>'
    if not e.get("sold_out"):
        btns += f'<a class="btn line" href="{e_(tsw)}" target="_blank" rel="noopener">TicketSwap</a>'
    insta = ok(e.get("instagram"))
    if insta:
        btns += f'<a class="btn line" href="{e_(insta)}" target="_blank" rel="noopener">Instagram</a>'
    lineup = e.get("lineup") or []
    lu = ('<ul class="lineup">' + "".join(
        f'<li><a href="{root}artiest/{slug(artist(a))}/">{e_(a)}</a></li>' for a in lineup) + "</ul>") if lineup else ""
    tt = "".join(f'<tr><td>{e_(t.get("tijd"))}</td><td>{e_(t.get("artiest"))}</td></tr>' for t in e.get("timetable") or [])
    img = art_svg(e) + (f'<img src="{e_(e["image"])}" alt="Flyer van {e_(e["name"])}" referrerpolicy="no-referrer" onerror="this.remove()">' if e.get("image") else "")
    rel = [x for x in events if x["id"] != e["id"] and x.get("city") == e.get("city")][:4]
    right = ""
    if tt:
        right = f'<div><h2>Timetable</h2><div style="overflow-x:auto"><table class="tt">{tt}</table></div></div>'
    left = ""
    if lu:
        left += f"<h2>Line-up</h2>{lu}"
    if e.get("description"):
        left += f'<h2 style="margin-top:32px">Over dit feest</h2><p class="desc">{e_(e["description"])}</p>'
    body = f"""<main><section id="detail"><div class="wrap">
  <p class="crumbs"><a href="{root}">Agenda</a> › <a href="{root}stad/{slug(e.get('city') or '')}/">{e_(e.get('city'))}</a></p>
  <div class="dhero"><div class="dimg">{img}</div>
  <div class="dinfo"><div class="tags">{tags}</div>
  <h1>{e_(e['name'])}</h1>
  <dl class="facts">{fact('Datum', e_(nice_date(e)))}{fact('Tijd', e_(time))}{fact('Locatie', loc)}{fact('Prijs', e_(e.get('price')))}{fact('Leeftijd', e_(e.get('age')))}</dl>
  <div class="acts">{btns}</div>
  <div class="share"><a href="https://wa.me/?text={urllib.parse.quote(share_txt)}" target="_blank" rel="noopener">Delen via WhatsApp</a><a href="event.ics" download>Zet in je agenda</a></div>
  </div></div>
  {f'<div class="dgrid"><div>{left}</div>{right}</div>' if left or right else ''}
  {f'<div style="margin-top:56px"><h2>Meer in {e_(e.get("city"))}</h2><div class="dlist">' + ''.join(static_row(x, root) for x in rel) + '</div></div>' if rel else ''}
</div></section></main>"""
    ld = {
        "@context": "https://schema.org", "@type": "MusicEvent", "name": e["name"],
        "startDate": e["start"] + (f"T{e['time_start']}" if e.get("time_start") else ""),
        "eventStatus": "https://schema.org/EventScheduled",
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "location": {"@type": "Place", "name": e.get("venue") or e.get("city"),
                     "address": {"@type": "PostalAddress", "streetAddress": e.get("address") or "",
                                 "addressLocality": e.get("city") or "", "addressCountry": "NL"}},
        "url": f"{SITE_URL}feest/{e['id']}/",
    }
    if e.get("end"):
        ld["endDate"] = e["end"]
    if lineup:
        ld["performer"] = [{"@type": "PerformingGroup", "name": artist(a)} for a in lineup[:20]]
    if e.get("image"):
        ld["image"] = [e["image"]]
    if tk or e.get("sold_out"):
        ld["offers"] = {"@type": "Offer", "url": tk or ticketswap_url(e),
                        "availability": "https://schema.org/SoldOut" if e.get("sold_out") else "https://schema.org/InStock"}
    ld_json = json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")
    head = f'<script type="application/ld+json">{ld_json}</script>'
    desc = f"{e['name']}: {nice_date(e)}{' in ' + e['venue'] if e.get('venue') else ''}, {e.get('city') or ''}. " + \
           (f"Met {', '.join(artist(a) for a in lineup[:5])}. " if lineup else "") + "Tickets, tijden en line-up."
    if e.get("image"):
        head += f'<meta property="og:image" content="{e_(e["image"])}">'
    return page(f"{e['name']} · {e.get('city') or ''} · Dance Agenda NL", body, root=root, desc=desc,
                path=f"feest/{e['id']}/", head=head, active="festivals" if e.get("festival") else "agenda")


def thumb(e: dict) -> str:
    g = (e.get("genres") or ["techno"])[0]
    img = (f'<img src="{e_(e["image"])}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">'
           if e.get("image") else "")
    return f'<span class="th" style="--c:var(--{g})" aria-hidden="true">{img}</span>'


def static_row(e: dict, root: str) -> str:
    d = dt.date.fromisoformat(e["start"])
    where = ", ".join(e_(x) for x in [e.get("venue"), e.get("city")] if x)
    when = f"{DAYS[d.weekday()][:2]} {d.day} {MONTHS[d.month-1][:3]}" + (f" · {e['time_start']}" if e.get("time_start") else "")
    tk = ticket_url(e)
    tags = "".join(f'<span class="tag" style="--c:var(--{g})">{GENRES[g]}</span>' for g in e["genres"] if g in GENRES)
    if e.get("sold_out"):
        act = f'<a class="so" href="{e_(ticketswap_url(e))}" target="_blank" rel="noopener">Uitverkocht → TicketSwap</a>'
    else:
        act = f'<a class="tk" href="{e_(tk)}" target="_blank" rel="noopener">Tickets →</a>' if tk else ""
    return (f'<div class="lrow">{thumb(e)}'
            f'<a class="main" href="{root}feest/{e["id"]}/"><b>{e_(e["name"])}</b><span class="meta">{when} · {where}</span></a>'
            f'<div class="side">{tags}{act}</div></div>')


def list_page(title: str, h1: str, sub: str, items: list[dict], root: str, path: str, desc: str, extra: str = "",
              active: str = "") -> str:
    rows = "".join(static_row(x, root) for x in items) or '<p class="empty">Geen komende feesten gevonden.</p>'
    body = f"""<main><section><div class="wrap">
  <p class="crumbs"><a href="{root}">Agenda</a></p>
  <h1 style="font-size:clamp(32px,4vw,46px)">{e_(h1)}</h1><p class="sub">{sub}</p>{extra}
  <div class="dlist">{rows}</div>
</div></section></main>"""
    return page(title, body, root=root, desc=desc, path=path, active=active)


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
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Dance Agenda NL//NL", "BEGIN:VEVENT",
        f"UID:{e['id']}@dance-agenda-nl", f"DTSTAMP:{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        st, et, f"SUMMARY:{esc(e['name'])}", f"LOCATION:{esc(loc)}", f"URL:{SITE_URL}feest/{e['id']}/",
        "END:VEVENT", "END:VCALENDAR", ""])


def art_svg(e: dict) -> str:
    colors = {"house": "#e8684a", "hardhouse": "#c2418a", "trance": "#2f86d6", "techno": "#3d8a55"}
    c = colors.get((e.get("genres") or ["techno"])[0], "#333")
    seed = sum(ord(ch) * (i + 1) for i, ch in enumerate(e["id"])) or 7
    bars = ""
    for i in range(40):
        seed = seed * 16807 % 2147483647
        h = 20 + seed / 2147483647 * 150
        seed = seed * 16807 % 2147483647
        bars += f'<rect x="{i*20+4}" y="{250-h:.0f}" width="12" height="{h:.0f}" rx="3" fill="#fff" opacity="{.15+seed/2147483647*.35:.2f}"/>'
    return (f'<svg viewBox="0 0 800 500" preserveAspectRatio="xMidYMid slice" role="img" aria-label="{e_(e["name"])}">'
            f'<defs><linearGradient id="ag" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c}"/>'
            f'<stop offset="1" stop-color="#1e1f21"/></linearGradient></defs><rect width="800" height="500" fill="url(#ag)"/>'
            f'<g transform="translate(0,170)">{bars}</g><circle cx="640" cy="120" r="70" fill="#fff" opacity=".12"/></svg>')


ART1 = (SRC / "assets" / "art1.svg").read_text() if (SRC / "assets" / "art1.svg").exists() else ""
ART2 = (SRC / "assets" / "art2.svg").read_text() if (SRC / "assets" / "art2.svg").exists() else ""
UPDATED = ""


def write(rel: str, content: str) -> None:
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)


def main() -> None:
    global UPDATED
    data = json.loads((SRC / "events.json").read_text())
    today = dt.date.today().isoformat()
    events = [e for e in data["events"] if (e.get("end") or e["start"]) >= today]
    for e in events:
        e.setdefault("id", f"{e['start']}-{slug(e['name']).replace('-', '')[:24]}")
    u = dt.datetime.fromisoformat(data["bijgewerkt"].replace("Z", "+00:00"))
    UPDATED = f"{u.day} {MONTHS[u.month - 1]}"
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    shutil.copytree(SRC / "assets", OUT / "assets")
    shutil.copy(SRC / "events.json", OUT / "events.json")

    write("index.html", page("Dance Agenda NL · House, hard house, trance en techno in Nederland",
                             agenda_body("Waar ga jij dit weekend dansen?",
                                         "Alle house, hard house, trance en techno feesten in Nederland op één plek. Van kleine clubnacht tot groot festival.",
                                         home=True),
                             root="./", home=True, app=True, preset={"when": "weekend"}, active="agenda",
                             desc="Alle house, hard house, trance en techno feesten en festivals in Nederland. Bekijk wat er dit weekend te doen is."))

    nf = sum(bool(e.get("festival")) for e in events)
    write("festivals/index.html", page(
        "Dance festivals in Nederland · Dance Agenda NL",
        agenda_body("Festivals", f"Alle {nf} komende house, hard house, trance en techno festivals in Nederland, op datum.", home=False),
        root="../", app=True, preset={"when": "all", "type": "fest"}, path="festivals/", active="festivals",
        desc="Alle house, techno, trance en hard house festivals in Nederland, met line-ups en tickets."))
    urls = ["", "festivals/"]
    cities = sorted({e["city"] for e in events if e.get("city")}, key=str.lower)
    for c in cities:
        n = sum(e.get("city") == c for e in events)
        write(f"stad/{slug(c)}/index.html", page(
            f"Feesten in {c}: house, techno, trance · Dance Agenda NL",
            agenda_body(f"Uitgaan in {c}", f"Alle {n} komende house, hard house, trance en techno feesten in {c}.", home=False),
            root="../../", app=True, preset={"when": "all", "place": "c:" + c}, path=f"stad/{slug(c)}/", active="steden",
            desc=f"Feesten en festivals in {c}: house, hard house, trance en techno. {n} komende feesten met tickets en line-ups."))
        urls.append(f"stad/{slug(c)}/")
    provs = sorted({e.get("region") for e in events if e.get("region") and e.get("region") != "Onbekend"})
    for p in provs:
        write(f"provincie/{slug(p)}/index.html", page(
            f"Feesten in {p} · Dance Agenda NL",
            agenda_body(f"Uitgaan in {p}", f"House, hard house, trance en techno in heel {p}.", home=False),
            root="../../", app=True, preset={"when": "all", "place": "p:" + p}, path=f"provincie/{slug(p)}/", active="steden",
            desc=f"Alle house, hard house, trance en techno feesten in {p}."))
        urls.append(f"provincie/{slug(p)}/")
    for g, label in GENRES.items():
        write(f"genre/{g}/index.html", page(
            f"{label} feesten in Nederland · Dance Agenda NL",
            agenda_body(f"{label} in Nederland", GENRE_TXT[g], home=False),
            root="../../", app=True, preset={"when": "all", "g": [g]}, path=f"genre/{g}/", active="agenda",
            desc=f"Alle {label.lower()} feesten en festivals in Nederland, met tickets en line-ups."))
        urls.append(f"genre/{g}/")

    for e in events:
        write(f"feest/{e['id']}/index.html", event_page(e, events))
        write(f"feest/{e['id']}/event.ics", ics(e))
        urls.append(f"feest/{e['id']}/")

    venues: dict[str, list] = {}
    for e in events:
        if e.get("venue") and not re.search(r"geheim|secret|tba", e["venue"], re.I):
            venues.setdefault(slug(e["venue"]), []).append(e)
    for k, items in venues.items():
        v = items[0]
        write(f"locatie/{k}/index.html", list_page(
            f"{v['venue']} {v.get('city') or ''}: agenda · Dance Agenda NL", v["venue"],
            e_(", ".join(x for x in [v.get("address"), v.get("city")] if x)) + f" · {len(items)} komende feesten"
            + (f' · <a href="{e_(VENUE_SITE[k])}" target="_blank" rel="noopener">Website</a>' if k in VENUE_SITE else ""),
            items, "../../", f"locatie/{k}/", f"Agenda van {v['venue']} in {v.get('city') or ''}: alle komende feesten.", active="clubs"))
        urls.append(f"locatie/{k}/")
    artists: dict[str, list] = {}
    names: dict[str, str] = {}
    for e in events:
        for a in e.get("lineup") or []:
            k = slug(artist(a))
            if k:
                artists.setdefault(k, []).append(e)
                names.setdefault(k, artist(a))
    for k, items in artists.items():
        write(f"artiest/{k}/index.html", list_page(
            f"{names[k]}: waar draait hij of zij? · Dance Agenda NL", names[k], f"Waar draait {e_(names[k])} binnenkort?",
            items, "../../", f"artiest/{k}/", f"Alle komende optredens van {names[k]} in Nederland."))
        urls.append(f"artiest/{k}/")

    def tiles(rows):
        return '<ul class="plist">' + "".join(f'<li><a href="{h}">{e_(t)}<small>{n}</small></a></li>' for h, t, n in rows) + "</ul>"
    write("clubs/index.html", page("Clubs en locaties · Dance Agenda NL", f"""<main><section><div class="wrap">
  <h1 style="font-size:clamp(32px,4vw,46px)">Clubs en locaties</h1><p class="sub">Alle komende nachten per club.</p>
  {tiles(sorted(((f'../locatie/{k}/', f"{v[0]['venue']}, {v[0].get('city') or ''}", len(v)) for k, v in venues.items()), key=lambda r: r[1].lower()))}
</div></section></main>""", root="../", path="clubs/", active="clubs", desc="Alle clubs en locaties met house, hard house, trance en techno in Nederland."))
    write("steden/index.html", page("Steden · Dance Agenda NL", f"""<main><section><div class="wrap">
  <h1 style="font-size:clamp(32px,4vw,46px)">Uitgaan per stad</h1><p class="sub">Of kies een provincie: {' · '.join(f'<a href="../provincie/{slug(p)}/">{e_(p)}</a>' for p in provs)}</p>
  {tiles((f'../stad/{slug(c)}/', c, sum(e.get('city') == c for e in events)) for c in cities)}
</div></section></main>""", root="../", path="steden/", active="steden", desc="Feesten per stad in Nederland."))
    write("genres/index.html", page("Genres · Dance Agenda NL", """<main><section><div class="wrap">
  <h1 style="font-size:clamp(32px,4vw,46px)">Kies je sound</h1><p class="sub">Vier genres, van warme grooves tot snelle kicks.</p>
  <div class="genres">""" + "".join(
        f'<a class="gcard" href="../genre/{g}/" style="--c:var(--{g});text-decoration:none"><h3>{label}<small>{sum(g in e["genres"] for e in events)}</small></h3><p>{GENRE_TXT[g]}</p></a>'
        for g, label in GENRES.items()) + "</div></div></section></main>", root="../", path="genres/",
        desc="House, hard house, trance en techno feesten in Nederland."))
    urls += ["clubs/", "steden/", "genres/"]

    write("404.html", page("Niet gevonden · Dance Agenda NL", """<main><section><div class="wrap"><h1>Deze pagina bestaat niet (meer)</h1>
<p class="sub">Misschien is het feest al voorbij. <a href="/dance-agenda-nl/">Bekijk de agenda</a>.</p></div></section></main>""",
                         root="/dance-agenda-nl/"))
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
          + "".join(f"<url><loc>{e_(SITE_URL + u)}</loc></url>\n" for u in urls) + "</urlset>\n")
    write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}sitemap.xml\n")
    print(f"{len(urls)} pagina's gebouwd in {OUT}")


if __name__ == "__main__":
    main()
