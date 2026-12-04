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
MAX_DETAIL_PAGES = 30  # per bron, als de agenda zelf geen eventdata bevat
KEEP_DAYS = 28  # gescrapete feesten die niet meer gezien zijn, zo lang bewaren

sys.path.insert(0, str(Path(__file__).resolve().parent))
from genres import classify, province  # noqa: E402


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
    m = re.match(r"(\d{4}-\d{2}-\d{2})", str(v or ""))
    return m.group(1) if m else None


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
            found.append({
                "name": _text(node.get("name")),
                "start": _date(node.get("startDate")),
                "end": _date(node.get("endDate")),
                "venue": _text(loc.get("name")) if isinstance(loc, dict) else _text(loc),
                "city": city or None,
                "url": urllib.parse.urljoin(page_url, str(node.get("url") or page_url)),
                "text": " ".join([_text(node.get("description"))[:600], _text(performers), _text(node.get("keywords"))]),
            })
    return [e for e in found if e["name"] and e["start"]]


def detail_links(page: str, page_url: str) -> list[str]:
    p = _PageParser()
    p.feed(page)
    host = urllib.parse.urlsplit(page_url).netloc
    out, seen = [], set()
    for href in p.links:
        u = urllib.parse.urljoin(page_url, href).split("#")[0]
        s = urllib.parse.urlsplit(u)
        if s.netloc != host or u in seen or u.rstrip("/") == page_url.rstrip("/"):
            continue
        if re.search(r"/(event|events|agenda|programma|program|tickets?|concert|party|evenement)/[^/?]+", s.path, re.I):
            seen.add(u)
            out.append(u)
    return out[:MAX_DETAIL_PAGES]


def scrape_source(src: dict, log: list[str]) -> list[dict]:
    url = src["url"]
    if not allowed(url):
        log.append(f"- {src['naam']}: overgeslagen, robots.txt staat het niet toe")
        return []
    try:
        page = fetch(url)
    except Exception as e:  # noqa: BLE001
        log.append(f"- {src['naam']}: niet bereikbaar ({e})")
        return []
    events = events_from_jsonld(page, url)
    via = "agenda"
    if not events:
        via = "detailpagina's"
        for link in detail_links(page, url):
            if not allowed(link):
                continue
            try:
                events += events_from_jsonld(fetch(link), link)
            except Exception:  # noqa: BLE001
                continue
    log.append(f"- {src['naam']}: {len(events)} feesten gevonden (via {via})")
    for e in events:
        e["source"] = src["naam"]
        e["city"] = e.get("city") or src.get("stad")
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
    return f"{e['start']}|{slug(e['name'])[:24]}"


def finalize(raw: dict, src: dict | None, today: str, now: str) -> dict | None:
    """Bepaal genre en regio. Geeft None als het geen house/hard house/trance/techno is."""
    genres, sure = classify(f"{raw['name']} {raw.get('venue') or ''} {raw.get('text') or ''}")
    if not genres:
        if src and src.get("dance_only") and genres is not None:
            genres, sure = list(src.get("genres") or []), False
        else:
            return None
    end = raw.get("end") if raw.get("end") and raw.get("end") > raw["start"] else None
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
    }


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
            merged[key_of(e)] = {**e, "region": province(e["city"]), "genre_zeker": True, "last_seen": now}

    # 2. Vorige run: gescrapete feesten die nog in de toekomst liggen en recent gezien zijn.
    cutoff = (dt.date.today() - dt.timedelta(days=KEEP_DAYS)).isoformat()
    if OUT.exists():
        for e in json.loads(OUT.read_text()).get("events", []):
            if e.get("source") != "handmatig" and (e.get("end") or e["start"]) >= today and e.get("last_seen", "") >= cutoff:
                merged.setdefault(key_of(e), e)

    # 3. Nieuwe run.
    new = 0
    for src in sources:
        for raw in scrape_source(src, log):
            ev = finalize(raw, src, today, now)
            if ev:
                k = key_of(ev)
                new += k not in merged
                if merged.get(k, {}).get("source") != "handmatig":
                    merged[k] = ev
    for raw in ticketmaster(log):
        if raw.get("start"):
            ev = finalize(raw, None, today, now)
            if ev:
                k = key_of(ev)
                new += k not in merged
                merged.setdefault(k, ev)

    # 4. Correcties van de beheerder.
    for k, o in overrides.get("correcties", {}).items():
        if k in merged:
            merged[k].update(o)
            merged[k]["genre_zeker"] = True
    for k in overrides.get("verbergen", []):
        merged.pop(k, None)

    events = sorted(merged.values(), key=lambda e: (e["start"], e["name"].lower()))
    for e in events:
        e["id"] = key_of(e)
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
