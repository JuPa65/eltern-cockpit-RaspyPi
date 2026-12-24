"""Zeitsteuerung: Timekpr-nExt über das Kommandozeilenwerkzeug `timekpra`, dazu ein Übungsmodus.

Der Cockpit-Benutzer ist in der Gruppe `timekpr`. Damit darf er `timekpra` ohne sudo benutzen
(so steht es in der Anleitung von Timekpr-nExt).
"""
import subprocess
import threading
import time

TIMEKPRA = "/usr/bin/timekpra"
TIMEOUT = 10  # Sekunden; danach gilt Timekpr als ausgefallen
DAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
MAX_DAY_MINUTES = 720  # höchstens 12 Stunden pro Tag einstellbar


class BackendError(Exception):
    """Das gesteuerte Programm (Timekpr, AdGuard) hat nicht geantwortet oder abgelehnt."""


# ---------- Prüfung der Eingaben (Freigabeliste) ----------

def check_time_action(data):
    """Prüft eine Zeit-Aktion. Gibt (aktion, minuten) zurück oder wirft ValueError mit Grund.
    Erlaubt sind nur: plus/minus 5–240 Minuten und sperren."""
    if not isinstance(data, dict):
        raise ValueError("erwartet: {\"aktion\": …}")
    action = data.get("aktion")
    if action == "sperren":
        return action, 0
    if action not in ("plus", "minus"):
        raise ValueError("unbekannte Aktion")
    minutes = data.get("minuten")
    if not is_int(minutes) or not 5 <= minutes <= 240:
        raise ValueError("Minuten müssen zwischen 5 und 240 liegen")
    return action, minutes


def check_week(data):
    """Prüft einen Wochenplan {"minuten": {"Mo": 120, …}, "von": 8, "bis": 20}.
    Gibt (liste_minuten_mo_bis_so, von, bis) zurück oder wirft ValueError."""
    minutes = data.get("minuten") if isinstance(data, dict) else None
    if not isinstance(minutes, dict) or set(minutes) != set(DAYS):
        raise ValueError("Minuten für alle sieben Tage nötig (Mo bis So)")
    week = [minutes[day] for day in DAYS]
    if not all(is_int(m) and 0 <= m <= MAX_DAY_MINUTES and m % 5 == 0 for m in week):
        raise ValueError(f"Minuten pro Tag: 0 bis {MAX_DAY_MINUTES}, in 5er-Schritten")
    start, end = data.get("von"), data.get("bis")
    if not (is_int(start) and is_int(end) and 0 <= start < end <= 24):
        raise ValueError("Uhrzeiten: von 0 bis 23, bis 1 bis 24, und von vor bis")
    return week, start, end


def is_int(value):
    # bool ist in Python auch eine Zahl (True == 1) – das wollen wir hier nicht
    return isinstance(value, int) and not isinstance(value, bool)


# ---------- Ausgabe von `timekpra --userinfo` lesen ----------

def parse_userinfo(text):
    """Zeilen „SCHLÜSSEL: Wert“ -> Wörterbuch. Kommentare und Leerzeilen werden übersprungen."""
    info = {}
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() and not key.startswith("#"):
            info[key.strip()] = value.strip()
    return info


def numbers(text):
    """„7;8;!9[0-30]“ -> [7, 8, 9]. Minuten in Klammern und „!“ (Stunde zählt nicht) brauchen wir nicht."""
    hours = (part.split("[")[0].strip().lstrip("!") for part in text.split(";"))
    return [int(h) for h in hours if h.isdigit()]


def week_limits(info):
    """Tageslimits in Minuten für Mo–So. Timekpr speichert die Limits nur für erlaubte Tage, in Sekunden."""
    allowed = numbers(info.get("ALLOWED_WEEKDAYS", "1;2;3;4;5;6;7"))
    limits = numbers(info.get("LIMITS_PER_WEEKDAYS", ""))
    week = {day: 0 for day in DAYS}
    for day_number, seconds in zip(allowed, limits):
        if 1 <= day_number <= 7:
            week[DAYS[day_number - 1]] = seconds // 60
    return week


