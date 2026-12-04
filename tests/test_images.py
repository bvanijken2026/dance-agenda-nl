import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import images  # noqa: E402


def png(w, h):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (w, h), (200, 50, 50)).save(b, "PNG")
    return b.getvalue()


class Images(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        images.IMG, images.MANIFEST, images.CLUBS = d, d / "bronnen.json", d / "clubs.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_process(self):
        ev = [{"id": "a", "name": "A", "image": "https://x/flyer.jpg"},
              {"id": "b", "name": "B", "image": "https://x/tiny.jpg"},
              {"id": "c", "name": "C", "image": "https://x/404.jpg"}] + \
             [{"id": f"l{i}", "name": "L", "venue": "Lofi", "image": "https://x/Lofi-SEO.jpg"} for i in range(3)]
        calls = []

        def fetch(u):
            calls.append(u)
            if "404" in u:
                raise ValueError("HTTP 404")
            return png(100, 100) if "tiny" in u else png(1600, 1000)
        res = images.process(ev, fetch)
        a = ev[0]
        self.assertEqual(a["image"], "img/a.webp")
        self.assertEqual((a["image_w"], a["image_h"]), (800, 500))
        self.assertTrue((images.IMG / "a-thumb.webp").exists())
        self.assertNotIn("image", ev[1])          # te klein
        self.assertNotIn("image", ev[2])          # 404
        self.assertNotIn("image", ev[3])          # algemene clubafbeelding
        self.assertEqual(res["stats"]["mislukt"], 2)
        self.assertIn("lofi", __import__("json").loads(images.CLUBS.read_text()))
        # tweede keer: niets opnieuw downloaden
        calls.clear()
        images.process(ev, fetch)
        self.assertNotIn("https://x/flyer.jpg", calls)
        self.assertEqual(ev[0]["image"], "img/a.webp")


if __name__ == "__main__":
    unittest.main()
