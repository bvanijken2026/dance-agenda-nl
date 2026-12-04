import io
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import images  # noqa: E402


def png(w, h, kind="photo"):
    from PIL import Image, ImageDraw
    rnd = random.Random(w * 7 + h)
    if kind == "solid":      # logo: één kleur met een klein teken
        im = Image.new("RGB", (w, h), (0, 0, 0))
        ImageDraw.Draw(im).ellipse((w // 3, h // 3, w // 2, h // 2), fill=(255, 255, 255))
    else:                    # 'foto': veel kleur en detail
        im = Image.new("RGB", (w, h))
        d = ImageDraw.Draw(im)
        for _ in range(400):
            x, y = rnd.randrange(w), rnd.randrange(h)
            d.rectangle((x, y, x + rnd.randrange(10, 120), y + rnd.randrange(10, 120)),
                        fill=(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


class Images(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.old = images.IMG, images.MANIFEST, images.DATA, images.SOURCES
        images.IMG, images.MANIFEST, images.DATA = d / "img", d / "img" / "bronnen.json", d
        images.SOURCES = d / "sources.json"
        images.OLD_FILES.clear()
        images.SOURCES.write_text(json.dumps({"bronnen": [
            {"naam": "Lofi", "url": "https://lofi.amsterdam/", "soort": "club", "alias": ["Lofi Amsterdam"]},
            {"naam": "Luminosity", "url": "https://luminosity-events.nl/events/", "soort": "organisator",
             "image": "https://luminosity-events.nl/org.jpg"},
            {"naam": "Draaimolen", "url": "https://draaimolen.nu/", "soort": "festival"},
        ]}))
        (d / "afbeeldingen.json").write_text(json.dumps({
            "https://lofi.amsterdam/": {"images": ["https://lofi.amsterdam/Lofi-SEO.jpg"], "v": 3},
            "https://draaimolen.nu/": {"images": ["https://draaimolen.nu/sfeer.jpg"], "v": 3}}))

    def tearDown(self):
        images.IMG, images.MANIFEST, images.DATA, images.SOURCES = self.old
        self.tmp.cleanup()

    def test_volgorde(self):
        ev = [{"id": "a", "name": "A", "venue": "Lofi", "image": "https://x/flyer.jpg"},
              {"id": "b", "name": "B", "venue": "Lofi Amsterdam", "image": "https://x/narrow.jpg"},
              {"id": "c", "name": "Luminosity presents C", "venue": "Elders", "image": "https://x/logo.jpg"},
              {"id": "d", "name": "Draaimolen", "venue": "Elders", "festival": True},
              {"id": "e", "name": "Niks", "venue": "Onbekend"}] + \
             [{"id": f"l{i}", "name": "L", "venue": "Lofi", "source": "Lofi", "image": "https://lofi.amsterdam/Lofi-SEO.jpg"} for i in range(3)]
        calls = []

        def fetch(u):
            calls.append(u)
            if "narrow" in u:
                return png(500, 700)
            if "logo" in u:
                return png(900, 900, "solid")
            return png(1600, 1000)
        res = images.process(ev, fetch)
        t = {e["id"]: e["image_type"] for e in ev}
        self.assertEqual(t, {"a": "flyer", "b": "locatie", "c": "organisator", "d": "festival", "e": "gegenereerd",
                             "l0": "locatie", "l1": "locatie", "l2": "locatie"})
        a = ev[0]
        self.assertEqual(a["image"], "img/a.webp")
        self.assertEqual((a["image_w"], a["image_h"]), (800, 500))
        self.assertTrue(a["image_ok"])
        from PIL import Image
        self.assertEqual(Image.open(images.IMG / "a-card.webp").size, images.CARD)
        self.assertEqual(Image.open(images.IMG / "a-thumb.webp").size, (images.THUMB, images.THUMB))
        self.assertEqual(ev[1]["image"], "img/locatie-lofi.webp")
        self.assertEqual(ev[2]["image"], "img/org-luminosity.webp")
        self.assertEqual(ev[3]["image"], "img/festival-draaimolen.webp")
        self.assertNotIn("image", ev[4])
        reasons = " ".join(r for _, _, r in res["review"])
        self.assertIn("smaller dan 600px", reasons)
        self.assertIn("logo", reasons)
        # tweede keer: niets opnieuw downloaden, afgekeurde beelden niet opnieuw proberen
        calls.clear()
        images.process(ev, fetch)
        self.assertEqual(calls, [])
        self.assertEqual(ev[0]["image"], "img/a.webp")

    def test_beoordeling(self):
        self.assertIn("logo", images.assess(images.open_image(png(800, 800, "solid"))))
        self.assertIn("smal", images.assess(images.open_image(png(500, 700))))
        self.assertEqual(images.assess(images.open_image(png(1200, 800))), [])

    def test_locatiefoto(self):
        ent = {"keys": ["tivolivredenburg"], "site": "https://www.tivolivredenburg.nl/"}
        e = {"name": "Superstrings & Friends", "venue": "TivoliVredenburg"}
        self.assertTrue(images.venue_photo("https://www.tivolivredenburg.nl/wp-content/uploads/tivoli-vredenburg-by-x.jpg", e, ent))
        e2 = {"name": "Complex presents: Mall Grab", "venue": "Complex"}
        ent2 = {"keys": ["complex-maastricht", "complex"], "site": "https://complexmaastricht.nl/"}
        self.assertFalse(images.venue_photo("https://complexmaastricht.nl/storage/1/Complex_MallGrab_Web.jpg", e2, ent2))


if __name__ == "__main__":
    unittest.main()
