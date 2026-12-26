"""Tests für die Lernzeit (lernzeit.py)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import lernzeit  # noqa: E402
from zeit import BackendError  # noqa: E402


class LinkTest(unittest.TestCase):
    def test_youtube_links(self):
        for link in ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42", "youtu.be/dQw4w9WgXcQ",
                     "https://m.youtube.com/watch?v=dQw4w9WgXcQ", "https://youtube.com/shorts/dQw4w9WgXcQ",
                     "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"):
            self.assertEqual(lernzeit.video_id(link), "dQw4w9WgXcQ", link)

    def test_kein_youtube(self):
        self.assertIsNone(lernzeit.video_id("https://example.com/watch?v=dQw4w9WgXcQ"))
        self.assertIsNone(lernzeit.video_id("https://youtube.com/watch?v=kurz"))

    def test_webseiten(self):
        self.assertEqual(lernzeit.site("https://www.Code.org/learn/"), "code.org/learn")
        self.assertEqual(lernzeit.site("scratch.mit.edu"), "scratch.mit.edu")
        for bad in ("*", "kein link", "localhost", "javascript:alert(1)", "youtube.com"):
            with self.assertRaises(ValueError, msg=bad):
                lernzeit.site(bad)


class CheckTest(unittest.TestCase):
    def test_erlaubt(self):
        self.assertEqual(lernzeit.check_lernzeit_action({"aktion": "an"}), ("an", None))
        self.assertEqual(lernzeit.check_lernzeit_action({"aktion": "seite-hinzu", "eintrag": "code.org"}),
                         ("seite-hinzu", "code.org"))
        self.assertEqual(lernzeit.check_lernzeit_action({"aktion": "video-hinzu", "eintrag": "youtu.be/dQw4w9WgXcQ"}),
                         ("video-hinzu", {"id": "dQw4w9WgXcQ", "titel": "Lernvideo"}))

    def test_abgelehnt(self):
        for data in ({"aktion": "alles"}, {"aktion": "seite-hinzu"}, {"aktion": "video-hinzu", "eintrag": "code.org"},
                     {"aktion": "video-weg", "eintrag": "../x"}, {"aktion": "video-hinzu",
                                                                 "eintrag": "youtu.be/dQw4w9WgXcQ", "titel": 5}):
            with self.assertRaises(ValueError, msg=data):
                lernzeit.check_lernzeit_action(data)


class LernzeitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.policy = Path(self.tmp.name) / "richtlinie.json"
        self.learning = lernzeit.Lernzeit(self.tmp.name, self.policy)

    def tearDown(self):
        self.tmp.cleanup()

    def test_an_sperrt_alles_ausser_liste(self):
        self.learning.apply("seite-hinzu", "code.org")
        self.learning.apply("video-hinzu", {"id": "dQw4w9WgXcQ", "titel": "Teil 1"})
        self.learning.apply("an", None)
        policy = json.loads(self.policy.read_text())
        self.assertEqual(policy["URLBlocklist"], ["*"])
        self.assertEqual(policy["URLAllowlist"], ["code.org", "http://127.0.0.1:34011",
                                                  "youtube-nocookie.com/embed/dQw4w9WgXcQ"])

    def test_aus_ist_leer(self):
        self.learning.apply("an", None)
        self.learning.apply("aus", None)
        self.assertEqual(json.loads(self.policy.read_text()), {})

    def test_liste_bleibt_nach_neustart(self):
        self.learning.apply("seite-hinzu", "code.org")
        self.learning.apply("seite-hinzu", "code.org")  # doppelt zählt nicht
        again = lernzeit.Lernzeit(self.tmp.name, self.policy)
        self.assertEqual(again.status()["seiten"], ["code.org"])
        again.apply("seite-weg", "code.org")
        self.assertEqual(again.status()["seiten"], [])

    def test_richtlinie_nicht_beschreibbar(self):
        learning = lernzeit.Lernzeit(self.tmp.name, "/gibt/es/nicht/r.json")
        with self.assertRaises(BackendError):
            learning.apply("an", None)

    def test_hoechstens_50(self):
        for n in range(lernzeit.MAX_ENTRIES):
            self.learning.apply("seite-hinzu", f"seite{n}.de")
        with self.assertRaises(BackendError):
            self.learning.apply("seite-hinzu", "noch-eine.de")
