import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class T(unittest.TestCase):
    def test_build(self):
        with tempfile.TemporaryDirectory() as d:
            env = {**os.environ, "OUT_DIR": d}
            r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_site.py")], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            out = Path(d)
            self.assertTrue((out / "index.html").exists())
            self.assertTrue((out / "sitemap.xml").exists())
            ev = [e for e in json.loads((ROOT / "site" / "events.json").read_text())["events"]]
            if ev:
                page = list((out / "feest").glob("*/index.html"))
                self.assertTrue(page)
                html = page[0].read_text()
                self.assertTrue('"@type": "MusicEvent"' in html or '"@type": "Festival"' in html)
                self.assertTrue(list((out / "feest").glob("*/event.ics")))
                self.assertTrue(list((out / "en" / "event").glob("*/index.html")))
            # Engelse versie, taalwissel en sitemap met beide talen
            self.assertTrue((out / "en" / "index.html").exists())
            home = (out / "index.html").read_text()
            self.assertIn('hreflang="en"', home)
            self.assertIn('hreflang="x-default"', home)
            sm = (out / "sitemap.xml").read_text()
            self.assertIn("/en/", sm)
            self.assertIn("<lastmod>", sm)
            self.assertTrue((out / "robots.txt").exists())
            # Geen hotlinks: alle afbeeldingen zijn zelf gehost
            import re as _re
            for f in out.rglob("*.html"):
                txt = f.read_text()
                self.assertIsNone(_re.search(r'<img[^>]+src="https?://', txt), f"externe afbeelding in {f}")
                self.assertNotIn("onerror=", txt)
                self.assertNotIn('class="gdot"', txt)
            # Nooit links naar andere agenda's
            bad = ("djguide.nl", "technoairlines", "podiuminfo", "festivalinfo", "partyflock", "rts.fm", "trance-family")
            for f in out.rglob("*.html"):
                txt = f.read_text()
                for b in bad:
                    self.assertNotIn(b, txt, f"{b} in {f}")


if __name__ == "__main__":
    unittest.main()
