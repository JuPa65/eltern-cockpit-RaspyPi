"""Prüft die Installationsdateien, ohne etwas zu installieren."""
import shutil
import subprocess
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
                     "NoNewPrivileges=yes", "--host ${HOST}"):
            self.assertIn(line, unit)
        self.assertNotIn("DynamicUser", unit)  # braucht die feste Gruppe timekpr

    def test_browser_richtlinien(self):
        import json
        chromium = json.loads((DEPLOY / "chromium-richtlinie.json").read_text())
        firefox = json.loads((DEPLOY / "firefox-richtlinie.json").read_text())
        self.assertEqual(chromium["DnsOverHttpsMode"], "off")
        self.assertFalse(firefox["policies"]["DNSOverHTTPS"]["Enabled"])


if __name__ == "__main__":
    unittest.main()
