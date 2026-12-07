#!/usr/bin/env python3
"""Wekelijkse update van de dance-agenda.

Leest de bronnen uit data/sources.json (agenda's van clubs en organisatoren)
en optioneel de Ticketmaster Discovery API, haalt daar feesten uit, bepaalt
het genre en schrijft het resultaat naar site/events.json.

Alleen standaardbibliotheek, zodat het zonder installatie draait.
Respecteert robots.txt van elke site en wacht tussen verzoeken.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "site" / "events.json"
REPORT = ROOT / "data" / "laatste-run.md"

USER_AGENT = "DanceAgendaNL/1.0 (+https://github.com/bvanijken2026/dance-agenda-nl)"
DELAY = 2.0  # seconden tussen verzoeken naar dezelfde site
MAX_DETAIL_PAGES = 40  # per bron, als de agenda zelf geen eventdata bevat
KEEP_DAYS = 28
AGG = re.compile(r"djguide\.nl|technoairlines\.com|podiuminfo\.nl|festivalinfo\.nl|rts\.fm|trance-family\.com|partyflock\.nl|ra\.co/|residentadvisor")
ARCHIVE = DATA / "archief.json"  # voorbije feesten: hun pagina blijft bestaan
ARCHIVE_DAYS = 365
IMAGES = DATA / "afbeeldingen.json"  # cache: officiële pagina -> og:image
MAX_IMAGE_FETCHES = 120
JUNK_TITLES = {"events", "event", "agenda", "programma", "program", "tickets", "home", "club", "nieuws", "news"}
DETAIL_FIELDS = ("url", "ticketswap", "time_start", "time_end", "address", "tickets", "price", "lineup", "image",
                 "instagram", "website", "description", "timetable", "age", "sold_out")  # gescrapete feesten die niet meer gezien zijn, zo lang bewaren

sys.path.insert(0, str(Path(__file__).resolve().parent))
from genres import artist_genres, classify, classify_strict, province  # noqa: E402


# ---------------------------------------------------------------- ophalen

_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
_last_hit: dict[str, float] = {}


def allowed(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=20) as r:
                rp.parse(r.read().decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):  # robots.txt afgeschermd: niets ophalen
                rp.disallow_all = True
            else:  # geen robots.txt: alles mag
                rp = None
        except Exception:
            rp = None
        _robots[base] = rp
    rp = _robots[base]
    return True if rp is None else rp.can_fetch(USER_AGENT, url)


def fetch(url: str) -> str:
    host = urllib.parse.urlsplit(url).netloc
    wait = DELAY - (time.time() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "nl,en"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            charset = r.headers.get_content_charset() or "utf-8"
            return r.read().decode(charset, "replace")
    finally:
        _last_hit[host] = time.time()


# ---------------------------------------------------------------- uitlezen

class _PageParser(HTMLParser):
    """Verzamelt JSON-LD blokken en links uit een pagina."""

    def __init__(self) -> None:
        super().__init__()
        self.jsonld: list[str] = []
        self.links: list[str] = []
        self._in_ld = False
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self._in_ld, self._buf = True, []
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])

    def handle_endtag(self, tag):
        if tag == "script" and self._in_ld:
            self.jsonld.append("".join(self._buf))
            self._in_ld = False

    def handle_data(self, data):
        if self._in_ld:
            self._buf.append(data)


def _walk(node):
    if isinstance(node, list):
        for n in node:
            yield from _walk(n)
    elif isinstance(node, dict):
        yield node
        for key in ("@graph", "itemListElement", "item", "subEvent", "event", "events"):
            if key in node:
                yield from _walk(node[key])


def _is_event(node: dict) -> bool:
    t = node.get("@type")
    types = t if isinstance(t, list) else [t]
    return any(isinstance(x, str) and x.endswith("Event") for x in types)


def _text(v) -> str:
    if isinstance(v, list):
        return " ".join(_text(x) for x in v)
    if isinstance(v, dict):
        return _text(v.get("name") or v.get("@value") or "")
    return html.unescape(re.sub(r"<[^>]+>", " ", str(v or ""))).strip()


def _date(v) -> str | None:
    v = str(v or "").strip()
    m = re.match(r"(\d{4})[-/](\d{2})[-/](\d{2})", v)
    if m:
        return "-".join(m.groups())
    m = re.match(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", v)
    return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else None


def _time(v) -> str | None:
    m = re.search(r"[T ](\d{2}:\d{2})", str(v or ""))
    return m.group(1) if m and m.group(1) != "00:00" else None


def _price(offers: dict) -> str | None:
    p = offers.get("price") or offers.get("lowPrice")
    try:
        return f"€{float(str(p).replace(',', '.')):.2f}".replace(".", ",") if p not in (None, "") else None
    except ValueError:
        return None


def events_from_jsonld(page: str, page_url: str) -> list[dict]:
    p = _PageParser()
    p.feed(page)
    found = []
    for raw in p.jsonld:
        try:
            data = json.loads(raw.strip().rstrip(";"))
        except json.JSONDecodeError:
            continue
        for node in _walk(data):
            if not _is_event(node):
                continue
            loc = node.get("location") or {}
            if isinstance(loc, list):
                loc = loc[0] if loc else {}
            addr = loc.get("address") if isinstance(loc, dict) else None
            city = None
            if isinstance(addr, dict):
                city = _text(addr.get("addressLocality"))
            performers = node.get("performer") or []
            if isinstance(performers, dict):
                performers = [performers]
            lineup = [n for n in (_text(p) for p in performers) if n][:40] if isinstance(performers, list) else []
            offers = node.get("offers") or {}
            if isinstance(offers, list):
                offers = offers[0] if offers else {}
            image = node.get("image")
            if isinstance(image, list):
                image = image[0] if image else None
            if isinstance(image, dict):
                image = image.get("url")
            org = node.get("organizer") or {}
            if isinstance(org, list):
                org = org[0] if org else {}
            same = org.get("sameAs", []) if isinstance(org, dict) else []
            same = same if isinstance(same, list) else [same]
            event_url = urllib.parse.urljoin(page_url, str(node.get("url") or page_url))
            street = _text(addr.get("streetAddress")) if isinstance(addr, dict) else ""
            found.append({
                "name": _text(node.get("name")),
                "start": _date(node.get("startDate")),
                "end": _date(node.get("endDate")),
                "time_start": _time(node.get("startDate")),
                "time_end": _time(node.get("endDate")),
                "venue": _text(loc.get("name")) if isinstance(loc, dict) else _text(loc),
                "city": city or None,
                "address": ", ".join(x for x in [street, city or ""] if x) or None,
                "url": event_url,
                "website": event_url,
                "tickets": urllib.parse.urljoin(page_url, str(offers.get("url"))) if isinstance(offers, dict) and offers.get("url") else None,
                "price": _price(offers) if isinstance(offers, dict) else None,
                "sold_out": isinstance(offers, dict) and "soldout" in str(offers.get("availability", "")).lower(),
                "lineup": lineup,
                "image": urllib.parse.urljoin(page_url, str(image)) if image else None,
                "instagram": next((u for u in same if isinstance(u, str) and "instagram.com" in u), None),
                "description": _text(node.get("description"))[:700] or None,
                "text": " ".join([_text(node.get("description"))[:600], " ".join(lineup), _text(node.get("keywords"))]),
            })
    return [e for e in found if e["name"] and e["start"]]


# ---- terugval: pagina zonder Event-gegevens (alleen voor detailpagina's van een feest)

MONTHS = {"jan": 1, "feb": 2, "mrt": 3, "maa": 3, "mar": 3, "apr": 4, "mei": 5, "may": 5, "jun": 6, "jul": 7,
          "aug": 8, "sep": 9, "okt": 10, "oct": 10, "nov": 11, "dec": 12}
_MON = r"(jan|feb|mrt|maart|mar|apr|mei|may|jun|jul|aug|sep|okt|oct|nov|dec)[a-z]*\.?"


def _valid(y: int, m: int, d: int) -> str | None:
    try:
        return dt.date(y, m, d).isoformat()
    except ValueError:
        return None


def _infer_year(m: int, d: int, today: dt.date) -> str | None:
    for y in (today.year, today.year + 1):
        iso = _valid(y, m, d)
        if iso and iso >= (today - dt.timedelta(days=1)).isoformat():
            return iso
    return None


def date_from_url(url: str) -> str | None:
    path = urllib.parse.unquote(urllib.parse.urlsplit(url).path).lower()
    m = re.search(r"(20\d{2})-(\d{2})-(\d{2})", path)
    if m:
        return _valid(*map(int, m.groups()))
    m = re.search(r"(?<!\d)(\d{1,2})-(\d{1,2})-(20\d{2}|\d{2})(?!\d)", path)
    if m:
        d, mo, y = map(int, m.groups())
        return _valid(y if y > 99 else 2000 + y, mo, d)
    m = re.search(r"(?<!\d)(\d{1,2})-" + _MON + r"-(20\d{2})", path)
    if m:
        return _valid(int(m.group(3)), MONTHS[m.group(2)[:3]], int(m.group(1)))
    m = re.match(r"/(\d{1,2})-" + _MON.replace("[a-z]*\\.?", "") + r"-", path)  # /05-dec-feestnaam/ (Thuishaven)
    if m:
        return _infer_year(MONTHS[m.group(2)[:3]], int(m.group(1)), dt.date.today())
    return None


def date_from_text(text: str, today: dt.date) -> str | None:
    t = text.lower()
    m = re.search(r"(?<!\d)(\d{1,2})\s+" + _MON + r"(?:\s+(20\d{2}))?", t)
    if m:
        mo, d = MONTHS[m.group(2)[:3]], int(m.group(1))
        return _valid(int(m.group(3)), mo, d) if m.group(3) else _infer_year(mo, d, today)
    m = re.search(_MON + r"\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})", t)
    if m:
        return _valid(int(m.group(3)), MONTHS[m.group(1)[:3]], int(m.group(2)))
    m = re.search(r"(?<![\d.])(\d{1,2})[-/.](\d{1,2})[-/.](20\d{2})(?![\d])", t)
    if m:
        return _valid(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    return None


def _meta(page: str, prop: str) -> str | None:
    for pat in (rf'<meta[^>]+(?:property|name)=["\']{prop}["\'][^>]+content=["\']([^"\']*)',
                rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]+(?:property|name)=["\']{prop}["\']'):
        m = re.search(pat, page, re.I)
        if m:
            return html.unescape(m.group(1)).strip()
    return None


def visible_text(page: str) -> str:
    body = re.sub(r"(?is)<(script|style|noscript|svg|head|nav|header|footer)\b.*?</\1>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body))).strip()


def title_from_url(url: str, site: str = "") -> str:
    """'/13-dec-thuishaven-w-gaskin-joss-dean-more-hou/' -> 'Gaskin Joss Dean More'."""
    seg = [p for p in urllib.parse.urlsplit(url).path.split("/") if p]
    if not seg:
        return ""
    t = re.sub(r"^\d{1,2}-[a-z]{3}-", "", seg[-1].lower())
    t = re.sub(r"-(hou|tec|tra|hte|mel|nacht|mi?n)$", "", t)
    if site:
        t = re.sub(r"^" + re.escape(slug(site)) + r"-(w-|with-|x-|presents-)?", "", t)
    return " ".join(w.capitalize() if len(w) > 2 else w.upper() if w in ("dj", "mc") else w for w in t.split("-")).strip()


def event_from_html(page: str, page_url: str, today: dt.date | None = None) -> dict | None:
    """Terugval voor feestpagina's zonder schema.org Event: titel, datum en tijden uit de pagina zelf."""
    today = today or dt.date.today()
    title = _meta(page, "og:title")
    if not title:
        m = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
        title = html.unescape(m.group(1)).strip() if m else ""
    title = re.split(r"\s+[|–—-]\s+|\s+\|\s*", title)[0].strip() if title else ""
    site = _meta(page, "og:site_name") or urllib.parse.urlsplit(page_url).netloc.removeprefix("www.").split(".")[0]
    if not title or slug(title) == slug(site):  # titel is alleen de clubnaam: neem de kop of het webadres
        h1 = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", page)
        h1 = html.unescape(re.sub(r"<[^>]+>", " ", h1.group(1))).strip() if h1 else ""
        title = re.sub(r"\s+", " ", h1) if h1 and slug(h1) != slug(site) else title_from_url(page_url, site)
    title = re.sub(r"^\d{1,2}\s+[A-Za-z]{3}\.?\s*[|:–-]\s*", "", title)  # '13 DEC | Thuishaven w/ ...'
    if not title or len(title) > 140:
        return None
    text = visible_text(page)
    m = re.search(r'itemprop=["\']startDate["\'][^>]*(?:content|datetime)=["\']([^"\']+)', page, re.I) \
        or re.search(r'<time[^>]+datetime=["\'](\d{4}-\d{2}-\d{2}[^"\']*)', page, re.I) \
        or re.search(r'property=["\']event:start_time["\'][^>]+content=["\']([^"\']+)', page, re.I)
    start = _date(m.group(1)) if m else None
    via = "pagina" if start else "url"
    start = start or date_from_url(page_url)
    if not start:
        via, start = "tekst", date_from_text(text[:4000], today)
    if not start:
        return None
    tm = re.search(r"(?<!\d)([01]?\d|2[0-3])[:.]([0-5]\d)\s*(?:-|–|tot|to|till|until)\s*([01]?\d|2[0-3])[:.]([0-5]\d)", text[:6000])
    desc = _meta(page, "og:description") or _meta(page, "description") or ""
    image = _meta(page, "og:image")
    return {
        "name": title, "start": start, "end": None,
        "time_start": f"{int(tm.group(1)):02d}:{tm.group(2)}" if tm else None,
        "time_end": f"{int(tm.group(3)):02d}:{tm.group(4)}" if tm else None,
        "venue": None, "city": None, "address": None,
        "url": page_url, "website": page_url, "tickets": None, "price": None,
        "sold_out": bool(re.search(r"\b(uitverkocht|sold out)\b", text[:4000], re.I)),
        "lineup": [], "image": urllib.parse.urljoin(page_url, image) if image else None,
        "instagram": None, "description": desc[:700] or None,
        "text": " ".join([desc[:600], text[:1500]]), "guessed": True, "date_via": via,
    }


