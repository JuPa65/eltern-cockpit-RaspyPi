# Eltern-Cockpit

Eine kleine Webseite auf Deans Raspberry Pi 5, mit der Jürgen und Christian Deans Bildschirmzeit
und später den Internetfilter steuern. Das Cockpit misst und filtert nichts selbst, es steuert
vorhandene Programme: **Timekpr-nExt** (Zeit) und **AdGuard Home** (Filter).

Plan mit allen Phasen: [docs/plan.md](docs/plan.md)

## Stand

| Phase | Inhalt | Stand |
|---|---|---|
| 1 | Server mit Anmeldung, Seite im Apple-Stil, Tests, Übungsmodus | fertig |
| 2 | Anbindung an Timekpr-nExt (Restzeit, Minuten, Sperren, Wochenplan) | offen |
| 3 | Anbindung an AdGuard Home (Filterpause, gesperrte Dienste) | offen |
| 4 | Installationsskript für Deans Pi (Entwurf, erst nach OK ausführen) | offen |
| 5 | Übergabe, Anleitung für Christian, Kapitel in der Lernunterlage | offen |

## Ausprobieren (Übungsmodus, ändert nichts am Pi)

```bash
python3 server.py --passwort-setzen --passwort-datei ./passwort-test
python3 server.py --demo --passwort-datei ./passwort-test
# dann im Browser: http://localhost:34010
```

## Tests

```bash
python3 -m unittest discover tests
```

## Sicherheit in Kürze

- Erreichbar nur über Tailscale (Start mit `--host <Tailscale-IP>`), nie über das Starlink-WLAN.
- Anmeldung mit Passwort; gespeichert wird nur eine Prüfsumme (PBKDF2). Nach 5 Fehlversuchen 5 Minuten Pause.
- Ändernde Anfragen nur von der eigenen Seite (Kopf `X-Cockpit`, Cookie `SameSite=Strict`).
- Freigabeliste: nur das Konto `dean`, nur 5 bis 240 Minuten pro Knopfdruck.
- Jede Änderung steht mit Uhrzeit und Absender im Systemjournal.
