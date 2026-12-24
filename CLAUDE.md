# CLAUDE.md – Eltern-Cockpit

Kindersicherung für Deans Raspberry Pi 5 (Raspberry Pi OS Trixie, Desktop labwc/Wayland).
Router bei Deans Familie ist Starlink; deshalb filtert der Pi selbst. Christian (Deans Vater) hat
die Aufsicht, Jürgen richtet ein. Dean (12) muss fragen, bevor er etwas ändert.

- Plan: `docs/plan.md` (ausführlich im Claude-Doc „Eltern-Cockpit für Deans Pi: Plan“)
- Schwesterprojekt mit gleichem Stil: `JuPa65/pironman-dashboard`

## Feste Entscheidungen
| Was | Wert |
|---|---|
| Port | 34010 |
| Zeit | Timekpr-nExt über `timekpra`; Dienstbenutzer in Gruppe `timekpr`, kein sudo |
| Filter | AdGuard Home über seine HTTP-API, nur 127.0.0.1 |
| Zugang | nur Tailscale (`--host <Tailscale-IP>`), Passwort, Sitzung 12 h |
| Gesteuertes Konto | nur `dean` (Konstante `KID`) |

## Regeln für den Code
- **Nur Python-Standardbibliothek.** Kein pip, kein Flask.
- **Oberfläche ohne Framework und ohne Build-Schritt**: `static/index.html`, `static/style.css`, `static/app.js`.
- **Schlank** und **lesbar für Einsteiger**: kurze Funktionen, deutsche Kommentare beim Warum.
  Abkürzungen tragen `# shortcut: <Grenze>, <wann nachbessern>`.
- **Fehler**: Fällt Timekpr oder AdGuard aus, antwortet der Server mit 502 und `{"error": "<Grund>"}`. Nie verschlucken.
- **Logging** auf stdout (systemd-Journal): INFO für Start/Stopp/Änderungen, WARNING für Ausfälle und Fehlversuche.
- **Tests**: `unittest`, `tests/test_*.py`, echte Beispielausgaben in `tests/fixtures/`. `python -m unittest discover tests`.
- **Pfade und Programme sind Parameter**, damit Tests überall laufen.

## Sicherheit
- Jede Aktion steht in einer Freigabeliste mit Prüfung der Werte.
- Keine `sudo`-Befehle aus dem Cockpit heraus.
- Skripte mit Wirkung auf einen Pi (z. B. `deploy/install.sh`) zeigt Claude Jürgen zuerst als Entwurf;
  ausgeführt wird erst nach seinem OK.