def events_from_tribe(data: dict) -> list[dict]:
    out = []
    for ev in data.get("events", []):
        venue = ev.get("venue") or {}
        venue = venue if isinstance(venue, dict) else {}
        cost = ev.get("cost") or ""
        out.append({
            "name": _text(ev.get("title")), "start": _date(ev.get("start_date")), "end": _date(ev.get("end_date")),
            "time_start": _time(ev.get("start_date")), "time_end": _time(ev.get("end_date")),
            "venue": _text(venue.get("venue")) or None, "city": _text(venue.get("city")) or None,
            "address": ", ".join(x for x in [_text(venue.get("address")), _text(venue.get("city"))] if x) or None,
            "url": ev.get("url"), "website": ev.get("url"), "tickets": ev.get("website") or None,
            "price": cost if re.search(r"\d", cost) else None, "sold_out": False, "lineup": [],
            "image": (ev.get("image") or {}).get("url") if isinstance(ev.get("image"), dict) else None,
            "instagram": None, "description": _text(ev.get("excerpt") or ev.get("description"))[:700] or None,
            "text": _text(ev.get("description"))[:800],
        })
    return [e for e in out if e["name"] and e["start"]]


DETAIL_RE = r"/(event|events|agenda|programma|program|tickets?|concert|party|evenement|club|voorstelling)/[^/?]+"


