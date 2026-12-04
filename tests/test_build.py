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
                self.assertIn('"@type": "MusicEvent"', page[0].read_text())
                self.assertTrue(list((out / "feest").glob("*/event.ics")))


if __name__ == "__main__":
    unittest.main()
