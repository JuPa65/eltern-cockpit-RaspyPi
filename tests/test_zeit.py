"""Tests für die Zeitsteuerung (zeit.py)."""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import zeit  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
USERINFO = (FIXTURES / "timekpra-userinfo-dean.txt").read_text()


class FakeTimekpr:
    """Merkt sich jeden Aufruf und antwortet wie timekpra."""

    def __init__(self, answer=USERINFO, fail=False):
        self.calls = []
        self.answer = answer
        self.fail = fail

    def __call__(self, args):
        self.calls.append(args[1:])  # Programmpfad weglassen
        if self.fail:
            raise zeit.BackendError("Timekpr hat abgelehnt: kaputt")
        return self.answer if args[1] == "--userinfo" else ""


def monday():
    return time.struct_time((2026, 12, 28, 10, 0, 0, 0, 362, 0))


def saturday():
    return time.struct_time((2027, 1, 2, 10, 0, 0, 5, 2, 0))


class ParseTest(unittest.TestCase):
    def test_userinfo_lesen(self):
        info = zeit.parse_userinfo(USERINFO)
        self.assertEqual(info["LOCKOUT_TYPE"], "terminate")
        self.assertNotIn("# timekpr-next 0.5.4", info)

    def test_zahlen_mit_minuten_in_klammern(self):
        self.assertEqual(zeit.numbers("19;20[0-30];x"), [19, 20])
        self.assertEqual(zeit.numbers("7;!14;!15;20[00-45]"), [7, 14, 15, 20])

    def test_wochenlimits(self):
        week = zeit.week_limits(zeit.parse_userinfo(USERINFO))
        self.assertEqual(week, {"Mo": 120, "Di": 120, "Mi": 120, "Do": 120, "Fr": 120, "Sa": 180, "So": 180})

    def test_wochenlimits_nur_erlaubte_tage(self):
        info = {"ALLOWED_WEEKDAYS": "6;7", "LIMITS_PER_WEEKDAYS": "3600;5400"}
        week = zeit.week_limits(info)
        self.assertEqual((week["Mo"], week["Sa"], week["So"]), (0, 60, 90))

    def test_status_montag(self):
        status = zeit.to_status(zeit.parse_userinfo(USERINFO), "dean", 0)
        self.assertEqual(status["rest_minuten"], 75)  # 120 − 45 verbraucht
        self.assertEqual((status["erlaubt_von"], status["erlaubt_bis"]), ("08:00", "20:00"))

    def test_status_samstag_mit_halber_stunde(self):
        status = zeit.to_status(zeit.parse_userinfo(USERINFO), "dean", 5)
        self.assertEqual(status["limit_heute_minuten"], 180)
        self.assertEqual(status["erlaubt_bis"], "20:30")  # minutengenau

    def test_echte_ausgabe_von_jarvipyter5(self):
        # frisches Konto: 24 h pro Tag erlaubt; TIME_LEFT_DAY = Sekunden bis Mitternacht (17:57 Uhr)
        info = zeit.parse_userinfo((FIXTURES / "timekpra-userinfo-testkind-echt.txt").read_text())
        self.assertEqual(info["PLAYTIME_ACTIVITIES"], "")
        status = zeit.to_status(info, "testkind", 3)
        self.assertEqual(status["limit_heute_minuten"], 1440)
        self.assertEqual(status["rest_minuten"], 362)
        self.assertEqual((status["von"], status["bis"]), (0, 24))

    def test_geschenkte_minuten_hinter_uhrzeitgrenze(self):
        # echter Fall vom 24.12., 18:02 Uhr: Limit 2 h, 15 min geschenkt, aber nur noch bis 20 Uhr erlaubt
        info = {**zeit.parse_userinfo((FIXTURES / "timekpra-userinfo-testkind-echt.txt").read_text()),
                "LIMITS_PER_WEEKDAYS": "7200;7200;7200;7200;7200;10800;10800",
                "TIME_SPENT_BALANCE": "-900", "TIME_LEFT_DAY": "7090"}
        status = zeit.to_status(info, "testkind", 3)
        self.assertEqual(status["guthaben_minuten"], 135)
        self.assertEqual(status["rest_minuten"], 118)
        self.assertTrue(status["uhrzeit_begrenzt"])

    def test_restzeit_live_wenn_angemeldet(self):
        info = {**zeit.parse_userinfo(USERINFO), "TIME_LEFT_DAY": "1234"}
        self.assertEqual(zeit.to_status(info, "dean", 0)["rest_minuten"], 20)


