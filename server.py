"""Eltern-Cockpit – kleiner Webserver nur mit der Python-Standardbibliothek.

Jürgen und Christian steuern hier Deans Bildschirmzeit und den Internetfilter.
Der Server misst nichts selbst, er steuert vorhandene Programme (Timekpr-nExt, AdGuard Home).

Was er tut:
  /                     liefert die Oberfläche aus static/ aus (Anmeldeseite und Cockpit)
  GET  /api/sitzung     ist dieses Gerät angemeldet?
  POST /api/anmelden    Passwort prüfen, Sitzungs-Cookie setzen
  POST /api/abmelden    Sitzung beenden
  GET  /api/status      Restzeit, Tageslimit, Wochenplan (nur angemeldet)
  POST /api/zeit        Minuten geben/nehmen oder sofort sperren (nur angemeldet, Freigabeliste)
  POST /api/woche       Tageslimits und erlaubte Uhrzeiten setzen
  GET  /api/filter      Filter an/Pause, gesperrte Dienste
  POST /api/filter      Filter pausieren/einschalten, Dienst sperren/freigeben
  GET  /api/lernzeit    Lernzeit an/aus, freigegebene Seiten und Videos
  POST /api/lernzeit    Lernzeit schalten, Seite oder Video freigeben/entfernen
  (Zeit: zeit.py mit Timekpr-nExt · Filter: internetfilter.py mit AdGuard Home · Lernzeit: lernzeit.py)

Außerdem auf 127.0.0.1:34011 (nur am Pi selbst, ohne Anmeldung, nur lesen): Deans Seite „Lernvideos“.

Start:
  python3 server.py --passwort-setzen     einmalig: Passwort festlegen
  python3 server.py --host 100.x.y.z      Cockpit nur auf der Tailscale-Adresse starten
  python3 server.py --demo                Übungsmodus mit erfundenen Werten, ändert nichts am Pi
"""
import argparse
import getpass
import hashlib
import hmac
import json
import logging
import mimetypes
import secrets
import socket
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import internetfilter
import lernzeit
import zeit
from zeit import BackendError

PORT = 34010
STATIC_DIR = Path(__file__).parent / "static"
PASSWORD_FILE = Path("/etc/eltern-cockpit/passwort")
KID = "dean"                 # Freigabeliste: nur dieses Konto wird je gesteuert
SESSION_SECONDS = 12 * 3600  # nach 12 Stunden muss man sich neu anmelden
MAX_FAILS = 5                # so viele falsche Passwörter hintereinander …
LOCK_SECONDS = 300           # … dann ist die Anmeldung 5 Minuten gesperrt
MAX_BODY = 1024              # größter erlaubter Inhalt einer Anfrage in Byte
MAX_CONNECTIONS = 32         # höchstens so viele Verbindungen gleichzeitig
PBKDF2_ROUNDS = 600_000      # viele Runden: Passwort-Raten wird teuer

# Schutz-Kopfzeilen für jede Antwort: kein Raten des Dateityps, nicht in fremde Seiten
# einbetten, keine Adresse weitergeben, nur Dateien vom eigenen Server laden.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:",
    "Cache-Control": "no-store",
}

log = logging.getLogger("eltern-cockpit")
WARNED = set()                 # Warnungen, die schon im Protokoll stehen
WARNED_LOCK = threading.Lock()


# ---------- Passwort ----------

def hash_password(password, salt=None, rounds=PBKDF2_ROUNDS):
    """Passwort -> Prüfsumme „pbkdf2_sha256$Runden$Salz$Summe“. Das Passwort selbst wird nie gespeichert."""
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    return f"pbkdf2_sha256${rounds}${salt.hex()}${digest.hex()}"


def check_password(password, stored):
    """True, wenn das Passwort zur gespeicherten Prüfsumme passt. Kaputte Datei -> False."""
    try:
        kind, rounds, salt, digest = stored.strip().split("$")
        if kind != "pbkdf2_sha256":
            return False
        fresh = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
    except ValueError:
        return False
    # compare_digest braucht immer gleich lang, egal wo der Unterschied steckt
    return hmac.compare_digest(fresh.hex(), digest)


# ---------- Sitzungen und Schutz vor Passwort-Raten ----------

