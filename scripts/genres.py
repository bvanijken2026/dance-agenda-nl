"""Genre- en regiobepaling voor de dance-agenda.

classify() kijkt naar trefwoorden en bekende artiesten/concepten in de tekst van
een feest. Vul de lijsten gerust aan: dat is de makkelijkste manier om het
script slimmer te maken.
"""
from __future__ import annotations

import re
import unicodedata

GENRES = ("house", "hardhouse", "trance", "techno")

# Trefwoorden en namen per genre. Alles in kleine letters, zonder accenten.
WORDS: dict[str, list[str]] = {
    "hardhouse": [
        "hard house", "hardhouse", "hard groove", "hardgroove", "hard bounce",
        "vieze asbak", "obscuur", "japau", "sam hofman", "iosio", "kruelty",
    ],
    "trance": [
        "trance", "tranceheaven", "a state of trance", "asot", "luminosity", "dreamstate", "transmission",
        "armin van buuren", "ferry corsten", "aly & fila", "aly and fila", "john o'callaghan",
        "paul van dyk", "giuseppe ottaviani", "ilan bluestone", "vini vici", "gareth emery",
        "markus schulz", "andrew rayel", "cosmic gate", "tiesto classics", "supertrance", "trancemaster krause",
    ],
    "techno": [
        "techno", "awakenings", "verknipt", "dgtl", "dekmantel", "teletech", "free your mind",
        "tegendraads", "draaimolen", "charlotte de witte", "amelie lens", "reinier zonneveld",
        "adam beyer", "joris voorn", "bart skils", "kellar", "kyle starkey", "dax j",
        "i hate models", "nico moreno", "sara landry", "indira paganotto", "speedy j",
        "ben klock", "len faki", "octave one", "boiler room", "possession", "klubkrai",
    ],
    "house": [
        "house", "disco", "deep house", "tech house", "afro house", "melodic house",
        "housequake", "toy tonics", "mall grab", "fisher", "chris lake", "michael bibi",
        "solomun", "black coffee", "dixon", "keinemusik", "mochakk", "art of house",
        "lentekabinet", "mysteryland", "7th sunday", "het nest",
    ],
}

# Genres die we bewust niet tonen. Een feest met alleen deze woorden valt af.
EXCLUDE = ["hardstyle", "hardcore", "frenchcore", "uptempo", "raw classics", "qlimax",
           "defqon", "masters of hardcore", "thunderdome", "drum & bass", "drum and bass",
           "dnb", "hip hop", "hiphop", "r&b", "reggaeton", "latin", "foute party", "kerstconcert"]


def _norm(s: str) -> str:
    s = (s or "").replace("ø", "o").replace("Ø", "O")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s)


