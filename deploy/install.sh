#!/usr/bin/env bash
# ENTWURF – noch nicht auf einem Pi ausgeführt. Erst nach Jürgens OK starten.
#
# Richtet die Kindersicherung auf Deans Raspberry Pi 5 ein (Raspberry Pi OS Trixie).
# Aufruf im geklonten Projektordner, angemeldet als Eltern-Konto (nicht als dean):
#     sudo bash deploy/install.sh               Deans eigener Pi: der ganze Pi wird gefiltert
#     sudo bash deploy/install.sh --nur-konto   gemeinsam genutzter Pi (z. B. jarvipyter5):
#                                               nur Deans Konto wird gefiltert, alle anderen nicht
#
# Vorher von Hand (siehe deploy/README.md):
#   - Tailscale installiert und angemeldet, mit `--accept-dns=false`
#   - AdGuard Home installiert, Einrichtung im Browser erledigt (Oberfläche 127.0.0.1:3000,
#     DNS 127.0.0.1:53 – bei --nur-konto stattdessen DNS 127.0.0.1:5300)
#
# Was passiert (jeder Schritt bricht bei einem Fehler sofort ab):
#   1. Prüfen: root, Python, Tailscale, AdGuard Home; Tests laufen lassen
#   2. Konto dean: anlegen falls nötig, ohne Adminrechte
#   3. Timekpr-nExt installieren, Startwerte für dean setzen
#   4. Browser: sicheres DNS aus, kein privates Fenster, SafeSearch an, Lernzeit-Datei
#      (auf Deans eigenem Pi ist Firefox gesperrt, Browser ist Chromium)
#   5. Namensauflösung über AdGuard Home: ganzer Pi, oder mit --nur-konto nur Deans Konto
#   6. Cockpit nach /opt kopieren, Benutzer cockpit, Passwort und AdGuard-Zugang
#   7. Dienst einrichten, starten, prüfen
# Mehrfach aufrufen ist ungefährlich: Schritte, die schon erledigt sind, werden übersprungen.
set -euo pipefail

SRC="$(cd "$(dirname "$0")/.." && pwd)"
DEST=/opt/eltern-cockpit
ETC=/etc/eltern-cockpit
KID="${KONTO:-dean}"   # anderes Kinderkonto: sudo KONTO=name bash deploy/install.sh
MODE=ganz
[ "${1:-}" = "--nur-konto" ] && MODE=konto
# Startwerte (später im Cockpit änderbar): Minuten Mo–So in Sekunden, erlaubt 8 bis 20 Uhr
LIMITS="7200;7200;7200;7200;7200;10800;10800"
HOURS="8;9;10;11;12;13;14;15;16;17;18;19"

if [ "$(id -u)" -ne 0 ]; then
    echo "Bitte mit sudo starten: sudo bash deploy/install.sh"
    exit 1
fi
if [ "${SUDO_USER:-}" = "$KID" ]; then
    echo "Bitte als Eltern-Konto starten, nicht als $KID."
    exit 1
fi

echo "1/7 Prüfen"
echo "  Kinderkonto: $KID · Filter: $MODE"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 oder neuer nötig."; exit 1; }
TS_IP=$(tailscale ip -4 2>/dev/null | head -n1) || true
[ -n "$TS_IP" ] || { echo "Tailscale fehlt oder ist nicht angemeldet (siehe deploy/README.md)."; exit 1; }
systemctl is-active --quiet AdGuardHome || { echo "AdGuard Home läuft nicht (siehe deploy/README.md)."; exit 1; }
sudo -u "${SUDO_USER:-root}" sh -c "cd '$SRC' && python3 -m unittest discover tests -q"

echo "2/7 Konto $KID ohne Adminrechte"
if ! id "$KID" >/dev/null 2>&1; then
    adduser --comment "Dean" "$KID"   # fragt nach Deans Passwort
fi
for group in sudo adm lpadmin; do
    gpasswd -d "$KID" "$group" >/dev/null 2>&1 || true   # nur entfernen, falls drin
done
id "$KID"

echo "3/7 Timekpr-nExt"
apt-get install -y timekpr-next
getent group timekpr >/dev/null || groupadd --system timekpr
# Neustart, damit Timekpr ein eben angelegtes Konto kennt (Probelauf 24.12.: sonst „configuration is not found“)
systemctl restart timekpr
sleep 2
timekpra --setalloweddays "$KID" "1;2;3;4;5;6;7"
timekpra --settimelimits "$KID" "$LIMITS"
timekpra --setallowedhours "$KID" ALL "$HOURS"
timekpra --setlockouttype "$KID" terminate
timekpra --userinfo "$KID" | grep -E "LIMITS_PER_WEEKDAYS|LOCKOUT_TYPE"

echo "4/7 Browser-Richtlinien"
install -d -m 755 /etc/chromium/policies/managed /etc/firefox/policies
# Vorhandene Firefox-Regeln nicht einfach überschreiben: einmalig sichern
if [ -f /etc/firefox/policies/policies.json ] && [ ! -f /etc/firefox/policies/policies.json.vorher ]; then
    cp -p /etc/firefox/policies/policies.json /etc/firefox/policies/policies.json.vorher
    echo "  alte Firefox-Regeln gesichert: /etc/firefox/policies/policies.json.vorher"
