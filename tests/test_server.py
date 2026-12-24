"""Tests für das Eltern-Cockpit. Ausführen: python -m unittest discover tests"""
import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402

PASSWORD = "geheim-genug-123"
FAST = 1000  # wenige Runden, damit die Tests schnell laufen


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class PasswordTest(unittest.TestCase):
    def test_richtiges_passwort(self):
        stored = server.hash_password(PASSWORD, rounds=FAST)
        self.assertTrue(server.check_password(PASSWORD, stored))

    def test_falsches_passwort(self):
        stored = server.hash_password(PASSWORD, rounds=FAST)
        self.assertFalse(server.check_password("falsch", stored))

    def test_passwort_nicht_im_klartext(self):
        self.assertNotIn(PASSWORD, server.hash_password(PASSWORD, rounds=FAST))

    def test_kaputte_datei(self):
        for stored in ("", "abc", "md5$1$00$00", "pbkdf2_sha256$x$00$00", "pbkdf2_sha256$10$zz$00"):
            self.assertFalse(server.check_password(PASSWORD, stored), stored)


class SessionsTest(unittest.TestCase):
    def test_gueltig_bis_ablauf(self):
        clock = FakeClock()
        sessions = server.Sessions(lifetime=60, clock=clock)
        token = sessions.start()
        self.assertTrue(sessions.valid(token))
        clock.now += 61
        self.assertFalse(sessions.valid(token))

    def test_abmelden_und_unbekannt(self):
        sessions = server.Sessions()
        token = sessions.start()
        sessions.end(token)
        self.assertFalse(sessions.valid(token))
        self.assertFalse(sessions.valid(None))
        self.assertFalse(sessions.valid("erfunden"))


class LoginGuardTest(unittest.TestCase):
    def test_sperre_nach_fehlversuchen(self):
        clock = FakeClock()
        guard = server.LoginGuard(max_fails=3, lock_seconds=300, clock=clock)
        for _ in range(3):
            self.assertEqual(guard.wait_seconds(), 0)
            guard.failed()
        self.assertEqual(guard.wait_seconds(), 300)
        clock.now += 300
        self.assertEqual(guard.wait_seconds(), 0)

    def test_erfolg_setzt_zurueck(self):
        guard = server.LoginGuard(max_fails=2)
        guard.failed()
        guard.succeeded()
        guard.failed()
        self.assertEqual(guard.wait_seconds(), 0)


class TimeActionTest(unittest.TestCase):
    def test_erlaubte_aktionen(self):
        self.assertEqual(server.check_time_action({"aktion": "plus", "minuten": 15}), ("plus", 15))
        self.assertEqual(server.check_time_action({"aktion": "minus", "minuten": 240}), ("minus", 240))
        self.assertEqual(server.check_time_action({"aktion": "sperren"}), ("sperren", 0))

    def test_verbotene_aktionen(self):
        bad = [
            {"aktion": "plus", "minuten": 4},
            {"aktion": "plus", "minuten": 241},
            {"aktion": "plus", "minuten": True},
            {"aktion": "plus", "minuten": 15.0},
            {"aktion": "plus", "minuten": "15"},
            {"aktion": "plus"},
            {"aktion": "loeschen", "minuten": 15},
            {},
            [],
        ]
        for data in bad:
            with self.assertRaises(ValueError, msg=data):
                server.check_time_action(data)


class HostTest(unittest.TestCase):
    def test_erlaubte_namen(self):
        for host in ("100.64.0.5:34010", "deanpi:34010", "DeanPi", "deanpi.tail1234.ts.net:34010"):
            self.assertTrue(server.host_allowed(host, "deanpi", "100.64.0.5"), host)

    def test_fremde_namen(self):
        for host in ("", "evil.example", "deanpi-evil.example", "localhost:34010", "[::1]:34010"):
            self.assertFalse(server.host_allowed(host, "deanpi", "100.64.0.5"), host)

    def test_localhost_nur_lokal(self):
        self.assertTrue(server.host_allowed("localhost:34010", "deanpi", "127.0.0.1"))
        self.assertTrue(server.host_allowed("[::1]:34010", "deanpi", "::1"))


class DemoBackendTest(unittest.TestCase):
    def test_zeit_aendern(self):
        demo = server.DemoBackend()
        start = demo.status()["rest_minuten"]
        demo.change_time("plus", 15)
        self.assertEqual(demo.status()["rest_minuten"], start + 15)
        demo.change_time("minus", 240)
        self.assertEqual(demo.status()["rest_minuten"], 0)  # nie unter null
        demo.change_time("plus", 30)
        demo.change_time("sperren", 0)
        self.assertEqual(demo.status()["rest_minuten"], 0)


