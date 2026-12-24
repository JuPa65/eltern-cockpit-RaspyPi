"""Internetfilter: AdGuard Home über seine HTTP-Schnittstelle (nur 127.0.0.1), dazu ein Übungsmodus.

AdGuard Home läuft auf Deans Pi und beantwortet alle Namensanfragen des Pi. Das Cockpit kann
den Filter kurz pausieren und einzelne Dienste sperren. Ganz abschalten geht bewusst nicht:
Jede Pause hat eine Dauer, danach schaltet AdGuard den Schutz selbst wieder ein.
"""
import base64
import http.client
import json
import threading
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from zeit import BackendError, is_int

ADGUARD = "http://127.0.0.1:3000"
ACCESS_FILE = Path("/etc/eltern-cockpit/adguard")  # eine Zeile „benutzer:passwort“
TIMEOUT = 3
MAX_ANSWER = 200_000
PAUSE_MINUTES = (15, 30, 60)  # nur diese Pausen sind erlaubt
# Freigabeliste: nur diese Dienste kann das Cockpit sperren (Kennung bei AdGuard -> Anzeigename)
SERVICES = {
    "youtube": "YouTube",
    "tiktok": "TikTok",
    "instagram": "Instagram",
    "snapchat": "Snapchat",
    "whatsapp": "WhatsApp",
    "discord": "Discord",
    "twitch": "Twitch",
    "roblox": "Roblox",
}


def check_filter_action(data):
    """Prüft eine Filter-Aktion. Gibt ein Tupel zurück oder wirft ValueError mit Grund.
    ("pause", minuten) · ("an",) · ("dienst", kennung, gesperrt)"""
    action = data.get("aktion") if isinstance(data, dict) else None
    if action == "an":
        return ("an",)
    if action == "pause":
        minutes = data.get("minuten")
        if not is_int(minutes) or minutes not in PAUSE_MINUTES:
            raise ValueError("Pause nur 15, 30 oder 60 Minuten")
        return ("pause", minutes)
    if action == "dienst":
        service, blocked = data.get("id"), data.get("gesperrt")
        if service not in SERVICES or not isinstance(blocked, bool):
            raise ValueError("unbekannter Dienst")
        return ("dienst", service, blocked)
    raise ValueError("unbekannte Aktion")


def service_list(blocked_ids):
    return [{"id": s, "name": name, "gesperrt": s in blocked_ids} for s, name in SERVICES.items()]


def apply(backend, action):
    """Führt eine geprüfte Aktion auf einem Filter-Backend aus."""
    if action[0] == "an":
        backend.protection(True)
    elif action[0] == "pause":
        backend.protection(False, action[1])
    else:
        backend.block_service(action[1], action[2])


class AdGuardBackend:
    """Echte Filtersteuerung. `fetch` ist ein Parameter, damit Tests ohne AdGuard laufen."""

    def __init__(self, base=ADGUARD, access_file=ACCESS_FILE, fetch=None):
        self.base = base
        self.access_file = Path(access_file)
        self.fetch = fetch or self.http
        self.lock = threading.Lock()  # Dienste lesen und schreiben ohne Durcheinander

    def auth_header(self):
        try:
            access = self.access_file.read_text().strip()
        except OSError as err:
            raise BackendError("AdGuard-Zugangsdatei fehlt") from err
        return "Basic " + base64.b64encode(access.encode()).decode()

    def http(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        request = Request(self.base + path, data=data, method=method,
                          headers={"Authorization": self.auth_header(), "Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=TIMEOUT) as res:
                raw = res.read(MAX_ANSWER)
        except (URLError, OSError, http.client.HTTPException) as err:
            raise BackendError(f"AdGuard Home nicht erreichbar: {err.__class__.__name__}") from err
        try:
            return json.loads(raw) if raw.strip() else {}
        except ValueError as err:
            raise BackendError("AdGuard Home hat unverständlich geantwortet") from err

    def status(self):
        state = self.fetch("GET", "/control/status")
        blocked = self.fetch("GET", "/control/blocked_services/get")
        return {
            "demo": False,
            "schutz": bool(state.get("protection_enabled")),
            "pause_sekunden": int(state.get("protection_disabled_duration") or 0) // 1000,
            "dienste": service_list(set(blocked.get("ids") or [])),
        }

    def protection(self, enabled, minutes=0):
        body = {"enabled": enabled}
        if not enabled:
            body["duration"] = minutes * 60 * 1000  # AdGuard rechnet in Millisekunden
        self.fetch("POST", "/control/protection", body)

    def block_service(self, service, blocked):
        with self.lock:
            current = self.fetch("GET", "/control/blocked_services/get")
            ids = set(current.get("ids") or [])
            ids = ids | {service} if blocked else ids - {service}
            # Zeitplan unverändert zurückgeben, sonst würde AdGuard ihn löschen
            body = {"ids": sorted(ids), "schedule": current.get("schedule") or {"time_zone": "Local"}}
            self.fetch("PUT", "/control/blocked_services/update", body)


class DemoFilter:
    """Übungsmodus für den Filter: Werte im Arbeitsspeicher, ändert nichts am Pi."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.paused_until = 0.0
        self.blocked = {"tiktok"}

    def status(self):
        left = max(0, int(self.paused_until - self.clock()))
        return {"demo": True, "schutz": left == 0, "pause_sekunden": left, "dienste": service_list(self.blocked)}

    def protection(self, enabled, minutes=0):
        self.paused_until = 0.0 if enabled else self.clock() + minutes * 60

    def block_service(self, service, blocked):
        (self.blocked.add if blocked else self.blocked.discard)(service)