def detail_links(page: str, page_url: str, pattern: str | None = None, dance_first: bool = False) -> list[str]:
    p = _PageParser()
    p.feed(page)
    def bare(h: str) -> str:
        return h.lower().removeprefix("www.")

    host = bare(urllib.parse.urlsplit(page_url).netloc)
    out, seen = [], set()
    for href in p.links:
        u = urllib.parse.urljoin(page_url, href).split("#")[0]
        s = urllib.parse.urlsplit(u)
        if bare(s.netloc) != host or u in seen or u.rstrip("/") == page_url.rstrip("/"):
            continue
        if re.search(r"/(archive|archief|nieuws|news|category|tag)\b", s.path, re.I):
            continue
        if re.search(pattern or DETAIL_RE, s.path, re.I):
            seen.add(u)
            out.append(u)
    if dance_first:  # gemengde zaal: eerst de links die naar een dancefeest klinken
        out.sort(key=lambda u: not DANCE_HINT.search(urllib.parse.urlsplit(u).path))
    return out[:MAX_DETAIL_PAGES]


DANCE_HINT = re.compile(r"techno|house|trance|rave|club|night|nacht|dance|dj|b2b|all-night|allnight|extended|"
                        r"awakenings|verknipt|dekmantel|monday|tuesday|vroegzat|kiss-all|hardgroove|bounce", re.I)