fi
install -m 644 "$SRC/deploy/chromium-richtlinie.json" /etc/chromium/policies/managed/eltern-cockpit.json
install -m 644 "$SRC/deploy/firefox-richtlinie.json" /etc/firefox/policies/policies.json
if [ "$MODE" = ganz ]; then
    # Lernzeit wirkt nur in Chromium. Auf Deans eigenem Pi ist Firefox darum ganz gesperrt,
    # sonst könnte er damit die Lernzeit umgehen.
    python3 - "$SRC/deploy/firefox-richtlinie.json" > /etc/firefox/policies/policies.json <<'PY'
import json, sys
rules = json.load(open(sys.argv[1]))
rules["policies"]["WebsiteFilter"] = {"Block": ["<all_urls>"]}
print(json.dumps(rules, indent=2))
PY
fi
# Lernzeit: diese Datei schreibt das Cockpit (Benutzer cockpit), Chromium liest sie
LERN=/etc/chromium/policies/managed/eltern-lernzeit.json
[ -s "$LERN" ] || echo '{}' > "$LERN"
getent group cockpit >/dev/null || groupadd --system cockpit
chown root:cockpit "$LERN"
chmod 664 "$LERN"

echo "5/7 Namensauflösung über AdGuard Home ($MODE)"
if [ "$MODE" = konto ]; then
    # Nur Deans Konto: Firewall-Regel leitet seine DNS-Anfragen auf AdGuard (Port 5300) um
    command -v nft >/dev/null || apt-get install -y nftables
    ss -lun | grep -q "127.0.0.1:5300" || { echo "AdGuard Home lauscht nicht auf 127.0.0.1:5300."; exit 1; }
    install -d -m 755 "$ETC"
    sed "s/^define KIND = .*/define KIND = \"$KID\"/" "$SRC/deploy/dns-nur-konto.nft" > "$ETC/dns-nur-konto.nft"
    chmod 644 "$ETC/dns-nur-konto.nft"
    nft -c -f "$ETC/dns-nur-konto.nft"   # -c: nur prüfen
    install -m 644 "$SRC/deploy/eltern-dns.service" /etc/systemd/system/eltern-dns.service
    systemctl daemon-reload
    systemctl enable eltern-dns.service
    systemctl restart eltern-dns.service
    sudo -u "$KID" getent hosts raspberrypi.com >/dev/null \
        || { echo "Namensauflösung für $KID klappt nicht – AdGuard Home prüfen."; exit 1; }
    echo "  nur $KID fragt AdGuard Home, alle anderen Konten wie bisher"
else
    # Für jede aktive Verbindung (WLAN, LAN): DNS fest auf den Pi selbst, keine Vorgabe vom Router
    nmcli -t -f NAME,TYPE connection show --active | while IFS=: read -r name type; do
        case "$type" in
            *wireless*|*ethernet*)
                nmcli connection modify "$name" ipv4.dns 127.0.0.1 ipv4.ignore-auto-dns yes \
                    ipv6.ignore-auto-dns yes
                nmcli connection up "$name" >/dev/null
                echo "  $name: DNS -> AdGuard Home"
                ;;
        esac
    done
    getent hosts raspberrypi.com >/dev/null || { echo "Namensauflösung klappt nicht – AdGuard Home prüfen."; exit 1; }
fi

echo "6/7 Cockpit nach $DEST"
id cockpit >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin -g cockpit cockpit
usermod -aG timekpr cockpit
install -d -m 755 "$DEST" "$DEST/static"
install -m 644 "$SRC"/server.py "$SRC"/zeit.py "$SRC"/internetfilter.py "$SRC"/lernzeit.py "$DEST/"
install -m 644 "$SRC"/static/* "$DEST/static/"
install -d -m 750 -o root -g cockpit "$ETC"
if [ ! -s "$ETC/passwort" ]; then
    echo "  Eltern-Passwort für das Cockpit festlegen:"
    python3 "$DEST/server.py" --passwort-setzen --passwort-datei "$ETC/passwort"
fi
if [ ! -s "$ETC/adguard" ]; then
    read -r -p "  AdGuard-Benutzername: " AG_USER
    read -r -s -p "  AdGuard-Passwort: " AG_PASS; echo
    printf '%s:%s\n' "$AG_USER" "$AG_PASS" > "$ETC/adguard"
fi
chown root:cockpit "$ETC/passwort" "$ETC/adguard"
chmod 640 "$ETC/passwort" "$ETC/adguard"
printf 'HOST=%s\nKONTO=%s\n' "$TS_IP" "$KID" > "$ETC/umgebung"
chmod 644 "$ETC/umgebung"

echo "7/7 Dienst einrichten und prüfen"
install -m 644 "$SRC/deploy/eltern-cockpit.service" /etc/systemd/system/eltern-cockpit.service
systemd-analyze verify /etc/systemd/system/eltern-cockpit.service
systemctl daemon-reload
systemctl enable eltern-cockpit.service
systemctl restart eltern-cockpit.service
sleep 2
systemctl is-active eltern-cockpit.service
curl -fsS "http://$TS_IP:34010/api/sitzung"
echo
echo "Fertig. Vom Eltern-Handy (mit Tailscale): http://$TS_IP:34010"
echo "Wichtig: $KID braucht ein eigenes Passwort und meldet sich mit seinem Konto an, nie mit diesem."
