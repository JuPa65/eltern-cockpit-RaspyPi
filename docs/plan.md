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
2. Zeit: Anbindung an `timekpra`. **Gebaut (24.12.2026)**, Probelauf auf jarvipyter5 mit Testkonto offen.
3. Filter: Anbindung an AdGuard Home. **Gebaut (24.12.2026)**, Probelauf offen.
4. Installation: **Entwurf in `deploy/` (24.12.2026).** Skript für Deans Pi (Konto `dean`, Timekpr, AdGuard Home, Chromium-Richtlinie gegen
   „sicheres DNS“, Dienst, Tailscale). Nur als Entwurf, ausgeführt nach Jürgens OK.
5. Übergabe nach Weihnachten: Einrichtung, Anleitung für Christian, Lernunterlage.

## Ergänzungen nach dem Probelauf (24.12.2026)
- Probelauf auf jarvipyter5 mit Konto `testkind`: Lesen, ±Minuten, Wochenplan, alles als Benutzer
  `cockpit` ohne sudo. Timekpr muss nach dem Anlegen eines Kontos neu gestartet werden.
- Restzeit ist durch das Ende der erlaubten Uhrzeit begrenzt; das Cockpit zeigt deshalb auch das Guthaben.
- Neu: „Heute länger“ (1/2 Stunden, nur heute) und Variante `--nur-konto` für gemeinsam genutzte Pis.

## Annahmen (leicht änderbar)
- Startwerte Zeit: 120 Minuten an Schultagen, 180 am Wochenende, erlaubt 8–20 Uhr.
- Christian bekommt Zugang über Tailscale auf seinem Handy, gleiches Passwort.
- Dean sieht das Cockpit nicht.

## Beim ersten Probelauf prüfen
- `timekpra` spricht über D-Bus mit dem Timekpr-Dienst. Die systemd-Sandbox muss das erlauben
  (`AF_UNIX`, Gruppe `timekpr` als `SupplementaryGroups`, kein `DynamicUser` ohne Gruppe).
- Genaue Optionen und Ausgabe von `timekpra --help` / `--userinfo dean` erfassen und die
  nachgebaute Datei `tests/fixtures/timekpra-userinfo-dean.txt` ersetzen. Unsicher sind vor allem:
  Schreibweise von `--settimeleft dean + 900`, `--setallowedhours dean ALL …`, und ob
  `TIME_SPENT_BALANCE` die richtige Grundlage für die Restzeit ist.
- Timekpr-Hinweise oben rechts unter labwc/Wayland: erscheinen sie für Dean?
- AdGuard-Kennungen der acht Dienste mit `GET /control/blocked_services/all` abgleichen.