def link_dates(page: str, links: list[str], today: dt.date) -> dict[str, str]:
    """Datum die op de agendapagina naast de link staat (bijv. '11 / December, 2026' bij Garage Noord)."""
    out = {}
    for u in links:
        path = urllib.parse.urlsplit(u).path
        i = page.find(path + '"') if path + '"' in page else page.find(path)
        if i < 0:
            continue
        before = visible_text(page[max(0, i - 900):i])[-220:]
        after = visible_text(page[i:i + 700])[:220]
        hits = [m for m in re.finditer(r"(?<!\d)(\d{1,2})\s*/?\s*" + _MON + r",?\s*(20\d{2})?", before.lower())]
        d = None
        if hits:
            d = date_from_text(hits[-1].group(0).replace("/", " ").replace(",", " "), today)
        d = d or date_from_text(after, today)
        if not d:  # 'FRI 11.12' (RADION): dag.maand zonder jaar
            m = list(re.finditer(r"(?<![\d.])(\d{1,2})\.(\d{1,2})(?![\d.])", before))
            m = m[-1] if m else re.search(r"(?<![\d.])(\d{1,2})\.(\d{1,2})(?![\d.])", after)
            if m and 1 <= int(m.group(2)) <= 12:
                d = _infer_year(int(m.group(2)), int(m.group(1)), today)
        if d:
            out[u] = d
    return out


def scrape_source(src: dict, log: list[str]) -> list[dict]:
    url = src["url"]
    if not allowed(url):
        log.append(f"- {src['naam']}: overgeslagen, robots.txt staat het niet toe")
        return []
    try:
        try:
            page = fetch(url)
        except Exception as e:  # noqa: BLE001
            host = urllib.parse.urlsplit(url).netloc
            if "CERTIFICATE" not in str(e) or host.startswith("www."):
                raise
            url = url.replace(host, "www." + host, 1)  # certificaat geldt vaak alleen voor www.
            page = fetch(url)
    except Exception as e:  # noqa: BLE001
        log.append(f"- {src['naam']}: niet bereikbaar ({e})")
        return []
    if os.environ.get("DIAG_DIR"):  # diagnose: bewaar de agendapagina om de uitlezer te verbeteren
        d = Path(os.environ["DIAG_DIR"])
        d.mkdir(parents=True, exist_ok=True)
        (d / (slug(src["naam"]) + ".html")).write_text(page[:400_000])
    events = events_from_jsonld(page, url)
    via = "agenda"
    if not events:
        via = "detailpagina's"
        guessed = 0
        links = detail_links(page, url, src.get("detail_patroon"), dance_first=not src.get("dance_only"))
        hints = link_dates(page, links, dt.date.today())
        for link in links:
            if not allowed(link):
                continue
            try:
                detail = fetch(link)
            except Exception:  # noqa: BLE001
                continue
            found = events_from_jsonld(detail, link)
            if not found:
                ev = event_from_html(detail, link)
                if ev and ev.pop("date_via", "") == "tekst" and hints.get(link):
                    ev["start"] = hints[link]  # datum naast de link op de agenda is betrouwbaarder
                    ev["date_via_agenda"] = True
                found = [ev] if ev else []
                guessed += len(found)
            events += found
        if guessed:
            via += f", {guessed} zonder eventgegevens"
            dates = [e["start"] for e in events if e.get("guessed") and not e.get("date_via_agenda")]
            bad = {d for d in set(dates) if dates.count(d) >= 3}
            if bad:  # veel feesten op dezelfde datum: die datum komt van de pagina zelf, niet van het feest
                events = [e for e in events if not (e.get("guessed") and not e.get("date_via_agenda") and e["start"] in bad)]
                via += f", {len(dates) - sum(1 for e in events if e.get('guessed'))} zonder betrouwbare datum overgeslagen"
    if not events and "tribe-events" in page:  # WordPress The Events Calendar heeft een openbare API
        api = urllib.parse.urljoin(url, "/wp-json/tribe/events/v1/events?per_page=50")
        try:
            if allowed(api):
                events = events_from_tribe(json.loads(fetch(api)))
                via = "agenda-API"
        except Exception:  # noqa: BLE001
            pass
    log.append(f"- {src['naam']}: {len(events)} feesten gevonden (via {via})")
    for e in events:
        e["source"] = src["naam"]
        e["city"] = e.get("city") or src.get("stad")
        e.pop("date_via_agenda", None)
        e.pop("date_via", None)
        if e.pop("guessed", False):
            if src.get("soort", "club") == "club":
                e["venue"] = e.get("venue") or src["naam"]
            e["onzeker"] = True
            if not src.get("dance_only"):  # gemengde zaal: genre alleen uit titel en omschrijving
                e["text"] = e.get("description") or ""
    return events


