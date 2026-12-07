import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from genres import classify, province  # noqa: E402
from update import details_from_page, events_from_jsonld, finalize, merge_multiday, same_party  # noqa: E402

PAGE = """<html><head>
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[
 {"@type":"MusicEvent","name":"Toffler presents: Trancemaster Krause","startDate":"2027-03-05T23:00:00+01:00",
  "location":{"@type":"Place","name":"Toffler","address":{"@type":"PostalAddress","addressLocality":"Rotterdam"}},
  "url":"/event/krause", "endDate":"2027-03-06T05:00:00+01:00", "image":"/img/k.jpg",
  "performer":[{"@type":"Person","name":"Trancemaster Krause"},{"@type":"Person","name":"Lizzy"}],
  "offers":{"@type":"Offer","url":"https://tickets.example/k","price":"17.5"},
  "organizer":{"name":"Toffler","sameAs":["https://www.instagram.com/toffler"]}},
 {"@type":"Event","name":"Defqon.1 Weekend","startDate":"2027-06-25","endDate":"2027-06-27",
  "location":{"name":"Biddinghuizen"}, "description":"hardstyle"},
 {"@type":"WebPage","name":"Niet een event"}
]}</script></head><body></body></html>"""


class T(unittest.TestCase):
    def test_jsonld(self):
        evs = events_from_jsonld(PAGE, "https://toffler.nl/agenda")
        self.assertEqual(len(evs), 2)
        self.assertEqual(evs[0]["start"], "2027-03-05")
        self.assertEqual(evs[0]["city"], "Rotterdam")
        self.assertEqual(evs[0]["url"], "https://toffler.nl/event/krause")
        e = evs[0]
        self.assertEqual((e["time_start"], e["time_end"]), ("23:00", "05:00"))
        self.assertEqual(e["lineup"], ["Trancemaster Krause", "Lizzy"])
        self.assertEqual(e["tickets"], "https://tickets.example/k")
        self.assertEqual(e["price"], "€17,50")
        self.assertEqual(e["image"], "https://toffler.nl/img/k.jpg")
        self.assertEqual(e["instagram"], "https://www.instagram.com/toffler")

    def test_classify(self):
        self.assertEqual(classify("Zaterdagnacht met vrienden"), ([], False))
        self.assertEqual(classify("A State of Trance 2027")[0], ["trance"])
        self.assertEqual(classify("Hard house all night")[0], ["hardhouse"])
        self.assertIsNone(classify("Defqon hardstyle weekend")[0])
        self.assertEqual(classify("Awakenings x Teletech techno")[0], ["techno"])

    def test_province(self):
        self.assertEqual(province("Den Haag"), "Zuid-Holland")
        self.assertEqual(province("'s-Hertogenbosch"), "Noord-Brabant")
        self.assertEqual(province("Antwerpen"), "Onbekend")

    def test_details_and_merge(self):
        page = "<html><head><meta property='og:description' content='Een lange nacht techno in de oude fabriek met vrienden.'></head>" \
               "<body><p>Zaterdag 23:00 - 06:00</p><p>Tickets vanaf € 24,50</p><p>Line-up: DVS1, Anfisa Letyago, Polar</p></body></html>"
        d = details_from_page(page, "https://weeztix.shop/x", {"start": "2027-02-06"})
        self.assertEqual((d["time_start"], d["time_end"], d["price"]), ("23:00", "06:00", "€24,50"))
        self.assertEqual(d["lineup"], ["DVS1", "Anfisa Letyago", "Polar"])
        evs = {"a": {"start": "2027-02-20", "name": "AWAKENINGS WEEKENDER", "source": "Awakenings"},
               "b": {"start": "2027-02-21", "name": "AWAKENINGS WEEKENDER", "source": "Awakenings"}}
        m = merge_multiday(evs)
        self.assertEqual(len(m), 1)
        self.assertEqual(m["a"]["end"], "2027-02-21")
        a = {"start": "2027-06-24", "end": "2027-06-27", "name": "Luminosity Beach Festival: 20 Years", "venue": "Bernie's"}
        self.assertTrue(same_party(a, {"start": "2027-06-27", "name": "Beach Festival", "source": "Luminosity"}))
        ade = {"start": "2027-10-20", "end": "2027-10-24", "name": "Amsterdam Dance Event (ADE)", "venue": None}
        self.assertFalse(same_party(ade, {"start": "2027-10-22", "name": "This Is Trance ADE Day", "source": "Luminosity"}))

    def test_finalize(self):
        src = {"naam": "Toffler", "dance_only": True, "genres": ["techno"]}
        raw = {"name": "Zaterdagnacht", "start": "2027-03-05", "end": None, "venue": "Toffler",
               "city": "Rotterdam", "url": "u", "text": "", "source": "Toffler"}
        ev = finalize(raw, src, "2026-12-01", "now")
        self.assertEqual(ev["genres"], ["techno"])
        self.assertTrue(ev["genre_zeker"])  # club met één genre bepaalt het genre
        lofi = {"naam": "Lofi", "dance_only": True, "genres": ["techno", "house"], "soort": "club"}
        ev = finalize({**raw, "name": "Kerri Chandler [extended set]", "lineup": []}, lofi, "2026-12-01", "now")
        self.assertEqual((ev["genres"], ev["genre_zeker"]), (["house"], True))  # daarna de artiesten
        ev = finalize({**raw, "name": "Winterbloesem"}, lofi, "2026-12-01", "now")
        self.assertFalse(ev["genre_zeker"])  # twee mogelijke genres, geen bekende artiest: nakijken
        org = {"naam": "Luminosity", "dance_only": True, "genres": ["trance"], "soort": "organisator"}
        ev = finalize({**raw, "name": "Beach Festival", "venue": "Luminosity", "url": "https://luminosity-events.nl/"}, org, "2026-12-01", "now")
        self.assertIsNone(ev["venue"])  # organisator is geen locatie
        ev = finalize({**raw, "url": "https://lofi.amsterdam/", "website": "https://lofi.amsterdam/", "tickets": "https://weeztix.shop/x"},
                      lofi, "2026-12-01", "now")
        self.assertEqual((ev["url"], ev.get("website")), ("https://weeztix.shop/x", None))  # eigen pagina, geen homepage
        venue = {"naam": "Ahoy", "dance_only": False}
        self.assertIsNone(finalize({**raw, "name": "Kerstconcert"}, venue, "2026-12-01", "now"))
        self.assertIsNone(finalize(raw, src, "2027-04-01", "now"))  # voorbij


if __name__ == "__main__":
    unittest.main()
