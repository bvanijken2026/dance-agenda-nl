import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import add_from_issue  # noqa: E402

BODY = """### Naam van het feest

Motion

### Datum

2027-01-23

### Einddatum (alleen bij meerdaagse festivals)

_No response_

### Tijd

23:00 - 05:00

### Club of locatie

Het Sieraad

### Adres

Postjesweg 1

### Stad

Amsterdam

### Genre

- [ ] House
- [x] Hard house
- [x] Trance
- [ ] Techno

### Line-up

Olivia Lensen
Lumine

### Timetable (optioneel)

23:00 Lumine
01:00 Olivia Lensen

### Ticketlink

https://tickets.example/motion

### Website of eventpagina

hetsieraad.nl/motion

### Instagram

@motion.amsterdam

### Link naar afbeelding (optioneel)

_No response_

### Prijs

€22,50

### Soort

- [ ] Dit is een festival
"""


class T(unittest.TestCase):
    def test_parse_and_add(self):
        with tempfile.TemporaryDirectory() as d:
            m = Path(d) / "manual.json"
            m.write_text("[]")
            add_from_issue.MANUAL = m
            sys.stdin = __import__("io").StringIO(BODY)
            add_from_issue.main()
            ev = json.loads(m.read_text())[0]
        self.assertEqual(ev["genres"], ["hardhouse", "trance"])
        self.assertEqual((ev["time_start"], ev["time_end"]), ("23:00", "05:00"))
        self.assertEqual(ev["lineup"], ["Olivia Lensen", "Lumine"])
        self.assertEqual(ev["timetable"][1], {"tijd": "01:00", "artiest": "Olivia Lensen"})
        self.assertEqual(ev["website"], "https://hetsieraad.nl/motion")
        self.assertEqual(ev["instagram"], "https://www.instagram.com/motion.amsterdam")
        self.assertFalse(ev["festival"])
        self.assertNotIn("image", ev)


if __name__ == "__main__":
    unittest.main()