def ticketmaster(log: list[str]) -> list[dict]:
    key = os.environ.get("TICKETMASTER_API_KEY")
    if not key:
        log.append("- Ticketmaster: overgeslagen, geen TICKETMASTER_API_KEY ingesteld")
        return []
    out = []
    for page in range(5):
        q = urllib.parse.urlencode({
            "apikey": key, "countryCode": "NL", "classificationName": "Dance/Electronic",
            "size": 200, "page": page, "sort": "date,asc",
        })
        try:
            data = json.loads(fetch("https://app.ticketmaster.com/discovery/v2/events.json?" + q))
        except Exception as e:  # noqa: BLE001
            log.append(f"- Ticketmaster: fout op pagina {page} ({e})")
            break
        for ev in data.get("_embedded", {}).get("events", []):
            venue = (ev.get("_embedded", {}).get("venues") or [{}])[0]
            cls = " ".join(_text(c.get(k)) for c in ev.get("classifications", []) for k in ("genre", "subGenre"))
            out.append({
                "name": ev.get("name", ""),
                "start": ev.get("dates", {}).get("start", {}).get("localDate"),
                "end": None,
                "venue": venue.get("name"),
                "city": (venue.get("city") or {}).get("name"),
                "url": ev.get("url"),
                "tickets": ev.get("url"),
                "time_start": (ev.get("dates", {}).get("start", {}).get("localTime") or "")[:5] or None,
                "address": ", ".join(x for x in [(venue.get("address") or {}).get("line1"), (venue.get("city") or {}).get("name")] if x) or None,
                "lineup": [a.get("name") for a in ev.get("_embedded", {}).get("attractions", []) if a.get("name")],
                "image": max(ev.get("images") or [{}], key=lambda i: i.get("width") or 0).get("url"),
                "text": cls,
                "source": "Ticketmaster",
            })
        if page + 1 >= data.get("page", {}).get("totalPages", 0):
            break
    log.append(f"- Ticketmaster: {len(out)} dance-evenementen opgehaald")
    return out


# ---------------------------------------------------------------- samenvoegen

def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", s)


def key_of(e: dict) -> str:
    return f"{e['start']}-{slug(e['name'])[:24]}"


ABROAD = re.compile(r"\b(croatia|kroati[eë]|belgi[eu]m?|belgi[eë]|germany|duitsland|deutschland|spain|spanje|espa[nñ]a|ibiza|"
                    r"france|frankrijk|portugal|italy|itali[eë]|united kingdom|uk|london|berlin|antwerpen|antwerp|brussel|brussels|gent|"
                    r"tisno|mallorca|malta|greece|griekenland)\b", re.I)


def abroad(raw: dict) -> bool:
    """Feest in het buitenland (bijv. Dekmantel Selectors in Kroatië): niet tonen."""
    return bool(ABROAD.search(f"{raw.get('venue') or ''} {raw.get('address') or ''}"))


def finalize(raw: dict, src: dict | None, today: str, now: str) -> dict | None:
    """Bepaal genre en regio. Geeft None als het geen house/hard house/trance/techno is."""
    if raw["name"].strip().lower() in JUNK_TITLES or abroad(raw):
        return None
    genres, sure = decide_genre(raw, src)
    if not genres:
        return None
    raw = {**raw, "venue": None} if organiser_as_venue(raw.get("venue"), src) else raw
    raw = own_page_links(raw, src)
    if re.search(r"\bnye\b|new year'?s eve|oudejaars", raw["name"], re.I) and raw["start"][5:] not in ("12-31", "01-01"):
        y = re.search(r"\b(20\d\d)\b", raw["name"])
        if not y:
            return None  # oudejaarsfeest met een onbetrouwbare datum
        raw = {**raw, "start": f"{y.group(1)}-12-31", "end": None}
    end = raw.get("end") if raw.get("end") and raw.get("end") > raw["start"] else None
    if end and (dt.date.fromisoformat(end) - dt.date.fromisoformat(raw["start"])).days == 1 \
            and (raw.get("time_end") or "23:59") < "12:00":
        end = None  # nachtfeest dat na middernacht eindigt, geen meerdaags evenement
    if (end or raw["start"]) < today:
        return None
    name = raw["name"].strip()
    return {
        "start": raw["start"], "end": end, "name": name,
        "venue": (raw.get("venue") or None) if slug(raw.get("venue") or "") != slug(raw.get("city") or "") else None,
        "city": raw.get("city"), "region": province(raw.get("city")),
        "genres": genres, "genre_zeker": sure,
        "festival": bool(re.search(r"festival|fest\b|weekender", name, re.I) or (end and end > raw["start"])),
        "url": raw.get("url"), "source": raw.get("source"), "last_seen": now,
        **{k: raw[k] for k in DETAIL_FIELDS if raw.get(k)},
    }


