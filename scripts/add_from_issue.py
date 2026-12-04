#!/usr/bin/env python3
"""Zet een goedgekeurd 'Feest toevoegen'-formulier (GitHub issue) om naar data/manual.json.

Gebruik: python scripts/add_from_issue.py < issue_body.md
Geeft op stdout de naam van het toegevoegde feest, of stopt met een foutmelding.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

MANUAL = Path(__file__).resolve().parent.parent / "data" / "manual.json"
GENRES = {"house": "house", "hard house": "hardhouse", "trance": "trance", "techno": "techno"}
LABELS = {
    "Naam van het feest": "naam", "Datum": "datum", "Einddatum (alleen bij meerdaagse festivals)": "einddatum",
    "Tijd": "tijd", "Club of locatie": "locatie", "Adres": "adres", "Stad": "stad", "Genre": "genres",
    "Line-up": "lineup", "Timetable (optioneel)": "timetable", "Ticketlink": "tickets",
    "Website of eventpagina": "website", "Instagram": "instagram",
    "Link naar afbeelding (optioneel)": "afbeelding", "Prijs": "prijs", "Soort": "soort",
}


def parse(body: str) -> dict:
    fields, key = {}, None
    for line in body.splitlines():
        m = re.match(r"^###\s+(.*)$", line)
        if m:
            key = LABELS.get(m.group(1).strip())
            fields[key] = []
        elif key:
            fields[key].append(line)
    out = {}
    for k, lines in fields.items():
        v = "\n".join(lines).strip()
        out[k] = "" if v == "_No response_" else v
    return out


def url(v: str, insta: bool = False) -> str | None:
    v = v.strip()
    if not v:
        return None
    if insta and not re.match(r"^https?://", v) and "instagram.com" not in v:
        v = f"https://www.instagram.com/{v.lstrip('@').strip('/')}"
    elif not re.match(r"^https?://", v):
        v = "https://" + v.lstrip("@/")
    return v if re.match(r"^https://[^\s<>\"']+$", v) else None


def main() -> None:
    f = parse(sys.stdin.read())
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", f.get("datum", "")):
        sys.exit("Datum ontbreekt of heeft niet het formaat JJJJ-MM-DD")
    for req in ("naam", "locatie", "stad"):
        if not f.get(req):
            sys.exit(f"Veld ontbreekt: {req}")
    genres = [g for label, g in GENRES.items() if re.search(r"- \[[xX]\] " + label + r"\s*$", f.get("genres", ""), re.M | re.I)]
    if not genres:
        sys.exit("Geen genre aangevinkt")
    t = re.findall(r"\d{1,2}[:.]\d{2}", f.get("tijd", ""))
    tt = []
    for line in f.get("timetable", "").splitlines():
        m = re.match(r"^\s*(\d{1,2}[:.]\d{2}(?:\s*-\s*\d{1,2}[:.]\d{2})?)\s+(.+)$", line)
        if m:
            tt.append({"tijd": m.group(1).replace(".", ":"), "artiest": m.group(2).strip()})
    ev = {
        "start": f["datum"], "end": f.get("einddatum") or None, "name": f["naam"][:120],
        "venue": f["locatie"][:80], "city": f["stad"][:40], "genres": genres,
        "festival": bool(re.search(r"- \[[xX]\]", f.get("soort", ""))),
        "url": url(f.get("website", "")), "source": "handmatig",
        "time_start": t[0].replace(".", ":").zfill(5) if t else None,
        "time_end": t[1].replace(".", ":").zfill(5) if len(t) > 1 else None,
        "address": ", ".join(x for x in [f.get("adres", "").strip(), f["stad"].strip()] if x),
        "lineup": [a.strip() for a in f.get("lineup", "").splitlines() if a.strip()][:60],
        "timetable": tt, "tickets": url(f.get("tickets", "")), "website": url(f.get("website", "")),
        "instagram": url(f.get("instagram", ""), insta=True), "image": url(f.get("afbeelding", "")), "price": f.get("prijs") or None,
    }
    if ev["end"] and not re.match(r"^\d{4}-\d{2}-\d{2}$", ev["end"]):
        ev["end"] = None
    ev = {k: v for k, v in ev.items() if v not in (None, "", [])} | {"end": ev["end"], "festival": ev["festival"]}
    data = json.loads(MANUAL.read_text())
    if any(e["start"] == ev["start"] and e["name"].lower() == ev["name"].lower() for e in data):
        sys.exit("Dit feest staat er al in")
    data.append(ev)
    data.sort(key=lambda e: (e["start"], e["name"].lower()))
    MANUAL.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    print(ev["name"])


if __name__ == "__main__":
    main()