class TimekprBackendTest(unittest.TestCase):
    def test_status(self):
        fake = FakeTimekpr()
        status = zeit.TimekprBackend("dean", run=fake, clock=saturday).status()
        self.assertEqual(fake.calls, [["--userinfo", "dean"]])
        self.assertEqual(status["rest_minuten"], 135)

    def test_unbekanntes_konto(self):
        # echte Antwort von jarvipyter5 (24.12.2026), solange es für das Konto noch keine Einstellungen gibt
        answer = 'User "dean" configuration is not found\n'
        backend = zeit.TimekprBackend("dean", run=FakeTimekpr(answer=answer), clock=monday)
        with self.assertRaises(zeit.BackendError):
            backend.status()

    def test_minuten_und_sperren(self):
        fake = FakeTimekpr()
        backend = zeit.TimekprBackend("dean", run=fake)
        backend.change_time("plus", 15)
        backend.change_time("minus", 30)
        backend.change_time("sperren", 0)
        self.assertEqual(fake.calls, [["--settimeleft", "dean", "+", "900"],
                                      ["--settimeleft", "dean", "-", "1800"],
                                      ["--settimeleft", "dean", "=", "0"]])

    def test_wochenplan(self):
        fake = FakeTimekpr()
        zeit.TimekprBackend("dean", run=fake).set_week([60, 60, 60, 60, 90, 120, 120], 9, 12)
        self.assertEqual(fake.calls, [["--setalloweddays", "dean", "1;2;3;4;5;6;7"],
                                      ["--settimelimits", "dean", "3600;3600;3600;3600;5400;7200;7200"],
                                      ["--setallowedhours", "dean", "ALL", "9;10;11"]])

    def test_fehler_wird_weitergereicht(self):
        backend = zeit.TimekprBackend("dean", run=FakeTimekpr(fail=True))
        with self.assertRaises(zeit.BackendError):
            backend.change_time("plus", 15)

    def test_programm_fehlt(self):
        with self.assertRaises(zeit.BackendError):
            zeit.TimekprBackend("dean", program="/gibt/es/nicht").status()

    def test_programm_lehnt_ab(self):
        with self.assertRaises(zeit.BackendError) as ctx:
            zeit.run_program([sys.executable, "-c", "import sys; print('nein', file=sys.stderr); sys.exit(1)"])
        self.assertIn("nein", str(ctx.exception))