def decide_genre(raw: dict, src: dict | None) -> tuple[list[str] | None, bool]:
    """Genre in deze volgorde: genrewoord in de feestnaam, dan het genre van de club of organisator
    (sources.json), dan de artiesten in de line-up. Onzeker (genre_zeker false) komt in nakijken.md."""
    name, text, lineup = raw["name"], raw.get("text") or "", raw.get("lineup") or []
    by_name, _ = classify(name)
    if by_name is None:
        return None, False  # hardstyle, hardcore enz. in de naam
    by_artist = artist_genres(lineup, name, text)
    src_genres = list((src or {}).get("genres") or [])
    if by_name:
        return by_name, True
    if src_genres:  # club of organisator met een vast genre
        both = [g for g in by_artist if g in src_genres]
        if both:
            return both, True
        if by_artist:  # artiesten wijzen naar een ander genre dan de club: artiesten tellen, maar nakijken
            return by_artist[:2], False
        if src and not src.get("dance_only"):
            strict, _ = classify_strict(name, text)
            return (strict, False) if strict else (None, False)
        return src_genres, len(src_genres) == 1
    if src and not src.get("dance_only"):  # gemengde zaal zonder vast genre
        strict, sure = classify_strict(name, text)
        if strict is None and len(by_artist) and len(lineup) and not re.search(r"\b(band|live|concert|tour)\b", name, re.I):
            return by_artist[:2], False
        if not strict:
            return None, False
        sure = (sure or bool(set(strict) & set(by_artist))) and not raw.get("onzeker")
        return strict, sure
    found, sure = classify(f"{name} {raw.get('venue') or ''} {text}")
    if by_artist and not found:
        return by_artist[:2], False
    if found and by_artist and set(found) & set(by_artist):
        sure = True
    return found, sure and not raw.get("onzeker")


def organiser_as_venue(venue: str | None, src: dict | None) -> bool:
    """'Luminosity' of 'Awakenings' als locatie: dat is de organisator, geen plek."""
    if not venue or not src or src.get("soort", "club") == "club":
        return False
    names = {slug(src["naam"]), *(slug(a) for a in src.get("alias") or [])}
    return slug(venue) in names


def _is_home(u: str | None) -> bool:
    return bool(u) and urllib.parse.urlsplit(u).path.strip("/") in ("", "events", "agenda", "program", "programma", "en", "nl")


def own_page_links(raw: dict, src: dict | None) -> dict:
    """Link nooit naar de homepage of agenda van de club als het feest een eigen (ticket)pagina heeft."""
    raw = dict(raw)
    for k in ("url", "website"):
        if _is_home(raw.get(k)):
            raw[k] = raw.get("tickets") if k == "url" else None
    return raw


def merge_multiday(events: dict[str, dict]) -> dict[str, dict]:
    """'AWAKENINGS WEEKENDER' op 20 en 21 februari uit dezelfde bron: één meerdaags feest."""
    out: dict[str, dict] = {}
    for k, e in sorted(events.items(), key=lambda kv: kv[1]["start"]):
        prev = next((p for p in out.values() if p.get("source") == e.get("source") and slug(p["name"]) == slug(e["name"])
                     and 0 < (dt.date.fromisoformat(e["start"]) - dt.date.fromisoformat(p.get("end") or p["start"])).days <= 1), None)
        if prev and e.get("source") != "handmatig":
            prev["end"] = e.get("end") or e["start"]
            prev["festival"] = True
            for f in DETAIL_FIELDS:
                prev.setdefault(f, e.get(f)) if e.get(f) else None
            continue
        out[k] = e
    return out


def clean_links(e: dict) -> dict:
    """Links naar andere agenda's nooit tonen: bewaar ze alleen intern in source_url."""
    for k in ("url", "tickets", "website"):
        if e.get(k) and AGG.search(e[k]):
            e.setdefault("source_url", e[k])
            e[k] = None
    return e


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", unicodedata.normalize("NFKD", s or "").lower())}


STOP = {"the", "and", "with", "presents", "pres", "festival", "edition", "editie", "live", "night", "nacht", "x", "feat", "all", "long",
        "day", "dag", "open", "close", "indoor", "outdoor", "club", "party", "afterparty", "more", "kingsday", "koningsdag", "kingsnight", "koningsnacht", "2026", "2027", "2028", "new", "years", "year", "nye", "eve"}


