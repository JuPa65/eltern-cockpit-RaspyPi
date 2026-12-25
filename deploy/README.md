# Installation auf Deans Pi

> **Entwurf.** Noch auf keinem Pi ausgeprobiert. Vorher ein Probelauf auf jarvipyter5 mit einem
> Testkonto, dann erst Deans Pi – und nur nach Jürgens OK.

## 1. Von Hand vorbereiten (einmalig)

**Eltern-Konto:** Der Pi wird mit einem Eltern-Konto eingerichtet (das erste Konto, mit Adminrechten).
Dean bekommt später ein eigenes Konto ohne Adminrechte, das legt `install.sh` an.

**Tailscale** ([Anleitung](https://tailscale.com/kb/1031/install-linux)):

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up --accept-dns=false   # wichtig: Namen weiter über AdGuard Home auflösen
```

Danach im Tailscale-Konto prüfen, dass nur Jürgens und Christians Geräte im Netz sind.

**AdGuard Home** ([Anleitung](https://github.com/AdguardTeam/AdGuardHome#getting-started)):
installieren, dann im Browser `http://127.0.0.1:3000` die Einrichtung durchklicken:

| Einstellung | Wert |
|---|---|
| Admin-Oberfläche | nur `127.0.0.1`, Port 3000 |
| DNS-Server | nur `127.0.0.1`, Port 53 |
| Benutzer und Passwort | frei wählen, merken (fragt `install.sh` ab) |
| Einstellungen > Allgemein | „Kindersicherung“ und „Sichere Suche“ einschalten |
| Einstellungen > DNS > Upstream | z. B. `1.1.1.3` (Cloudflare für Familien) als zweite Schicht |

## 2. Skript starten

```bash
git clone https://github.com/JuPa65/eltern-cockpit-RaspyPi.git
cd eltern-cockpit-RaspyPi
sudo bash deploy/install.sh
```

Das Skript fragt nach Deans Passwort (falls das Konto neu ist), dem Eltern-Passwort fürs Cockpit
und den AdGuard-Zugangsdaten. Am Ende zeigt es die Adresse für das Eltern-Handy.

## Variante: gemeinsam genutzter Pi (z. B. jarvipyter5)

Wenn Dean auch an einem Pi arbeitet, den Erwachsene benutzen, soll nur **sein Konto** gefiltert
werden. Dafür gibt es `--nur-konto`:

- AdGuard Home bei der Einrichtung **DNS auf `127.0.0.1`, Port `5300`** (statt 53) lauschen lassen.
  So bleibt die normale Namensauflösung des Pi unberührt.
- Dann `sudo bash deploy/install.sh --nur-konto`.
- Eine Firewall-Regel (`deploy/dns-nur-konto.nft`, Dienst `eltern-dns`) leitet nur die
  DNS-Anfragen des Kontos `dean` zu AdGuard um. Alle anderen Konten merken nichts.
- Timekpr gilt ohnehin nur für `dean`. Browser-Richtlinien gelten für alle Konten des Pi
  (sicheres DNS aus, SafeSearch an); das stört Erwachsene kaum.
- Lernzeit gilt auf einem gemeinsam genutzten Pi für **alle** Chromium-Nutzer, solange sie an ist
  (Chromium kennt keine Richtlinie pro Konto). Firefox bleibt dort offen, Dean könnte ihn nutzen.
- Heißt das Kinderkonto anders: `sudo KONTO=name bash deploy/install.sh --nur-konto`.

## 3. Prüfen

- Als `dean` anmelden: Oben rechts erscheint die Restzeit von Timekpr.
- Im Browser `youtube.com` aufrufen, im Cockpit YouTube sperren, Seite neu laden: gesperrt.
- Im Cockpit „Jetzt sperren“: Dean wird abgemeldet.
- `sudo journalctl -u eltern-cockpit` zeigt jede Änderung mit Uhrzeit.

## Was das Skript ändert

| Was | Wo |
|---|---|
| Konto `dean` ohne `sudo`, `adm`, `lpadmin` | System |
| Timekpr-nExt mit Startwerten 120/180 min, 8–20 Uhr | `/var/lib/timekpr` |
| Browser: sicheres DNS aus, kein privates Fenster, SafeSearch | `/etc/chromium/policies/managed/`, `/etc/firefox/policies/` |
| DNS der aktiven Verbindungen fest auf 127.0.0.1 (nur ohne `--nur-konto`) | NetworkManager |
| Nur `--nur-konto`: DNS-Umleitung für das Kinderkonto | `/etc/eltern-cockpit/dns-nur-konto.nft`, Dienst `eltern-dns` |
| „Heute länger“-Merkzettel, Lernzeit-Liste | `/var/lib/eltern-cockpit` |
| Lernzeit-Richtlinie (schreibt das Cockpit) | `/etc/chromium/policies/managed/eltern-lernzeit.json` (root:cockpit, 664) |
| Nur ohne `--nur-konto`: Firefox ganz gesperrt (Lernzeit wirkt nur in Chromium) | `/etc/firefox/policies/policies.json` |
| Cockpit-Programm | `/opt/eltern-cockpit` |
| Passwort-Prüfsumme, AdGuard-Zugang, Tailscale-IP | `/etc/eltern-cockpit` (nur root und cockpit) |
| Dienst | `/etc/systemd/system/eltern-cockpit.service` |
