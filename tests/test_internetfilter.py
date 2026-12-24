"""Tests für den Internetfilter (internetfilter.py)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import internetfilter  # noqa: E402
from zeit import BackendError  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


class FakeAdGuard:
    """Antwortet wie AdGuard Home und merkt sich jede Anfrage."""

    def __init__(self):
        self.calls = []
        self.answers = {
            "/control/status": json.loads((FIXTURES / "adguard-status.json").read_text()),
            "/control/blocked_services/get": json.loads((FIXTURES / "adguard-blocked-services.json").read_text()),
        }

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        return self.answers.get(path, {}) if method == "GET" else {}


class CheckTest(unittest.TestCase):
    def test_erlaubt(self):
        check = internetfilter.check_filter_action
        self.assertEqual(check({"aktion": "an"}), ("an",))
        self.assertEqual(check({"aktion": "pause", "minuten": 30}), ("pause", 30))
        self.assertEqual(check({"aktion": "dienst", "id": "youtube", "gesperrt": False}), ("dienst", "youtube", False))

    def test_verboten(self):
        bad = [{"aktion": "aus"}, {"aktion": "pause", "minuten": 20}, {"aktion": "pause", "minuten": True},
               {"aktion": "pause"}, {"aktion": "dienst", "id": "google", "gesperrt": True},
               {"aktion": "dienst", "id": "youtube", "gesperrt": "ja"}, {}, []]
        for data in bad:
            with self.assertRaises(ValueError, msg=data):
                internetfilter.check_filter_action(data)


class AdGuardTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeAdGuard()
        self.adguard = internetfilter.AdGuardBackend(fetch=self.fake)

    def test_status(self):
        state = self.adguard.status()
        self.assertTrue(state["schutz"])
        self.assertEqual(state["pause_sekunden"], 0)
        blocked = [d["id"] for d in state["dienste"] if d["gesperrt"]]
        self.assertEqual(blocked, ["tiktok"])

    def test_pause_mit_dauer(self):
        internetfilter.apply(self.adguard, ("pause", 15))
        self.assertEqual(self.fake.calls[-1], ("POST", "/control/protection", {"enabled": False, "duration": 900000}))

    def test_wieder_an(self):
        internetfilter.apply(self.adguard, ("an",))
        self.assertEqual(self.fake.calls[-1], ("POST", "/control/protection", {"enabled": True}))

    def test_dienst_sperren_behaelt_zeitplan(self):
        internetfilter.apply(self.adguard, ("dienst", "youtube", True))
        method, path, body = self.fake.calls[-1]
        self.assertEqual((method, path), ("PUT", "/control/blocked_services/update"))
        self.assertEqual(body, {"ids": ["tiktok", "youtube"], "schedule": {"time_zone": "Local"}})

    def test_dienst_freigeben(self):
        internetfilter.apply(self.adguard, ("dienst", "tiktok", False))
        self.assertEqual(self.fake.calls[-1][2]["ids"], [])

    def test_zugangsdatei_fehlt(self):
        adguard = internetfilter.AdGuardBackend(access_file="/gibt/es/nicht")
        with self.assertRaises(BackendError):
            adguard.status()

    def test_adguard_nicht_erreichbar(self):
        with tempfile.TemporaryDirectory() as tmp:
            access = Path(tmp) / "adguard"
            access.write_text("admin:test")
            adguard = internetfilter.AdGuardBackend(base="http://127.0.0.1:9", access_file=access)
            with self.assertRaises(BackendError):
                adguard.status()


class DemoFilterTest(unittest.TestCase):
    def test_pause_laeuft_ab(self):
        now = [100.0]
        demo = internetfilter.DemoFilter(clock=lambda: now[0])
        demo.protection(False, 15)
        self.assertFalse(demo.status()["schutz"])
        now[0] += 15 * 60
        self.assertTrue(demo.status()["schutz"])


if __name__ == "__main__":
    unittest.main()
