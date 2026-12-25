"""Lernzeit: Deans Browser öffnet nur Seiten und Videos, die Jürgen oder Christian freigegeben haben.

Wie es geht:
  - Das Cockpit schreibt eine Richtliniendatei für Chromium. Ist Lernzeit an, steht darin
    „alles gesperrt außer der Liste“. Chromium liest die Datei nach wenigen Sekunden neu ein.
  - YouTube selbst bleibt dabei gesperrt. Warum? Klickt man auf YouTube ein vorgeschlagenes Video,
    lädt YouTube es innerhalb derselben Seite nach, und der Browser prüft das nicht (getestet 25.12.).
    Darum laufen freigegebene Videos auf einer eigenen kleinen Seite auf Deans Pi (videoseite()),
    eingebettet über youtube-nocookie.com. Ein Klick auf „mehr Videos“ führt zu youtube.com – gesperrt.
"""
import html
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from zeit import STATE_DIR, BackendError

POLICY_FILE = Path("/etc/chromium/policies/managed/eltern-lernzeit.json")
VIDEO_PORT = 34011    # die Videoseite für Dean, nur auf 127.0.0.1
MAX_ENTRIES = 50      # Freigabeliste: höchstens so viele Seiten und so viele Videos
MAX_TITLE = 80

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
# Webseite: Name mit Punkt, optional ein Pfad. Keine Leerzeichen, keine Sternchen.
SITE = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+(/[A-Za-z0-9._~/-]*)?$")


def video_id(link):
    """YouTube-Link -> Video-Kennung (11 Zeichen). Kein YouTube-Link -> None."""
    parts = urlsplit(link if "://" in link else "https://" + link)
    host = parts.netloc.lower().removeprefix("www.").removeprefix("m.")
    if host == "youtu.be":
        found = parts.path.strip("/")
    elif host in ("youtube.com", "youtube-nocookie.com"):
        found = parse_qs(parts.query).get("v", [""])[0]
        for prefix in ("/shorts/", "/embed/", "/live/"):
            if parts.path.startswith(prefix):
                found = parts.path[len(prefix):].strip("/")
    else:
        return None
    return found if VIDEO_ID.match(found) else None


def site(entry):
    """„https://www.Beispiel.de/kurs/“ -> „beispiel.de/kurs“. Ungültig -> ValueError."""
    parts = urlsplit(entry if "://" in entry else "https://" + entry)
    name = (parts.netloc.lower().removeprefix("www.") + parts.path).rstrip("/")
    if not SITE.match(name) or len(name) > 200:
        raise ValueError("Bitte eine Webseite wie „beispiel.de“ eingeben")
    if name.split("/")[0] in ("youtube.com", "youtu.be", "m.youtube.com"):
        raise ValueError("YouTube bitte als Video-Link eintragen, nicht als Webseite")
    return name


def check_lernzeit_action(data):
    """Freigabeliste der Aktionen. Gibt (aktion, wert) zurück oder wirft ValueError."""
    action = data.get("aktion")
    if action in ("an", "aus"):
        return action, None
    value = data.get("eintrag")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Eintrag fehlt")
    value = value.strip()
    if action in ("seite-hinzu", "seite-weg"):
        return action, site(value)
    if action == "video-hinzu":
        found = video_id(value)
        if not found:
            raise ValueError("Das ist kein YouTube-Link")
        title = data.get("titel", "")
        if not isinstance(title, str):
            raise ValueError("Titel ungültig")
        return action, {"id": found, "titel": title.strip()[:MAX_TITLE] or "Lernvideo"}
    if action == "video-weg":
        if not VIDEO_ID.match(value):
            raise ValueError("Video unbekannt")
        return action, value
    raise ValueError("unbekannte Aktion")


def policy(state):
    """Inhalt der Chromium-Richtlinie. Lernzeit aus: leer, alles wie sonst."""
    if not state["an"]:
        return {}
    allowed = list(state["seiten"])
    allowed.append(f"http://127.0.0.1:{VIDEO_PORT}")  # die Videoseite
    allowed += [f"youtube-nocookie.com/embed/{video['id']}" for video in state["videos"]]
    return {"URLBlocklist": ["*"], "URLAllowlist": allowed}


class Lernzeit:
    """Merkt sich Liste und Schalter in state_dir und schreibt die Chromium-Richtlinie."""

    def __init__(self, state_dir=STATE_DIR, policy_file=POLICY_FILE):
        self.state_file = Path(state_dir) / "lernzeit.json"
        self.policy_file = Path(policy_file)

    def status(self):
        try:
            state = json.loads(self.state_file.read_text())
        except FileNotFoundError:
            state = {}
        except (OSError, ValueError) as err:
            raise BackendError(f"Lernzeit-Liste nicht lesbar: {err}") from err
        return {"an": state.get("an", False), "seiten": state.get("seiten", []),
                "videos": state.get("videos", []), "videoseite": f"http://127.0.0.1:{VIDEO_PORT}"}

    def apply(self, action, value):
        state = self.status()
        if action in ("an", "aus"):
            state["an"] = action == "an"
        elif action == "seite-hinzu" and value not in state["seiten"]:
            self.check_room(state["seiten"])
            state["seiten"].append(value)
        elif action == "seite-weg":
            state["seiten"] = [s for s in state["seiten"] if s != value]
        elif action == "video-hinzu" and value["id"] not in [v["id"] for v in state["videos"]]:
            self.check_room(state["videos"])
            state["videos"].append(value)
        elif action == "video-weg":
            state["videos"] = [v for v in state["videos"] if v["id"] != value]
        self.save(state)
        return state

    @staticmethod
    def check_room(entries):
        if len(entries) >= MAX_ENTRIES:
            raise BackendError(f"Höchstens {MAX_ENTRIES} Einträge")

    def save(self, state):
        stored = {key: state[key] for key in ("an", "seiten", "videos")}
        try:
            self.state_file.write_text(json.dumps(stored))
            # Datei gibt es schon (install.sh legt sie an); wir überschreiben nur den Inhalt
            self.policy_file.write_text(json.dumps(policy(stored), indent=2))
        except OSError as err:
            raise BackendError(f"Lernzeit nicht gespeichert: {err.strerror}") from err


def videoseite(state):
    """Die Seite, die Dean sieht: alle freigegebenen Videos untereinander."""
    items = "\n".join(
        f'<section><h2>{html.escape(v["titel"])}</h2>'
        f'<iframe src="https://www.youtube-nocookie.com/embed/{v["id"]}?rel=0" '
        f'title="{html.escape(v["titel"])}" allow="fullscreen; picture-in-picture" '
        f'referrerpolicy="strict-origin-when-cross-origin"></iframe></section>'
        for v in state["videos"]) or "<p>Noch keine Videos freigegeben.</p>"
    return f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><title>Lernvideos</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body {{ font-family: system-ui, sans-serif; max-width: 900px; margin: 2rem auto; padding: 0 1rem; background: #f5f5f7; color: #1d1d1f; }}
section {{ background: #fff; border-radius: 16px; padding: 1rem 1.25rem 1.25rem; margin-bottom: 1.5rem; }}
h2 {{ font-size: 1.1rem; }}
iframe {{ width: 100%; aspect-ratio: 16 / 9; border: 0; border-radius: 12px; }}
</style></head>
<body><h1>Lernvideos</h1>
{items}
</body></html>"""