class Sessions:
    """Angemeldete Geräte: zufälliger Schlüssel -> Ablaufzeit. Liegt nur im Arbeitsspeicher.
    # shortcut: Neustart des Dienstes meldet alle ab, reicht für 2 Eltern; nachbessern bei Bedarf."""

    def __init__(self, lifetime=SESSION_SECONDS, clock=time.monotonic):
        self.lifetime = lifetime
        self.clock = clock
        self.active = {}
        self.lock = threading.Lock()

    def start(self):
        token = secrets.token_urlsafe(32)
        with self.lock:
            now = self.clock()
            self.active = {t: end for t, end in self.active.items() if end > now}  # Abgelaufene wegräumen
            self.active[token] = now + self.lifetime
        return token

    def valid(self, token):
        with self.lock:
            end = self.active.get(token or "")
            return end is not None and end > self.clock()

    def end(self, token):
        with self.lock:
            self.active.pop(token or "", None)


class LoginGuard:
    """Nach MAX_FAILS falschen Passwörtern ist die Anmeldung LOCK_SECONDS lang zu – für alle.
    Bewusst für alle: Wer rät, soll nicht einfach das Gerät wechseln können."""

    def __init__(self, max_fails=MAX_FAILS, lock_seconds=LOCK_SECONDS, clock=time.monotonic):
        self.max_fails = max_fails
        self.lock_seconds = lock_seconds
        self.clock = clock
        self.fails = 0
        self.locked_until = 0.0
        self.lock = threading.Lock()

    def wait_seconds(self):
        """0, wenn Anmelden erlaubt ist, sonst die Sekunden bis zum nächsten Versuch."""
        with self.lock:
            return max(0, int(self.locked_until - self.clock() + 0.999))

    def failed(self):
        with self.lock:
            self.fails += 1
            if self.fails >= self.max_fails:
                self.locked_until = self.clock() + self.lock_seconds
                self.fails = 0

    def succeeded(self):
        with self.lock:
            self.fails = 0


# ---------- Webserver ----------

def host_allowed(host, hostname, own_ip):
    """Nur Anfragen an unsere eigene Adresse oder unseren Namen (Schutz vor DNS-Rebinding).
    Erlaubt: IP, Rechnername, Name mit Endung (z. B. deanpi.tail1234.ts.net)."""
    if host.startswith("["):                      # IPv6: [::1]:34010
        name = host[1:host.find("]")]
    else:
        name = host.rsplit(":", 1)[0]               # Port abschneiden
    name, hostname = name.lower(), hostname.lower()
    if name == "localhost":
        return own_ip in ("127.0.0.1", "::1")       # nur wenn wir selbst lokal lauschen
    return bool(name) and (name in (own_ip, hostname) or name.startswith(hostname + "."))


def read_cookie(header, name="sitzung"):
    for part in (header or "").split(";"):
        key, _, value = part.strip().partition("=")
        if key == name:
            return value
    return None


