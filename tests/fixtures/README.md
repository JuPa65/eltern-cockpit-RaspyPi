# Testdaten

| Datei | Herkunft |
|---|---|
| `timekpra-userinfo-testkind-echt.txt` | **Echt**: `sudo timekpra --userinfo testkind` auf jarvipyter5, 24.12.2026 um 17:57, frisches Konto mit Standardwerten. |
| `timekpra-userinfo-dean.txt` | Im Aufbau der echten Ausgabe, mit eigenen Werten (2 h / 3 h, 8–20 Uhr, 45 min verbraucht) für die Tests. |
| `adguard-status.json` | Ausschnitt von `GET /control/status` laut AdGuard-Home-API (v0.107). Beim Probelauf durch echte Antwort ersetzen. |
| `adguard-blocked-services.json` | `GET /control/blocked_services/get` laut AdGuard-Home-API (ab v0.107.37). |
