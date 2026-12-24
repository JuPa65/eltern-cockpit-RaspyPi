# Plan: Eltern-Cockpit für Deans Pi

Ausführliche Fassung: Claude-Doc „Eltern-Cockpit für Deans Pi: Plan“
(https://claude.ai/artifact/C9vqekWrXMw21TqXaAymiz). Hier die Kurzfassung.

## Ziel
Jürgen und Christian steuern Deans Bildschirmzeit und den Internetfilter von einer Webseite aus,
vom Handy oder Laptop, nur über Tailscale.

## Funktionen der ersten Version
| Funktion | Baustein |
|---|---|
| Restzeit heute | Timekpr-nExt |
| Minuten geben/nehmen (+15, +30, −15) | Timekpr-nExt |
| Sofort sperren (Restzeit 0) | Timekpr-nExt |
| Wochenplan (Tageslimit, erlaubte Uhrzeiten) | Timekpr-nExt |
| Filterpause mit Dauer | AdGuard Home |
| Dienste sperren (z. B. YouTube) | AdGuard Home |

## Phasen
1. Gerüst: Server, Anmeldung, Seite, Tests, Übungsmodus. **Fertig (14.12.2026).**
2. Zeit: Anbindung an `timekpra`, Probelauf auf jarvipyter5 mit Testkonto.
3. Filter: Anbindung an AdGuard Home, Probelauf auf jarvipyter5 nur für den Pi selbst.
4. Installation: Skript für Deans Pi (Konto `dean`, Timekpr, AdGuard Home, Chromium-Richtlinie gegen
   „sicheres DNS“, Dienst, Tailscale). Nur als Entwurf, ausgeführt nach Jürgens OK.
5. Übergabe nach Weihnachten: Einrichtung, Anleitung für Christian, Lernunterlage.

## Annahmen (leicht änderbar)
- Startwerte Zeit: 120 Minuten an Schultagen, 180 am Wochenende, erlaubt 8–20 Uhr.
- Christian bekommt Zugang über Tailscale auf seinem Handy, gleiches Passwort.
- Dean sieht das Cockpit nicht.

## Merkposten für Phase 2
- `timekpra` spricht über D-Bus mit dem Timekpr-Dienst. Die systemd-Sandbox muss das erlauben
  (`AF_UNIX`, Gruppe `timekpr` als `SupplementaryGroups`, kein `DynamicUser` ohne Gruppe).
- Genaue Optionen und Ausgabe von `timekpra --help` / `--userinfo dean` auf jarvipyter5 erfassen
  und als Testdaten in `tests/fixtures/` ablegen.