class Handler(BaseHTTPRequestHandler):
    # Werden in make_server() gesetzt, damit Tests eigene Pfade und Nachbauten nutzen können.
    static_dir = STATIC_DIR
    password_file = PASSWORD_FILE
    backend = None   # Zeitsteuerung (Timekpr-nExt oder Übungsmodus)
    web_filter = None  # Internetfilter (AdGuard Home oder Übungsmodus)
    learning = None    # Lernzeit (Freigabeliste für Deans Browser)
    sessions = None
    guard = None
    hostname = socket.gethostname()
    timeout = 10  # stumme Verbindungen nach 10 s schließen

    def version_string(self):
        return "eltern-cockpit"  # Kopfzeile „Server“ ohne Python-Version

    # --- Prüfungen ---

    def from_known_host(self):
        own_ip = self.connection.getsockname()[0]
        if host_allowed(self.headers.get("Host", ""), self.hostname, own_ip):
            return True
        log.warning("Anfrage mit fremdem Host-Kopf abgewiesen: %r", self.headers.get("Host"))
        self.send_json(403, {"error": "unbekannte Adresse"})
        return False

    def from_own_page(self):
        """Ändernde Anfragen nur von unserer eigenen Seite: eigener Kopf X-Cockpit (den kann eine
        fremde Seite nicht ungefragt senden) und, falls vorhanden, passende Herkunft."""
        origin = self.headers.get("Origin")
        if self.headers.get("X-Cockpit") == "1" and (
                origin is None or urlsplit(origin).netloc == self.headers.get("Host")):
            return True
        self.send_json(403, {"error": "nur von der Cockpit-Seite erlaubt"})
        return False

    def logged_in(self):
        return self.sessions.valid(read_cookie(self.headers.get("Cookie")))

    def need_login(self):
        if self.logged_in():
            return True
        self.send_json(401, {"error": "bitte anmelden"})
        return False

    def read_json(self):
        """JSON aus der Anfrage lesen, höchstens MAX_BODY Byte. Bei Fehlern Antwort senden und None."""
        raw = self.headers.get("Content-Length", "")
        if not (raw.isascii() and raw.isdigit()):  # "-1" oder "abc" sofort abweisen
            self.send_json(400, {"error": "Content-Length fehlt oder ungültig"})
            return None
        if int(raw) > MAX_BODY:
            self.send_json(413, {"error": "Anfrage zu groß"})
            return None
        try:
            data = json.loads(self.rfile.read(int(raw)))
        except ValueError:
            data = None
        if not isinstance(data, dict):
            self.send_json(400, {"error": "kein gültiges JSON"})
            return None
        return data

    # --- Wege ---

    def do_GET(self):
        if not self.from_known_host():
            return
        path = urlsplit(self.path).path
        if path == "/api/sitzung":
            self.send_json(200, {"angemeldet": self.logged_in()})
        elif path == "/api/status":
            if self.need_login():
                self.call_backend(self.backend.status)
        elif path == "/api/filter":
            if self.need_login():
                self.call_backend(self.web_filter.status)
        elif path == "/api/lernzeit":
            if self.need_login():
                self.call_backend(self.learning.status)
        elif path.startswith("/api/"):
            self.send_json(404, {"error": "unbekannte Adresse"})
        else:
            self.send_static(path)

    def do_POST(self):
        if not self.from_known_host():
            return
        path = urlsplit(self.path).path
        routes = {"/api/anmelden": self.login, "/api/abmelden": self.logout, "/api/zeit": self.change_time,
                  "/api/woche": self.change_week, "/api/filter": self.change_filter,
                  "/api/lernzeit": self.change_learning}
        if path not in routes:
            self.send_json(404, {"error": "unbekannte Adresse"})
        elif self.from_own_page():
            routes[path]()

    def login(self):
        wait = self.guard.wait_seconds()
        if wait:
            self.send_json(429, {"error": f"zu viele Fehlversuche, bitte {wait} s warten"})
            return
        data = self.read_json()
        if data is None:
            return
        try:
            stored = self.password_file.read_text()
        except OSError as err:
            log.warning("Passwortdatei nicht lesbar: %s", err)
            self.send_json(500, {"error": "kein Passwort eingerichtet"})
            return
        password = data.get("passwort")
        if not isinstance(password, str) or not check_password(password, stored):
            self.guard.failed()
            log.warning("Falsches Passwort von %s", self.client_address[0])
            self.send_json(401, {"error": "Passwort falsch"})
            return
        self.guard.succeeded()
        token = self.sessions.start()
        log.info("Angemeldet: %s", self.client_address[0])
        # shortcut: ohne „Secure“, weil Tailscale die Verbindung schon verschlüsselt; nachbessern,
        # sobald das Cockpit per HTTPS (tailscale serve) läuft.
        cookie = f"sitzung={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_SECONDS}"
        self.send_json(200, {"ok": True}, {"Set-Cookie": cookie})

    def logout(self):
        self.sessions.end(read_cookie(self.headers.get("Cookie")))
        self.send_json(200, {"ok": True}, {"Set-Cookie": "sitzung=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"})

    def checked_input(self, check):
        """Angemeldet? Gültiges JSON? Besteht es die Prüfung? Dann das Prüfergebnis, sonst None."""
        if not self.need_login():
            return None
        data = self.read_json()
        if data is None:
            return None
        try:
            return check(data)
        except ValueError as err:
            self.send_json(400, {"error": str(err)})
            return None

    def change_time(self):
        checked = self.checked_input(zeit.check_time_action)
        if checked and self.call_backend(lambda: self.backend.change_time(*checked) or {"ok": True}):
            log.info("Zeit geändert: %s %s für %s (von %s)", *checked, self.backend.user, self.client_address[0])

    def change_week(self):
        checked = self.checked_input(zeit.check_week)
        if checked and self.call_backend(lambda: self.backend.set_week(*checked) or {"ok": True}):
            log.info("Wochenplan geändert: %s, %s–%s Uhr (von %s)", *checked, self.client_address[0])

    def change_filter(self):
        checked = self.checked_input(internetfilter.check_filter_action)
        if checked and self.call_backend(lambda: internetfilter.apply(self.web_filter, checked) or {"ok": True}):
            log.info("Filter geändert: %s (von %s)", checked, self.client_address[0])

    def change_learning(self):
        checked = self.checked_input(lernzeit.check_lernzeit_action)
        if checked and self.call_backend(lambda: self.learning.apply(*checked)):
            log.info("Lernzeit geändert: %s %s (von %s)", *checked, self.client_address[0])

    # --- Antworten ---

    def call_backend(self, work):
        """Fragt das gesteuerte Programm. Fällt es aus: 502 mit Grund, und ein Eintrag im Protokoll."""
        try:
            data = work()
        except BackendError as err:
            self.warn_once(str(err))
            self.send_json(502, {"error": str(err)})
            return False
        self.send_json(200, data)
        return True

    def warn_once(self, reason):
        """Gleiche Warnung nicht alle 30 Sekunden wiederholen (die Seite fragt regelmäßig nach)."""
        with WARNED_LOCK:
            if reason in WARNED:
                return
            WARNED.add(reason)
        log.warning("Steuerung nicht möglich: %s (weitere gleiche Meldungen werden nicht protokolliert)", reason)

    def send_static(self, path):
        name = "index.html" if path == "/" else path.lstrip("/")
        file = (self.static_dir / name).resolve()
        # nur Dateien direkt aus static/, nie „../server.py“ o. Ä.
        if file.parent != self.static_dir.resolve() or not file.is_file():
            self.send_json(404, {"error": "nicht gefunden"})
            return
        kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        self.send_bytes(200, file.read_bytes(), kind + ("; charset=utf-8" if kind.startswith("text/") else ""))

    def send_json(self, status, data, extra=None):
        self.send_bytes(status, json.dumps(data).encode(), "application/json; charset=utf-8", extra)

    def send_bytes(self, status, body, kind, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for key, value in {**SECURITY_HEADERS, **(extra or {})}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass  # jede Anfrage protokollieren wäre zu viel; wichtige Ereignisse loggen wir selbst


class VideoHandler(BaseHTTPRequestHandler):
    """Deans Seite „Lernvideos“: nur lesen, nur am Pi selbst (127.0.0.1), darum ohne Anmeldung."""
    learning = None
    timeout = 10
    headers_out = {
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
                                   "frame-src https://www.youtube-nocookie.com",
        "Cache-Control": "no-store",
    }

    def version_string(self):
        return "eltern-cockpit"

    def do_GET(self):
        host = self.headers.get("Host", "")
        if host not in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"):
            self.send_error(403)
            return
        if urlsplit(self.path).path != "/":
            self.send_error(404)
            return
        try:
            body = lernzeit.videoseite(self.learning.status()).encode()
        except BackendError as err:
            body = f"<p>Lernvideos gerade nicht verfügbar: {err}</p>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for key, value in self.headers_out.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def make_video_server(learning, port=lernzeit.VIDEO_PORT):
    handler = type("LernvideoHandler", (VideoHandler,), {"learning": learning})
    return LimitedServer(("127.0.0.1", port), handler)


class LimitedServer(ThreadingHTTPServer):
    """Wie ThreadingHTTPServer, aber höchstens `max_connections` Verbindungen gleichzeitig."""
    daemon_threads = True

    def __init__(self, address, handler, max_connections=MAX_CONNECTIONS):
        super().__init__(address, handler)
        self.slots = threading.BoundedSemaphore(max_connections)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)  # kein Platz frei: Verbindung zu
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def make_server(port=PORT, host="127.0.0.1", backend=None, password_file=PASSWORD_FILE,
                static_dir=STATIC_DIR, hostname=None, sessions=None, guard=None, web_filter=None,
                learning=None):
    """Baut den Server. Alle Pfade und Helfer sind Parameter, damit Tests sie austauschen können."""
    settings = {
        "backend": backend or zeit.TimekprBackend(KID),
        "web_filter": web_filter or internetfilter.AdGuardBackend(),
        "learning": learning or lernzeit.Lernzeit(),
        "password_file": Path(password_file),
        "static_dir": Path(static_dir),
        "hostname": hostname or socket.gethostname(),
        "sessions": sessions or Sessions(),
        "guard": guard or LoginGuard(),
    }
    handler = type("CockpitHandler", (Handler,), settings)
    return LimitedServer((host, port), handler)


