# Eltern-Cockpit

Eine kleine Webseite auf Deans Raspberry Pi 5, mit der Jürgen und Christian Deans Bildschirmzeit
und den Internetfilter steuern. Das Cockpit misst und filtert nichts selbst, es steuert
vorhandene Programme: **Timekpr-nExt** (Zeit) und **AdGuard Home** (Filter).

Plan mit allen Phasen: [docs/plan.md](docs/plan.md)

## Stand

| Phase | Inhalt | Stand |
|---|---|---|
| 1 | Server mit Anmeldung, Seite im Apple-Stil, Tests, Übungsmodus | fertig |
| 2 | Anbindung an Timekpr-nExt (Restzeit, Minuten, Sperren, Wochenplan) | gebaut, Probelauf am Pi offen |
| 3 | Anbindung an AdGuard Home (Filterpause, gesperrte Dienste) | gebaut, Probelauf am Pi offen |
| 4 | Installationsskript für Deans Pi: [deploy/README.md](deploy/README.md) | Entwurf, erst nach OK ausführen |
| 5 | Übergabe, Anleitung für Christian, Kapitel in der Lernunterlage | offen |

## Ausprobieren (Übungsmodus, ändert nichts am Pi)

```bash
python3 server.py --passwort-setzen --passwort-datei ./passwort-test
python3 server.py --demo --passwort-datei ./passwort-test
# dann im Browser: http://localhost:34010
```

## Aufbau

| Datei | Aufgabe |
|---|---|
| `server.py` | Webserver, Anmeldung, Prüfungen |
| `zeit.py` | Timekpr-nExt über `timekpra` (und Übungsmodus) |
| `internetfilter.py` | AdGuard Home über seine HTTP-API (und Übungsmodus) |
| `static/` | Oberfläche |
| `deploy/` | Installation auf Deans Pi (Entwurf) |

## Tests

```bash
python3 -m unittest discover tests
```

## Sicherheit in Kürze

- Erreichbar nur über Tailscale (Start mit `--host <Tailscale-IP>`), nie über das Starlink-WLAN.
- Anmeldung mit Passwort; gespeichert wird nur eine Prüfsumme (PBKDF2). Nach 5 Fehlversuchen 5 Minuten Pause.
- Ändernde Anfragen nur von der eigenen Seite (Kopf `X-Cockpit`, Cookie `SameSite=Strict`).
- **Lernzeit:** Schalter im Cockpit. Ist er an, öffnet Deans Chromium nur freigegebene Webseiten
  und die Seite „Lernvideos“ (127.0.0.1:34011) mit den freigegebenen YouTube-Videos. youtube.com
  selbst bleibt gesperrt, weil YouTube vorgeschlagene Videos ohne neuen Seitenaufruf nachlädt und
  der Browser das nicht prüft (getestet 25.12.2026).
- „Heute länger“ (1 oder 2 Stunden) gilt nur für den heutigen Tag; danach stellt das Cockpit den
  Wochenplan selbst wieder her.
- Freigabeliste: nur das Konto `dean`, nur 5 bis 240 Minuten pro Knopfdruck, Filterpause nur 15/30/60 Minuten
  (ganz ausschalten geht nicht), nur acht festgelegte Dienste sperrbar.
- Jede Änderung steht mit Uhrzeit und Absender im Systemjournal.