class HeuteLaengerTest(unittest.TestCase):
    """„Heute länger“: ändert nur den heutigen Wochentag und stellt ihn am nächsten Tag zurück."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.now = [saturday()]
        self.fake = FakeTimekpr()
        self.backend = zeit.TimekprBackend("dean", run=self.fake, clock=lambda: self.now[0],
                                           state_dir=self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_samstag_eine_stunde_laenger(self):
        self.backend.change_time("verlaengern", 1)
        # Samstag 10 Uhr, erlaubt bis 20:30 -> eine Stunde nach dem normalen Ende: bis 21:30
        self.assertIn(["--setallowedhours", "dean", "6", "9;10;11;12;13;14;15;16;17;18;19;20;21[0-30]"],
                      self.fake.calls)
        saved = json.loads(self.backend.state_file.read_text())
        self.assertEqual(saved, {"datum": "2027-01-02", "tag": 6,
                                 "stunden": "9;10;11;12;13;14;15;16;17;18;19;20[0-30]"})

    def test_spaet_abends_eine_stunde_ab_jetzt(self):
        # Probelauf 24.12.: nach dem Ende geklickt -> eine Stunde ab jetzt (hier 20:45 -> 21:45)
        self.now[0] = time.struct_time((2027, 1, 2, 20, 45, 0, 5, 2, 0))
        self.backend.change_time("verlaengern", 1)
        self.assertIn(["--setallowedhours", "dean", "6", "9;10;11;12;13;14;15;16;17;18;19;20;21[0-45]"],
                      self.fake.calls)

    def test_guthaben_wird_aufgefuellt(self):
        fake = FakeTimekpr(USERINFO.replace("TIME_SPENT_BALANCE: 2700", "TIME_SPENT_BALANCE: 10800"))
        backend = zeit.TimekprBackend("dean", run=fake, clock=saturday, state_dir=self.tmp.name)
        backend.change_time("verlaengern", 1)  # Samstag 180 Min. schon verbraucht
        self.assertEqual(fake.calls[-1], ["--settimeleft", "dean", "+", "3600"])

    def test_genug_guthaben_nichts_dazu(self):
        self.backend.change_time("verlaengern", 1)
        self.assertFalse(any(call[0] == "--settimeleft" for call in self.fake.calls))

    def test_endstunde_lesen(self):
        self.assertEqual(zeit.allowed_end("9;19;20[0-30]"), 20 * 60 + 30)
        self.assertEqual(zeit.allowed_end("8;9;!19"), 20 * 60)
        self.assertEqual(zeit.allowed_end(""), 24 * 60)
        self.assertEqual(zeit.extended_hours("8;19;20;21[0-27]", 24 * 60), "8;19;20;21;22;23")

    def test_zweimal_verlaengern_merkt_den_ersten_plan(self):
        self.backend.change_time("verlaengern", 1)
        self.backend.change_time("verlaengern", 2)
        saved = json.loads(self.backend.state_file.read_text())
        self.assertTrue(saved["stunden"].endswith("20[0-30]"))

    def test_am_naechsten_tag_zurueck(self):
        self.backend.change_time("verlaengern", 2)
        self.now[0] = time.struct_time((2027, 1, 3, 9, 0, 0, 6, 3, 0))  # Sonntag
        self.backend.status()
        self.assertIn(["--setallowedhours", "dean", "6", "9;10;11;12;13;14;15;16;17;18;19;20[0-30]"],
                      self.fake.calls)
        self.assertFalse(self.backend.state_file.exists())

    def test_am_selben_tag_nichts_zurueck(self):
        self.backend.change_time("verlaengern", 1)
        calls = len(self.fake.calls)
        status = self.backend.status()
        self.assertTrue(status["heute_laenger"])
        self.assertEqual(status["bis"], 21)  # normales Ende 20:30, aufgerundet; nicht die Verlängerung
        self.assertEqual(self.fake.calls[calls:], [["--userinfo", "dean"]])

    def test_wochenplan_loescht_ausnahme(self):
        self.backend.change_time("verlaengern", 1)
        self.backend.set_week([60] * 7, 8, 20)
        self.assertFalse(self.backend.state_file.exists())

    def test_zustandsordner_nicht_beschreibbar(self):
        backend = zeit.TimekprBackend("dean", run=FakeTimekpr(), clock=saturday, state_dir="/gibt/es/nicht")
        with self.assertRaises(zeit.BackendError):
            backend.change_time("verlaengern", 1)


class CheckTest(unittest.TestCase):
    def test_erlaubte_aktionen(self):
        self.assertEqual(zeit.check_time_action({"aktion": "plus", "minuten": 15}), ("plus", 15))
        self.assertEqual(zeit.check_time_action({"aktion": "minus", "minuten": 240}), ("minus", 240))
        self.assertEqual(zeit.check_time_action({"aktion": "sperren"}), ("sperren", 0))
        self.assertEqual(zeit.check_time_action({"aktion": "verlaengern", "stunden": 2}), ("verlaengern", 2))

    def test_verbotene_aktionen(self):
        bad = [{"aktion": "plus", "minuten": 4}, {"aktion": "plus", "minuten": 241},
               {"aktion": "plus", "minuten": True}, {"aktion": "plus", "minuten": 15.0},
               {"aktion": "plus", "minuten": "15"}, {"aktion": "plus"},
               {"aktion": "loeschen", "minuten": 15}, {"aktion": "verlaengern", "stunden": 3},
               {"aktion": "verlaengern", "minuten": 60}, {}, []]
        for data in bad:
            with self.assertRaises(ValueError, msg=data):
                zeit.check_time_action(data)

    def week(self, **change):
        data = {"minuten": dict(zip(zeit.DAYS, [120] * 7)), "von": 8, "bis": 20}
        data.update(change)
        return data

    def test_wochenplan_gueltig(self):
        self.assertEqual(zeit.check_week(self.week()), ([120] * 7, 8, 20))
        self.assertEqual(zeit.check_week(self.week(von=0, bis=24))[1:], (0, 24))

    def test_wochenplan_ungueltig(self):
        bad = [self.week(von=20, bis=20), self.week(von=-1), self.week(bis=25), self.week(von="8"),
               self.week(minuten={"Mo": 60}), self.week(minuten=dict(zip(zeit.DAYS, [7] * 7))),
               self.week(minuten=dict(zip(zeit.DAYS, [725] * 7))), {"von": 8}, []]
        for data in bad:
            with self.assertRaises(ValueError, msg=data):
                zeit.check_week(data)


class DemoTest(unittest.TestCase):
    def test_zeit_aendern(self):
        demo = zeit.DemoBackend()
        start = demo.status()["rest_minuten"]
        demo.change_time("plus", 15)
        self.assertEqual(demo.status()["rest_minuten"], start + 15)
        demo.change_time("minus", 240)
        self.assertEqual(demo.status()["rest_minuten"], 0)  # nie unter null
        demo.change_time("plus", 30)
        demo.change_time("sperren", 0)
        self.assertEqual(demo.status()["rest_minuten"], 0)


if __name__ == "__main__":
    unittest.main()
