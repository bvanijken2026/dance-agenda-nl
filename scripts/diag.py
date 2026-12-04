"""Diagnose per bron: waarom levert een agenda geen feesten op? Schrijft een korte samenvatting naar stdout."""
import json
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import update as u  # noqa: E402


def types_in(page: str) -> list[str]:
    p = u._PageParser()
    p.feed(page)
    out = []
    for block in p.jsonld:
        try:
            data = json.loads(block)
        except Exception:  # noqa: BLE001
            out.append("ONGELDIG")
            continue
        for n in u._walk(data):
            t = n.get("@type")
            if t:
                out.append(str(t))
    return out


def main() -> None:
    only = set(sys.argv[1:])
    srcs = json.loads((u.ROOT / "data" / "sources.json").read_text())["bronnen"]
    for s in srcs:
        if not s.get("actief", True) or (only and s["naam"] not in only):
            continue
        url = s["url"]
        print(f"\n=== {s['naam']} {url}")
        try:
            if not u.allowed(url):
                print("robots: nee")
                continue
            page = u.fetch(url)
        except Exception as e:  # noqa: BLE001
            print("fout:", e)
            continue
        p = u._PageParser()
        p.feed(page)
        host = urllib.parse.urlsplit(url).netloc
        paths = []
        for h in p.links:
            x = urllib.parse.urlsplit(urllib.parse.urljoin(url, h))
            if x.netloc == host and x.path not in paths and len(x.path) > 1:
                paths.append(x.path)
        print("lengte", len(page), "| jsonld", types_in(page)[:12], "| links", len(paths))
        flags = [k for k, pat in {
            "ical": r"\.ics\b|webcal:", "rss": r"application/rss\+xml|/feed/?\"", "next": r"__NEXT_DATA__",
            "nuxt": r"__NUXT__", "wp": r"wp-json|wp-content", "microdata": r"schema\.org/(Music)?Event",
            "tribe": r"tribe-events", "eventbrite": r"eventbrite", "ticketmaster/ext": r"ticketmaster|eventix|paylogic|shop\.weeztix|ra\.co/events",
        }.items() if re.search(pat, page, re.I)]
        print("kenmerken", flags)
        print("paden", paths[:40])
        det = u.detail_links(page, url)
        print("detaillinks", len(det), det[:3])
        if det:
            try:
                print("eerste detail jsonld", types_in(u.fetch(det[0]))[:10])
            except Exception as e:  # noqa: BLE001
                print("detail fout", e)


if __name__ == "__main__":
    main()
