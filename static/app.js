// Eltern-Cockpit – holt den Stand vom Server und schickt die Knopfdrücke zurück.
"use strict";

const RING = 326.7;      // Umfang des Rings (2 · π · 52), so lang ist der volle Strich
const REFRESH_MS = 30000; // alle 30 Sekunden neu laden
const TAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];

const $ = (id) => document.getElementById(id);
let timer = null;

// Jede Anfrage an den Server. Der Kopf X-Cockpit zeigt: Das kommt von unserer eigenen Seite.
async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Cockpit": "1" },
    body: JSON.stringify(body),
  };
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && path !== "/api/anmelden") {
    zeigeAnmeldung();
  }
  if (!res.ok) {
    throw new Error(data.error || `Fehler ${res.status}`);
  }
  return data;
}

function zeigeAnmeldung() {
  clearInterval(timer);
  $("cockpit").hidden = true;
  $("anmeldung").hidden = false;
  $("passwort").focus();
}

function zeigeCockpit() {
  $("anmeldung").hidden = true;
  $("cockpit").hidden = false;
  ladeStatus();
  clearInterval(timer);
  timer = setInterval(ladeStatus, REFRESH_MS);
}

function zeigeFehler(text) {
  $("fehler").textContent = text || "";
  $("fehler").hidden = !text;
}

async function ladeStatus() {
  try {
    zeichne(await api("/api/status"));
    zeigeFehler("");
  } catch (err) {
    zeigeFehler(err.message);
  }
}

// Zahlen und Ring auf den neuesten Stand bringen
function zeichne(s) {
  $("demo-hinweis").hidden = !s.demo;
  $("konto").textContent = s.konto.charAt(0).toUpperCase() + s.konto.slice(1);
  $("rest").textContent = s.rest_minuten;
  $("limit").textContent = s.limit_heute_minuten;
  $("fenster").textContent = `${s.erlaubt_von}–${s.erlaubt_bis} Uhr`;

  const anteil = Math.min(1, s.rest_minuten / Math.max(1, s.limit_heute_minuten));
  const ring = $("ring");
  ring.style.strokeDashoffset = RING * (1 - anteil);
  ring.classList.toggle("knapp", anteil > 0 && anteil < 0.2);
  ring.classList.toggle("leer", anteil === 0);

  const heute = TAGE[(new Date().getDay() + 6) % 7]; // JavaScript zählt ab Sonntag
  $("woche-tage").replaceChildren(...TAGE.map((t) => zelle("th", t, t === heute)));
  $("woche-minuten").replaceChildren(...TAGE.map((t) => zelle("td", s.woche[t] ?? "–", t === heute)));
}

function zelle(art, text, heute) {
  const el = document.createElement(art);
  el.textContent = text; // textContent statt innerHTML: kein fremdes HTML möglich
  el.classList.toggle("heute", heute);
  return el;
}

async function zeitAendern(aktion, minuten) {
  const knoepfe = document.querySelectorAll("#cockpit button");
  knoepfe.forEach((k) => { k.disabled = true; });
  try {
    await api("/api/zeit", { aktion, minuten });
    await ladeStatus();
  } catch (err) {
    zeigeFehler(err.message);
  } finally {
    knoepfe.forEach((k) => { k.disabled = false; });
  }
}

// ---------- Knöpfe verbinden ----------

document.addEventListener("DOMContentLoaded", async () => {
  $("anmeldeformular").addEventListener("submit", async (event) => {
    event.preventDefault();
    $("anmeldefehler").textContent = "";
    try {
      await api("/api/anmelden", { passwort: $("passwort").value });
      $("passwort").value = "";
      zeigeCockpit();
    } catch (err) {
      $("anmeldefehler").textContent = err.message;
    }
  });

  $("abmelden").addEventListener("click", async () => {
    await api("/api/abmelden", {}).catch(() => {});
    zeigeAnmeldung();
  });

  document.querySelectorAll("[data-aktion]").forEach((knopf) => {
    knopf.addEventListener("click", () => zeitAendern(knopf.dataset.aktion, Number(knopf.dataset.minuten)));
  });

  // Sperren erst nach Rückfrage – ohne Browser-Dialog, damit es auf dem Handy gut aussieht
  $("sperren").addEventListener("click", () => { $("sperr-frage").hidden = false; });
  $("sperren-nein").addEventListener("click", () => { $("sperr-frage").hidden = true; });
  $("sperren-ja").addEventListener("click", async () => {
    $("sperr-frage").hidden = true;
    await zeitAendern("sperren", 0);
  });

  try {
    const { angemeldet } = await api("/api/sitzung");
    angemeldet ? zeigeCockpit() : zeigeAnmeldung();
  } catch {
    zeigeAnmeldung();
  }
});