class HttpTest(unittest.TestCase):
    """Echter Server auf einem freien Port, mit Übungs-Backend und Test-Passwort."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pw_file = Path(self.tmp.name) / "passwort"
        self.pw_file.write_text(server.hash_password(PASSWORD, rounds=FAST))
        self.guard = server.LoginGuard(max_fails=3)
        self.httpd = server.make_server(0, "127.0.0.1", server.DemoBackend(), self.pw_file,
                                        hostname="deanpi", guard=self.guard)
        self.port = self.httpd.server_port
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def request(self, method, path, body=None, headers=None, raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        head = {"Host": f"127.0.0.1:{self.port}", **(headers or {})}
        data = raw if raw is not None else (None if body is None else json.dumps(body))
        if data is not None:
            head.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=data, headers=head)
        res = conn.getresponse()
        content = res.read()
        conn.close()
        return res, content

    def post(self, path, body, cookie=None, **extra):
        headers = {"X-Cockpit": "1", **({"Cookie": cookie} if cookie else {}), **extra}
        return self.request("POST", path, body, headers)

    def login(self):
        res, _ = self.post("/api/anmelden", {"passwort": PASSWORD})
        self.assertEqual(res.status, 200)
        return res.getheader("Set-Cookie").split(";")[0]

    # --- Tests ---

    def test_seite_ohne_anmeldung(self):
        res, body = self.request("GET", "/")
        self.assertEqual(res.status, 200)
        self.assertIn(b"Eltern-Cockpit", body)
        self.assertEqual(res.getheader("X-Frame-Options"), "DENY")

    def test_keine_dateien_ausserhalb_static(self):
        for path in ("/../server.py", "/%2e%2e/server.py", "/tests/test_server.py"):
            res, _ = self.request("GET", path)
            self.assertEqual(res.status, 404, path)

    def test_status_nur_angemeldet(self):
        res, _ = self.request("GET", "/api/status")
        self.assertEqual(res.status, 401)

    def test_anmelden_und_zeit_geben(self):
        cookie = self.login()
        res, body = self.request("GET", "/api/status", headers={"Cookie": cookie})
        self.assertEqual(res.status, 200)
        before = json.loads(body)["rest_minuten"]
        res, _ = self.post("/api/zeit", {"aktion": "plus", "minuten": 15}, cookie)
        self.assertEqual(res.status, 200)
        _, body = self.request("GET", "/api/status", headers={"Cookie": cookie})
        self.assertEqual(json.loads(body)["rest_minuten"], before + 15)

    def test_cookie_ist_geschuetzt(self):
        res, _ = self.post("/api/anmelden", {"passwort": PASSWORD})
        cookie = res.getheader("Set-Cookie")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)

    def test_abmelden(self):
        cookie = self.login()
        self.post("/api/abmelden", {}, cookie)
        res, _ = self.request("GET", "/api/status", headers={"Cookie": cookie})
        self.assertEqual(res.status, 401)

    def test_falsches_passwort_und_sperre(self):
        for _ in range(3):
            res, _ = self.post("/api/anmelden", {"passwort": "falsch"})
            self.assertEqual(res.status, 401)
        res, _ = self.post("/api/anmelden", {"passwort": PASSWORD})
        self.assertEqual(res.status, 429)  # auch das richtige Passwort wartet jetzt

    def test_zeit_ohne_anmeldung(self):
        res, _ = self.post("/api/zeit", {"aktion": "sperren"})
        self.assertEqual(res.status, 401)

    def test_ohne_eigenen_kopf_verboten(self):
        cookie = self.login()
        res, _ = self.request("POST", "/api/zeit", {"aktion": "sperren"}, {"Cookie": cookie})
        self.assertEqual(res.status, 403)

    def test_fremde_herkunft_verboten(self):
        cookie = self.login()
        res, _ = self.post("/api/zeit", {"aktion": "sperren"}, cookie, Origin="http://evil.example")
        self.assertEqual(res.status, 403)

    def test_fremder_host_verboten(self):
        res, _ = self.request("GET", "/", headers={"Host": "evil.example"})
        self.assertEqual(res.status, 403)

    def test_ungueltige_werte(self):
        cookie = self.login()
        res, _ = self.post("/api/zeit", {"aktion": "plus", "minuten": 9999}, cookie)
        self.assertEqual(res.status, 400)
        res, _ = self.request("POST", "/api/zeit", headers={"X-Cockpit": "1", "Cookie": cookie}, raw="{kaputt")
        self.assertEqual(res.status, 400)

    def test_zu_grosse_anfrage(self):
        res, _ = self.request("POST", "/api/anmelden", headers={"X-Cockpit": "1"}, raw="x" * 2000)
        self.assertEqual(res.status, 413)

    def test_unbekannte_adresse(self):
        res, _ = self.request("GET", "/api/gibtsnicht")
        self.assertEqual(res.status, 404)


class OfflineTest(unittest.TestCase):
    """Ohne Anbindung meldet der Server 502 mit Grund, statt etwas zu erfinden."""

    def test_502_mit_grund(self):
        with tempfile.TemporaryDirectory() as tmp:
            pw_file = Path(tmp) / "passwort"
            pw_file.write_text(server.hash_password(PASSWORD, rounds=FAST))
            httpd = server.make_server(0, "127.0.0.1", None, pw_file, hostname="deanpi")
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                host = {"Host": f"127.0.0.1:{httpd.server_port}"}
                conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
                conn.request("POST", "/api/anmelden", json.dumps({"passwort": PASSWORD}),
                             {**host, "X-Cockpit": "1", "Content-Type": "application/json"})
                res = conn.getresponse()
                res.read()
                cookie = res.getheader("Set-Cookie").split(";")[0]
                conn.request("GET", "/api/status", headers={**host, "Cookie": cookie})
                res = conn.getresponse()
                self.assertEqual(res.status, 502)
                self.assertIn("error", json.loads(res.read()))
                conn.close()
            finally:
                httpd.shutdown()
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()