def _has(text: str, word: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", text) is not None


# Woorden die bij gemengde zalen (poppodia, cafés) wijzen op iets anders dan een dancefeest.
NOT_DANCE = ["jazz", "indie", "band", "live band", "bingo", "burlesque", "latin", "singer-songwriter", "tribute",
             "comedy", "cabaret", "theater", "theatre", "musical", "metal", "punk", "rock", "pop", "hip hop", "hiphop",
             "rap", "afrobeats", "amapiano", "reggae", "dancehall", "koor", "choir", "quiz", "brunch", "kinderen",
             "karaoke", "salsa", "kizomba", "bachata", "schlager", "carnaval", "student", "studenten", "erasmus",
             "top 2000", "80s", "90s", "00s", "fout", "apres ski", "nederlandstalig", "zanger", "zangeres", "album"]
# Losse woorden die alleen in de naam genoeg zeggen (in een omschrijving vaak toevallig: "house rules", "disco").
WEAK = {"house", "disco"}


def classify_strict(name: str, text: str) -> tuple[list[str] | None, bool]:
    """Voor gemengde zalen: genre moet in de naam staan, of als duidelijk trefwoord in de tekst,
    en de tekst mag niet op een ander soort avond wijzen."""
    n, t = _norm(name), _norm(text)
    # Een sterk genrewoord in de naam ("techno", "trance") is genoeg.
    if any(_has(n, w) for g in GENRES for w in WORDS[g] if w not in WEAK):
        return classify(name + " " + text)
    if any(_has(n + " " + t, w) for w in NOT_DANCE + EXCLUDE):
        return None, False
    # Een zwak woord ("house", "disco") telt alleen in de naam, en alleen als niets op iets anders wijst.
    if any(_has(n, w) for g in GENRES for w in WORDS[g]):
        return classify(name + " " + text)
    strong = [g for g in GENRES if any(_has(t, w) for w in WORDS[g] if w not in WEAK)]
    return (strong, False) if strong else (None, False)


def classify(text: str) -> tuple[list[str] | None, bool]:
    """Geeft (genres, zeker).

    genres is None als het feest duidelijk een ander genre is (bijv. hardstyle),
    een lege lijst als er niets herkend is.
    """
    t = _norm(text)
    found = [g for g in GENRES if any(_has(t, w) for w in WORDS[g])]
    # "hard house" bevat "house": dan niet ook nog als gewone house tellen.
    if "hardhouse" in found and "house" in found and not any(
        _has(t.replace("hard house", ""), w) for w in WORDS["house"]
    ):
        found.remove("house")
    if not found:
        return (None if any(_has(t, w) for w in EXCLUDE) else []), False
    return found, True


CITY_TO_PROVINCE = {
    "Noord-Holland": "amsterdam, haarlem, haarlemmermeer, hoofddorp, zaandam, oostzaan, velsen, velsen-zuid, alkmaar, hilversum, purmerend, hoorn, den helder, bloemendaal, spaarnwoude, amstelveen, bussum, zandvoort, bloemendaal aan zee, ijmuiden",
    "Zuid-Holland": "rotterdam, den haag, 's-gravenhage, the hague, scheveningen, kijkduin, ooltgensplaat, leiden, delft, dordrecht, zoetermeer, gouda, schiedam, vlaardingen",
    "Utrecht": "utrecht, amersfoort, nieuwegein, zeist, veenendaal, breukelen, rhenen, bunnik",
    "Noord-Brabant": "eindhoven, tilburg, breda, den bosch, 's-hertogenbosch, rosmalen, hilvarenbeek, best, helmond, oss, haaren, roosendaal, bergen op zoom, bladel",
    "Gelderland": "arnhem, nijmegen, apeldoorn, ede, doetinchem, harderwijk, culemborg",
    "Limburg": "maastricht, venlo, heerlen, roermond, sittard, weert, landgraaf",
    "Overijssel": "zwolle, enschede, deventer, hengelo, almelo, rijssen",
    "Groningen": "groningen",
    "Friesland": "leeuwarden, sneek, heerenveen, tirns",
    "Drenthe": "assen, emmen",
    "Flevoland": "almere, lelystad, biddinghuizen, dronten",
    "Zeeland": "middelburg, vlissingen",
}
_CITY = {_norm(c): prov for prov, cities in CITY_TO_PROVINCE.items() for c in cities.split(", ")}


def province(city: str | None) -> str:
    return _CITY.get(_norm(city or "").strip(), "Onbekend")


# ---------------------------------------------------------------- artiesten

def _load_artists() -> dict[str, list[str]]:
    import json
    from pathlib import Path
    p = Path(__file__).resolve().parent.parent / "data" / "artiesten.json"
    try:
        d = json.loads(p.read_text())
    except (OSError, ValueError):
        return {}
    return {g: [_norm(a) for a in d.get(g, [])] for g in GENRES}


ARTISTS = _load_artists()


def artist_genres(lineup: list[str], name: str = "", text: str = "") -> list[str]:
    """Genres van bekende artiesten, meest genoemde eerst. Korte namen ('Lucy', 'Function') tellen
    alleen als losse line-upregel of in de feestnaam, niet in lopende tekst."""
    items = [_norm(x).strip() for x in lineup or [] if x]
    n, t = _norm(name), _norm(text)
    count: dict[str, int] = {}
    for g, names in ARTISTS.items():
        for a in names:
            hit = any(a == it or _has(it, a) for it in items) or _has(n, a) or (" " in a and len(a) > 8 and _has(t, a))
            if hit:
                count[g] = count.get(g, 0) + 1
    return sorted(count, key=lambda g: -count[g])