def to_status(info, user, weekday):
    """Aus den Timekpr-Werten das machen, was die Cockpit-Seite anzeigt. weekday: 0 = Montag."""
    week = week_limits(info)
    limit = week[DAYS[weekday]]
    # Guthaben = Tageslimit minus Verbrauch; geschenkte Minuten stehen als Minus im Verbrauch
    spent = int(info.get("TIME_SPENT_BALANCE", info.get("TIME_SPENT_DAY", "0")))
    budget = max(0, limit - spent // 60)
    # Restzeit von Timekpr = Guthaben, aber höchstens bis zum Ende der erlaubten Uhrzeit
    left = int(info["TIME_LEFT_DAY"]) // 60 if "TIME_LEFT_DAY" in info else budget
    hours = numbers(info.get(f"ALLOWED_HOURS_{weekday + 1}", "")) or [0, 23]
    return {
        "demo": False,
        "konto": user,
        "rest_minuten": max(0, left),
        "guthaben_minuten": budget,
        # True: Es gäbe noch Zeit, aber die erlaubte Uhrzeit endet vorher (Probelauf 24.12.)
        "uhrzeit_begrenzt": budget > left,
        "limit_heute_minuten": limit,
        "erlaubt_von": f"{min(hours):02d}:00",
        "erlaubt_bis": f"{max(hours) + 1:02d}:00",
        "von": min(hours),
        "bis": max(hours) + 1,
        "woche": week,
    }


def run_program(args):
    """Startet ein Programm ohne Shell (keine Sonderzeichen-Tricks möglich) und gibt die Ausgabe zurück."""
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise BackendError(f"Timekpr nicht erreichbar: {err.__class__.__name__}") from err
    if done.returncode != 0:
        raise BackendError(f"Timekpr hat abgelehnt: {(done.stderr or done.stdout).strip()[:200]}")
    return done.stdout


class TimekprBackend:
    """Echte Zeitsteuerung. `run` und `clock` sind Parameter, damit Tests ohne Timekpr laufen."""

    def __init__(self, user, program=TIMEKPRA, run=run_program, clock=time.localtime):
        self.user = user
        self.program = program
        self.run = run
        self.clock = clock

    def call(self, *args):
        return self.run([self.program, *args])

    def status(self):
        info = parse_userinfo(self.call("--userinfo", self.user))
        if "LIMITS_PER_WEEKDAYS" not in info:
            raise BackendError(f"Timekpr kennt das Konto {self.user} nicht")
        return to_status(info, self.user, self.clock().tm_wday)

    def change_time(self, action, minutes):
        sign = {"plus": "+", "minus": "-", "sperren": "="}[action]
        self.call("--settimeleft", self.user, sign, str(minutes * 60))

    def set_week(self, week, start, end):
        """Tageslimits und erlaubte Stunden für alle Tage setzen."""
        self.call("--setalloweddays", self.user, "1;2;3;4;5;6;7")
        self.call("--settimelimits", self.user, ";".join(str(m * 60) for m in week))
        self.call("--setallowedhours", self.user, "ALL", ";".join(str(h) for h in range(start, end)))


class DemoBackend:
    """Übungsmodus: erfundene Werte im Arbeitsspeicher. Ändert nichts am Pi."""

    def __init__(self, user="dean"):
        self.user = user
        self.lock = threading.Lock()
        self.left = 75 * 60  # Sekunden
        self.week = dict(zip(DAYS, [120] * 5 + [180] * 2))
        self.start, self.end = 8, 20

    def status(self):
        with self.lock:
            return {
                "demo": True,
                "konto": self.user,
                "rest_minuten": self.left // 60,
                "guthaben_minuten": self.left // 60,
                "uhrzeit_begrenzt": False,
                "limit_heute_minuten": self.week[DAYS[time.localtime().tm_wday]],
                "erlaubt_von": f"{self.start:02d}:00",
                "erlaubt_bis": f"{self.end:02d}:00",
                "von": self.start,
                "bis": self.end,
                "woche": dict(self.week),
            }

    def change_time(self, action, minutes):
        with self.lock:
            if action == "sperren":
                self.left = 0
            elif action == "plus":
                self.left += minutes * 60
            else:
                self.left = max(0, self.left - minutes * 60)

    def set_week(self, week, start, end):
        with self.lock:
            self.week = dict(zip(DAYS, week))
            self.start, self.end = start, end
