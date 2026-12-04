import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from genres import classify, province  # noqa: E402
from update import events_from_jsonld, finalize  # noqa: E402

PAGE = """<html><head>
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[
 {"@type":"MusicEvent","name":"Toffler presents: Trancemaster Krause","startDate":"2027-03-05T23:00:00+01:00",
  "location":{"@type":"Place","name":"Toffler","address":{"@type":"PostalAddress","addressLocality":"Rotterdam"}},
  "url":"/event/krause"},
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

    def test_finalize(self):
        src = {"naam": "Toffler", "dance_only": True, "genres": ["techno"]}
        raw = {"name": "Zaterdagnacht", "start": "2027-03-05", "end": None, "venue": "Toffler",
               "city": "Rotterdam", "url": "u", "text": "", "source": "Toffler"}
        ev = finalize(raw, src, "2026-12-01", "now")
        self.assertEqual(ev["genres"], ["techno"])
        self.assertFalse(ev["genre_zeker"])
        venue = {"naam": "Ahoy", "dance_only": False}
        self.assertIsNone(finalize({**raw, "name": "Kerstconcert"}, venue, "2026-12-01", "now"))
        self.assertIsNone(finalize(raw, src, "2027-04-01", "now"))  # voorbij


if __name__ == "__main__":
    unittest.main()
