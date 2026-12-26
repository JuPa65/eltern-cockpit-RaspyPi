"""Prüft die Installationsdateien, ohne etwas zu installieren."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy"


class DeployTest(unittest.TestCase):
    def test_skript_ohne_syntaxfehler(self):
        if not shutil.which("bash"):
            self.skipTest("bash fehlt (z. B. unter Windows)")
        subprocess.run(["bash", "-n", str(DEPLOY / "install.sh")], check=True)

    def test_skript_kopiert_alle_module(self):
        script = (DEPLOY / "install.sh").read_text()
        for module in sorted(ROOT.glob("*.py")):
            self.assertIn(f'"$SRC"/{module.name}', script, f"{module.name} fehlt in install.sh")

    def test_dienst_mit_eigenem_benutzer_und_grenzen(self):
        unit = (DEPLOY / "eltern-cockpit.service").read_text()
        for line in ("User=cockpit", "SupplementaryGroups=timekpr", "MemoryMax=40M",
                     "NoNewPrivileges=yes", "--host ${HOST}", "--konto ${KONTO}",
                     "StateDirectory=eltern-cockpit"):
            self.assertIn(line, unit)
        self.assertNotIn("DynamicUser", unit)  # braucht die feste Gruppe timekpr

    def test_dns_regel_nur_fuer_kinderkonto(self):
        rules = (DEPLOY / "dns-nur-konto.nft").read_text()
        self.assertIn('define KIND = "dean"', rules)  # install.sh ersetzt genau diese Zeile
        self.assertIn("meta skuid $KIND udp dport 53 redirect to :$ADGUARD_PORT", rules)
        self.assertIn("define KIND = .*", (DEPLOY / "install.sh").read_text())
        if shutil.which("nft"):
            # Syntax prüfen; nft verlangt ein vorhandenes Konto, darum hier „root“ statt „dean“
            with tempfile.NamedTemporaryFile("w", suffix=".nft") as tmp:
                tmp.write(rules.replace('define KIND = "dean"', 'define KIND = "root"'))
                tmp.flush()
                done = subprocess.run(["nft", "-c", "-f", tmp.name], capture_output=True, text=True)
            if "Operation not permitted" in done.stderr:
                self.skipTest("nft braucht hier Rechte")
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_browser_richtlinien(self):
        import json
        chromium = json.loads((DEPLOY / "chromium-richtlinie.json").read_text())
        firefox = json.loads((DEPLOY / "firefox-richtlinie.json").read_text())
        self.assertEqual(chromium["DnsOverHttpsMode"], "off")
        self.assertFalse(firefox["policies"]["DNSOverHTTPS"]["Enabled"])


if __name__ == "__main__":
    unittest.main()