def same_party(a: dict, b: dict) -> bool:
    """Zelfde feest onder een andere naam (bijv. handmatig ingevoerd en uit de clubagenda)."""
    da, db = dt.date.fromisoformat(a["start"]), dt.date.fromisoformat(b["start"])
    wa, wb = _words(a["name"]) - STOP, _words(b["name"]) - STOP
    shared = wa & wb
    same_venue = slug(a.get("venue") or "") in (slug(b.get("venue") or ""), slug(b.get("source") or ""))
    if da == db and same_venue:
        return bool(shared) or not wa or not wb
    if da == db:
        return bool(shared) and len(shared) >= max(1, min(len(wa), len(wb)) // 2)
    ea = dt.date.fromisoformat(a.get("end") or a["start"])
    eb = dt.date.fromisoformat(b.get("end") or b["start"])
    inside = (da <= db <= ea and (ea - da).days <= 3) or (db <= da <= eb and (eb - db).days <= 3)
    if shared and inside and len(shared) / max(1, min(len(wa), len(wb))) >= 0.5:  # valt binnen een meerdaags festival
        return True
    near = abs((da - db).days) <= 1 and (a.get("festival") or b.get("festival") or a.get("end") or b.get("end"))
    return bool(near) and len(shared) / max(1, len(wa | wb)) >= 0.4


CONTENT_IMG = re.compile(r'<img\b[^>]*?\s(?:data-src|src)=["\']([^"\']+\.(?:jpe?g|png|webp)(?:\?[^"\']*)?)["\']', re.I)
NOT_FLYER = re.compile(r"logo|favicon|icon|avatar|placeholder|default|sprite|badge|payment|flag", re.I)


def image_candidates(page: str, page_url: str) -> list[str]:
    """Mogelijke flyers op een pagina: eerst og:image/twitter:image, dan grote afbeeldingen in de pagina."""
    out: list[str] = []
    for prop in ("og:image:secure_url", "og:image", "twitter:image"):
        v = _meta(page, prop)
        if v and not NOT_FLYER.search(v):
            u = urllib.parse.urljoin(page_url, html.unescape(v))
            if u.startswith("https://") and u not in out:
                out.append(u)
    low = page.lower()
    body = page[low.find("<body"):] if "<body" in low else page
    for m in CONTENT_IMG.finditer(body):
        u = urllib.parse.urljoin(page_url, html.unescape(m.group(1)))
        if not u.startswith("https://") or NOT_FLYER.search(u) or u in out:
            continue
        sz = re.search(r"-(\d{2,4})x(\d{2,4})\.", u)
        if sz and min(int(sz.group(1)), int(sz.group(2))) < 300:
            continue
        out.append(u)
        if len(out) >= 6:
            break
    return out


def og_image(page: str, page_url: str) -> str | None:
    c = image_candidates(page, page_url)
    return c[0] if c else None


def enrich_images(events: list[dict], log: list[str]) -> None:
    """Vul ontbrekende afbeeldingen met de og:image van de officiële feest- of ticketpagina."""
    cache = json.loads(IMAGES.read_text()) if IMAGES.exists() else {}
    retry = (dt.date.today() - dt.timedelta(days=14)).isoformat()
    fetched = found = 0
    for e in events:
        if e.get("image"):
            continue
        for page_url in [x for x in (e.get("url"), e.get("tickets"), e.get("website")) if x and not AGG.search(x)]:
            c = cache.get(page_url)
            if c and (c.get("image") or (c.get("checked", "") >= retry and c.get("v", 1) >= 2)):
                if c.get("image"):
                    e["image"] = c["image"]
                    break
                continue
            if fetched >= MAX_IMAGE_FETCHES or not allowed(page_url):
                continue
            fetched += 1
            try:
                img = og_image(fetch(page_url), page_url)
            except Exception:  # noqa: BLE001
                img = None
            cache[page_url] = {"image": img, "checked": dt.date.today().isoformat(), "v": 2}
            if img:
                e["image"] = img
                found += 1
                break
    IMAGES.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    log.append(f"- Afbeeldingen: {found} nieuw gevonden ({fetched} pagina's bekeken), "
               f"{sum(1 for e in events if e.get('image'))} van {len(events)} feesten hebben er een")


DETAILS = DATA / "details-cache.json"  # cache: officiële feest- of ticketpagina -> tijden, prijs, line-up
MAX_DETAIL_FETCHES = 120
# Openbare feest- en ticketpagina's (Weeztix, Eventix, Paylogic...) lezen we één keer per week, met respect voor robots.txt.
# Ticketmaster, Eventbrite en RA (arep.co) bewust niet: hun voorwaarden verbieden het uitlezen.
NO_READ = re.compile(r"eventbrite|ticketmaster|arep\.co|instagram\.com|facebook\.com", re.I)
_PRICE = re.compile(r"€\s?(\d{1,3}(?:[.,]\d{2})?)|(\d{1,3}[.,]\d{2})\s?(?:eur|euro)\b", re.I)
_TIMES = re.compile(r"(?<!\d)([01]?\d|2[0-3])[:.]([0-5]\d)\s*(?:-|–|tot|to|till|until)\s*([01]?\d|2[0-3])[:.]([0-5]\d)")


def details_from_page(page: str, page_url: str, e: dict) -> dict:
    """Tijden, prijs, line-up en omschrijving van een feest- of ticketpagina."""
    out: dict = {}
    evs = events_from_jsonld(page, page_url)
    ev = next((x for x in evs if x["start"] == e["start"]), evs[0] if len(evs) == 1 else None)
    if ev:
        for f in ("time_start", "time_end", "price", "lineup", "description", "image", "address"):
            if ev.get(f):
                out[f] = ev[f]
        if ev.get("sold_out"):
            out["sold_out"] = True
    text = visible_text(page)[:8000]
    if "time_start" not in out:
        m = _TIMES.search(text)
        if m:
            out["time_start"] = f"{int(m.group(1)):02d}:{m.group(2)}"
            out["time_end"] = f"{int(m.group(3)):02d}:{m.group(4)}"
    if "price" not in out:
        prices = []
        for m in _PRICE.finditer(text):
            try:
                v = float((m.group(1) or m.group(2)).replace(",", "."))
            except ValueError:
                continue
            if 5 <= v <= 400:
                prices.append(v)
        if prices:
            out["price"] = (f"€{min(prices):.2f}").replace(".", ",")
    if "description" not in out:
        d = _meta(page, "og:description") or _meta(page, "description")
        if d and len(d) > 40:
            out["description"] = d[:700]
    if "lineup" not in out:
        m = re.search(r"(?is)\b(?:line-?up|met|with)\s*[:\-–]\s*(.{10,400}?)(?:\n|tickets|€|$)", text)
        if m:
            names = [x.strip(" .") for x in re.split(r",|\s+&\s+|\s+b2b\s+|\s+x\s+|\|", m.group(1)) if 2 < len(x.strip()) < 40]
            if 2 <= len(names) <= 30:
                out["lineup"] = names
    return out


def enrich_details(events: list[dict], log: list[str]) -> None:
    """Zodra er een ticketlink is: line-up, prijs en tijden van de officiële feestpagina of het ticketplatform."""
    cache = json.loads(DETAILS.read_text()) if DETAILS.exists() else {}
    fresh = (dt.date.today() - dt.timedelta(days=7)).isoformat()
    fetched = filled = 0
    for e in events:
        if not e.get("tickets") and not e.get("url"):
            continue
        need = [f for f in ("time_start", "price", "lineup") if not e.get(f)]
        if not need:
            continue
        pages = [u for u in dict.fromkeys([e.get("url"), e.get("website"), e.get("tickets")])
                 if u and not AGG.search(u) and not NO_READ.search(u) and not _is_home(u)]
        for u in pages:
            c = cache.get(u)
            if not c or c.get("checked", "") < fresh:
                if fetched >= MAX_DETAIL_FETCHES or not allowed(u):
                    continue
                fetched += 1
                try:
                    c = {"d": details_from_page(fetch(u), u, e), "checked": dt.date.today().isoformat()}
                except Exception:  # noqa: BLE001
                    c = {"d": {}, "checked": dt.date.today().isoformat()}
                cache[u] = c
            got = False
            for f, v in (c.get("d") or {}).items():
                if v and not e.get(f):
                    e[f] = v
                    got = True
            filled += got
            if all(e.get(f) for f in need):
                break
    DETAILS.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    log.append(f"- Details van feest- en ticketpagina's: {filled} feesten aangevuld ({fetched} pagina's bekeken)")


def archive_past(today: str) -> None:
    """Bewaar feesten uit de vorige run die nu voorbij zijn, zodat hun pagina blijft bestaan."""
    if not OUT.exists():
        return
    arch = json.loads(ARCHIVE.read_text()) if ARCHIVE.exists() else {}
    keep = (dt.date.fromisoformat(today) - dt.timedelta(days=ARCHIVE_DAYS)).isoformat()
    for e in json.loads(OUT.read_text()).get("events", []):
        if (e.get("end") or e["start"]) < today and e.get("id"):
            arch[e["id"]] = {k: v for k, v in clean_links(dict(e)).items() if k not in ("last_seen", "genre_zeker")}
    arch = {k: v for k, v in arch.items() if (v.get("end") or v["start"]) >= keep}
    ARCHIVE.write_text(json.dumps(dict(sorted(arch.items())), ensure_ascii=False, indent=1) + "\n")


def main() -> int:
    today = dt.date.today().isoformat()
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    sources = [s for s in json.loads((DATA / "sources.json").read_text())["bronnen"] if s.get("actief", True)]
    overrides = json.loads((DATA / "overrides.json").read_text()) if (DATA / "overrides.json").exists() else {}
    log: list[str] = []

    merged: dict[str, dict] = {}

    # 1. Handmatige lijst: altijd mee, genre is zeker.
    for e in json.loads((DATA / "manual.json").read_text()):
        if (e.get("end") or e["start"]) >= today:
            merged[key_of(clean_links(e))] = {**e, "region": province(e["city"]), "genre_zeker": True, "last_seen": now}

    # 2. Vorige run: gescrapete feesten die nog in de toekomst liggen en recent gezien zijn.
    cutoff = (dt.date.today() - dt.timedelta(days=KEEP_DAYS)).isoformat()
    if OUT.exists():
        for e in json.loads(OUT.read_text()).get("events", []):
            if e.get("source") != "handmatig" and (e.get("end") or e["start"]) >= today and e.get("last_seen", "") >= cutoff:
                if not any(m.get("source") == "handmatig" and same_party(m, e) for m in merged.values()):
                    merged.setdefault(key_of(e), e)

    # 3. Nieuwe run.
    new = 0
    for src in sources:
        for raw in scrape_source(src, log):
            ev = finalize(clean_links(raw), src, today, now)
            if ev:
                k = key_of(ev)
                if k not in merged:  # zelfde feest onder een andere naam (handmatig ingevoerd)?
                    k = next((mk for mk, m in merged.items() if m.get("source") == "handmatig" and same_party(m, ev)), k)
                new += k not in merged
                if merged.get(k, {}).get("source") != "handmatig":
                    merged[k] = ev
                else:  # handmatig feest: alleen ontbrekende details aanvullen
                    for f in DETAIL_FIELDS:
                        if ev.get(f) and not merged[k].get(f):
                            merged[k][f] = ev[f]
    for raw in ticketmaster(log):
        if raw.get("start"):
            ev = finalize(raw, None, today, now)
            if ev:
                k = key_of(ev)
                new += k not in merged
                merged.setdefault(k, ev)

    merged = merge_multiday(merged)
    enrich_details(list(merged.values()), log)

    # 4. Correcties van de beheerder.
    for k, o in overrides.get("correcties", {}).items():
        if k in merged:
            merged[k].update(o)
            merged[k]["genre_zeker"] = True
    for k in overrides.get("verbergen", []):
        merged.pop(k, None)

    events = sorted((clean_links(e) for e in merged.values()), key=lambda e: (e["start"], e["name"].lower()))
    enrich_images(events, log)
    for e in events:
        e["id"] = key_of(e)
    archive_past(today)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"bijgewerkt": now, "events": events}, ensure_ascii=False, indent=1) + "\n")

    twijfel = [e for e in events if not e["genre_zeker"]]
    REPORT.write_text(
        f"# Laatste run: {now}\n\n{len(events)} feesten in totaal, {new} nieuw, {len(twijfel)} met onzeker genre.\n\n"
        "## Bronnen\n\n" + "\n".join(log) + "\n\n## Twijfelgevallen (genre onzeker)\n\n"
        "Klopt het genre niet? Zet het id in data/overrides.json onder 'correcties' of 'verbergen'.\n\n"
        + ("\n".join(f"- `{e['id']}` {e['name']} ({e['source']}): {', '.join(e['genres'])}" for e in twijfel) or "Geen.")
        + "\n"
    )
    print(REPORT.read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
