import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import update as u  # noqa: E402

TODAY = dt.date(2026, 12, 4)


class Fallback(unittest.TestCase):
    def test_url_dates(self):
        self.assertEqual(u.date_from_url("https://x.nl/events/tranceheaven-2027-03-20"), "2027-03-20")
        self.assertEqual(u.date_from_url("https://x.nl/event/biota-05-12-2026/"), "2026-12-05")
        self.assertEqual(u.date_from_url("https://x.nl/agenda/pina-12-12-26"), "2026-12-12")
        self.assertEqual(u.date_from_url("https://x.nl/agenda/klup-04-dec-2026"), "2026-12-04")
        self.assertIsNone(u.date_from_url("https://x.nl/agenda/sons"))

    def test_text_dates(self):
        self.assertEqual(u.date_from_text("Zaterdag 13 december 2026 · 23:00", TODAY), "2026-12-13")
        self.assertEqual(u.date_from_text("Fri 9 Jan", TODAY), "2027-01-09")
        self.assertEqual(u.date_from_text("January 30, 2027", TODAY), "2027-01-30")
        self.assertEqual(u.date_from_text("datum 20.02.2027", TODAY), "2027-02-20")

    def test_page(self):
        page = """<html><head><meta property="og:title" content="Paradigm NYE | Paradigm">
        <meta property="og:description" content="Techno all night"></head>
        <body><nav>14 november 2026</nav><main><h1>Paradigm NYE</h1><p>Do 31 dec 2026, 23:00 - 08:00</p></main></body></html>"""
        e = u.event_from_html(page, "https://paradigm050.com/events/paradigm-nye-5/", TODAY)
        self.assertEqual((e["name"], e["start"], e["time_start"], e["time_end"]), ("Paradigm NYE", "2026-12-31", "23:00", "08:00"))

    def test_no_date(self):
        self.assertIsNone(u.event_from_html("<title>Over ons</title><p>Welkom</p>", "https://x.nl/club/over", TODAY))

    def test_lenient_jsonld_date(self):
        self.assertEqual(u._date("05-12-2026"), "2026-12-05")
        self.assertEqual(u._time("2026-12-05 22:00:00"), "22:00")


if __name__ == "__main__":
    unittest.main()


class Links(unittest.TestCase):
    def test_clean(self):
        e = u.clean_links({"url": "https://www.djguide.nl/event.p?x=1", "tickets": "https://shop.weeztix.com/x"})
        self.assertIsNone(e["url"])
        self.assertEqual(e["source_url"], "https://www.djguide.nl/event.p?x=1")
        self.assertEqual(e["tickets"], "https://shop.weeztix.com/x")

    def test_same_party(self):
        a = {"start": "2026-12-12", "name": "Herrensauna", "venue": "Lofi"}
        self.assertTrue(u.same_party(a, {"start": "2026-12-12", "name": "Herrensauna w/ CEM", "venue": "Lofi Amsterdam", "source": "Lofi"}))
        self.assertFalse(u.same_party(a, {"start": "2026-12-12", "name": "Sven Väth", "venue": "Lofi", "source": "Lofi"}))

    def test_og_image(self):
        page = '<meta property="og:image" content="/img/flyer.jpg">'
        self.assertEqual(u.og_image(page, "https://club.nl/event/x"), "https://club.nl/img/flyer.jpg")
        self.assertIsNone(u.og_image('<meta property="og:image" content="https://club.nl/logo.png">', "https://club.nl/"))


class Filters(unittest.TestCase):
    def test_abroad(self):
        self.assertTrue(u.abroad({"venue": "The Garden, Tisno, Croatia"}))
        self.assertFalse(u.abroad({"venue": "Lofi Amsterdam", "address": "Basisweg 63, Amsterdam"}))

    def test_indie_disco_is_not_dance(self):
        from genres import classify_strict
        self.assertIsNone(classify_strict("Perfect Indie Disco XL", "")[0])
        self.assertEqual(classify_strict("Techno Tuesday", "")[0], ["techno"])