def start_restore_timer(backend, every=600):
    """Alle 10 Minuten prüfen, ob eine „heute länger“-Ausnahme von gestern zurückgenommen werden muss –
    auch wenn niemand das Cockpit offen hat."""
    def loop():
        while True:
            time.sleep(every)
            try:
                backend.restore_if_old()
            except BackendError as err:
                log.warning("Ausnahme zurücknehmen nicht möglich: %s", err)
    threading.Thread(target=loop, daemon=True).start()


def set_password(path):
    """Fragt zweimal nach dem neuen Passwort und speichert nur die Prüfsumme (Datei nur für den Besitzer lesbar)."""
    first = getpass.getpass("Neues Passwort (mind. 10 Zeichen): ")
    if len(first) < 10 or first != getpass.getpass("Noch einmal: "):
        print("Zu kurz oder nicht gleich – nichts geändert.")
        return 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(hash_password(first) + "\n")
    path.chmod(0o600)
    print(f"Gespeichert in {path}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Eltern-Cockpit für Deans Pi")
    parser.add_argument("--host", default="127.0.0.1", help="Adresse, z. B. die Tailscale-IP des Pi")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--passwort-datei", type=Path, default=PASSWORD_FILE)
    parser.add_argument("--passwort-setzen", action="store_true", help="Passwort festlegen und beenden")
    parser.add_argument("--adguard-zugang", type=Path, default=internetfilter.ACCESS_FILE,
                        help="Datei mit „benutzer:passwort“ für AdGuard Home")
    parser.add_argument("--konto", default=KID, help="gesteuertes Konto (nur für Probeläufe ändern)")
    parser.add_argument("--zustand-ordner", type=Path, default=zeit.STATE_DIR,
                        help="Ordner, in dem sich das Cockpit „heute länger“ und die Lernzeit merkt")
    parser.add_argument("--lernzeit-richtlinie", type=Path, default=lernzeit.POLICY_FILE,
                        help="Chromium-Richtliniendatei, die das Cockpit für die Lernzeit schreibt")
    parser.add_argument("--demo", action="store_true", help="Übungsmodus mit erfundenen Werten")
    args = parser.parse_args(argv)
    if args.passwort_setzen:
        return set_password(args.passwort_datei)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stdout)
    if args.demo:
        backend, web_filter = zeit.DemoBackend(args.konto), internetfilter.DemoFilter()
    else:
        backend = zeit.TimekprBackend(args.konto, state_dir=args.zustand_ordner)
        start_restore_timer(backend)
        web_filter = internetfilter.AdGuardBackend(access_file=args.adguard_zugang)
    if args.demo:  # Übungsmodus: Liste und Richtlinie nur in einem Wegwerf-Ordner
        scratch = Path(tempfile.mkdtemp(prefix="cockpit-demo-"))
        learning = lernzeit.Lernzeit(scratch, scratch / "richtlinie.json")
    else:
        learning = lernzeit.Lernzeit(args.zustand_ordner, args.lernzeit_richtlinie)
    httpd = make_server(args.port, args.host, backend, args.passwort_datei, web_filter=web_filter,
                        learning=learning)
    videos = make_video_server(learning)
    threading.Thread(target=videos.serve_forever, daemon=True).start()
    log.info("Lernvideos für Dean auf 127.0.0.1:%s", videos.server_port)
    log.info("Eltern-Cockpit läuft auf %s:%s%s", args.host, httpd.server_port, " (Übungsmodus)" if args.demo else "")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        videos.server_close()
        log.info("Eltern-Cockpit beendet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
