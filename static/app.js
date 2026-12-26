// Eltern-Cockpit – holt den Stand vom Server und schickt die Knopfdrücke zurück.
"use strict";

const RING = 326.7;      // Umfang des Rings (2 · π · 52), so lang ist der volle Strich
const REFRESH_MS = 30000; // alle 30 Sekunden neu laden
const TAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];

const $ = (id) => document.getElementById(id);
let timer = null;
let wocheBearbeitet = false; // true, solange jemand den Wochenplan ändert: dann nicht überschreiben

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

function zeigeFilterFehler(text) {
  $("filter-fehler").textContent = text ? `Nicht verbunden: ${text}` : "";
  $("filter-fehler").hidden = !text;
  $("filter-inhalt").classList.toggle("aus", Boolean(text));
}

async function ladeStatus() {
  // Zeit und Filter getrennt laden: Fällt eins aus, zeigt das andere trotzdem seine Werte
  const fehler = [];
  try {
    zeichne(await api("/api/status"));
  } catch (err) {
    fehler.push(err.message);
  }
  try {
    zeichneFilter(await api("/api/filter"));
    zeigeFilterFehler("");
  } catch (err) {
    zeigeFilterFehler(err.message);  // gehört zur Karte „Jugendschutz“, nicht nach oben
  }
  try {
    zeichneLernzeit(await api("/api/lernzeit"));
  } catch (err) {
    fehler.push(err.message);
  }
  zeigeFehler(fehler.join(" · "));
}

// Zahlen und Ring auf den neuesten Stand bringen
function zeichne(s) {
  $("demo-hinweis").hidden = !s.demo;
  $("konto").textContent = s.konto.charAt(0).toUpperCase() + s.konto.slice(1);
  $("rest").textContent = s.rest_minuten;
  $("limit").textContent = s.limit_heute_minuten;
  $("fenster").textContent = `${s.erlaubt_von}–${s.erlaubt_bis} Uhr`;
  // Mehr Guthaben als Restzeit: Die erlaubte Uhrzeit endet vorher, geschenkte Minuten gelten trotzdem
  $("uhrzeit-hinweis").hidden = !s.uhrzeit_begrenzt;
  $("laenger-hinweis").hidden = !s.heute_laenger;
  $("uhrzeit-hinweis").textContent =
    `Guthaben ${s.guthaben_minuten} Minuten, aber um ${s.erlaubt_bis} Uhr ist Schluss.`;

  const anteil = Math.min(1, s.rest_minuten / Math.max(1, s.limit_heute_minuten));
  const ring = $("ring");
  ring.style.strokeDashoffset = RING * (1 - anteil);
  ring.classList.toggle("knapp", anteil > 0 && anteil < 0.2);
  ring.classList.toggle("leer", anteil === 0);

  if (!wocheBearbeitet) {
    zeichneWoche(s);
  }
}

function zeichneWoche(s) {
  const heute = TAGE[(new Date().getDay() + 6) % 7]; // JavaScript zählt ab Sonntag
  $("woche-tage").replaceChildren(...TAGE.map((t) => zelle("th", t, t === heute)));
  $("woche-minuten").replaceChildren(...TAGE.map((t) => {
    const td = zelle("td", "", t === heute);
    const feld = document.createElement("input");
    Object.assign(feld, { type: "number", min: 0, max: 720, step: 5, value: s.woche[t] ?? 0, name: t });
    feld.setAttribute("aria-label", `Minuten am ${t}`);
    td.append(feld);
    return td;
  }));
  fuelleStunden($("von"), 0, 23, s.von);
  fuelleStunden($("bis"), 1, 24, s.bis);
}

function fuelleStunden(select, von, bis, gewaehlt) {
  const optionen = [];
  for (let h = von; h <= bis; h += 1) {
    const o = new Option(`${String(h).padStart(2, "0")}:00`, h);
    o.selected = h === gewaehlt;
    optionen.push(o);
  }
  select.replaceChildren(...optionen);
}

function zelle(art, text, heute) {
  const el = document.createElement(art);
  el.textContent = text; // textContent statt innerHTML: kein fremdes HTML möglich
  el.classList.toggle("heute", heute);
  return el;
}

async function wocheSpeichern(event) {
  event.preventDefault();
  const minuten = {};
  TAGE.forEach((t) => { minuten[t] = Number(document.querySelector(`#woche-minuten input[name=${t}]`).value); });
  const plan = { minuten, von: Number($("von").value), bis: Number($("bis").value) };
  try {
    await api("/api/woche", plan);
    $("woche-meldung").textContent = "Gespeichert.";
    wocheBearbeitet = false;
    await ladeStatus();
  } catch (err) {
    $("woche-meldung").textContent = err.message;
  }
}

// ---------- Internetfilter ----------

function zeichneFilter(f) {
  const pause = !f.schutz;
  $("filter-punkt").classList.toggle("pause", pause);
  $("filter-text").textContent = pause
    ? `Pause, noch ${Math.ceil(f.pause_sekunden / 60)} Minuten`
    : "Schutz ist an";
  $("pause-knoepfe").parentElement.hidden = pause;
  $("filter-an").hidden = !pause;
  $("dienste").replaceChildren(...f.dienste.map(dienstZeile));
}

function dienstZeile(d) {
  const li = document.createElement("li");
  const name = document.createElement("label");
  const schalter = document.createElement("input");
  Object.assign(schalter, { type: "checkbox", className: "schalter", checked: d.gesperrt, id: `dienst-${d.id}` });
  schalter.setAttribute("role", "switch");
  name.htmlFor = schalter.id;
  name.textContent = d.name;
  schalter.addEventListener("change", () => filterAendern({ aktion: "dienst", id: d.id, gesperrt: schalter.checked }));
  li.append(name, schalter);
  return li;
}

async function filterAendern(aktion) {
  try {
    await api("/api/filter", aktion);
  } catch (err) {
    zeigeFehler(err.message);
  }
  await ladeStatus();
}

// ---------- Lernzeit ----------

function zeichneLernzeit(l) {
  $("lernzeit-an").checked = l.an;
  $("lernzeit-text").textContent = l.an
    ? "An: Dean kann nur die Webseiten und Videos unten öffnen. Alles andere ist gesperrt."
    : "Aus: Dean surft normal, der Jugendschutz gilt trotzdem. Einschalten für Lernzeiten.";
  $("seiten").replaceChildren(...(l.seiten.length ? l.seiten.map((s) =>
    tabellenZeile([linkZelle(s, `https://${s}`)], { aktion: "seite-weg", eintrag: s }))
    : [leereZeile(2, "Noch keine Webseite erlaubt.")]));
  $("videos").replaceChildren(...(l.videos.length ? l.videos.map((v) =>
    tabellenZeile([textZelle(v.titel), linkZelle(`youtu.be/${v.id}`, `https://youtu.be/${v.id}`)],
      { aktion: "video-weg", eintrag: v.id }))
    : [leereZeile(3, "Noch kein Video erlaubt.")]));
}

function textZelle(text) {
  const td = document.createElement("td");
  td.textContent = text;  // textContent: ein Titel wird nie als HTML ausgeführt
  return td;
}

function linkZelle(text, ziel) {
  const td = document.createElement("td");
  const a = document.createElement("a");
  Object.assign(a, { href: ziel, textContent: text, target: "_blank", rel: "noopener noreferrer" });
  td.append(a);
  return td;
}

function leereZeile(spalten, text) {
  const td = textZelle(text);
  td.colSpan = spalten;
  td.className = "leise";
  const tr = document.createElement("tr");
  tr.append(td);
  return tr;
}

function tabellenZeile(zellen, wegAktion) {
  const tr = document.createElement("tr");
  const td = document.createElement("td");
  const weg = document.createElement("button");
  Object.assign(weg, { type: "button", className: "weg", textContent: "✕", title: "Entfernen" });
  weg.setAttribute("aria-label", `${zellen[0].textContent} entfernen`);
  weg.addEventListener("click", () => lernzeitAendern(wegAktion));
  td.className = "aktion-spalte";
  td.append(weg);
  tr.append(...zellen, td);
  return tr;
}

async function lernzeitAendern(aktion) {
  try {
    zeichneLernzeit(await api("/api/lernzeit", aktion));
    return true;
  } catch (err) {
    zeigeFehler(err.message);
    return false;
  }
}

async function zeitAendern(aktion, menge) {
  const knoepfe = document.querySelectorAll("#cockpit button");
  knoepfe.forEach((k) => { k.disabled = true; });
  // „verlaengern“ zählt in Stunden, alles andere in Minuten
  const body = aktion === "verlaengern" ? { aktion, stunden: menge } : { aktion, minuten: menge };
  try {
    await api("/api/zeit", body);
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
    const menge = Number(knopf.dataset.minuten ?? knopf.dataset.stunden);
    knopf.addEventListener("click", () => zeitAendern(knopf.dataset.aktion, menge));
  });

  $("wochenformular").addEventListener("submit", wocheSpeichern);
  $("wochenformular").addEventListener("input", () => { wocheBearbeitet = true; });

  document.querySelectorAll("[data-pause]").forEach((knopf) => {
    knopf.addEventListener("click", () => filterAendern({ aktion: "pause", minuten: Number(knopf.dataset.pause) }));
  });
  $("filter-an").addEventListener("click", () => filterAendern({ aktion: "an" }));

  $("lernzeit-an").addEventListener("change", (e) => lernzeitAendern({ aktion: e.target.checked ? "an" : "aus" }));
  $("seite-formular").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (await lernzeitAendern({ aktion: "seite-hinzu", eintrag: $("seite-neu").value })) $("seite-neu").value = "";
  });
  $("video-formular").addEventListener("submit", async (event) => {
    event.preventDefault();
    const neu = { aktion: "video-hinzu", eintrag: $("video-link").value, titel: $("video-titel").value };
    if (await lernzeitAendern(neu)) { $("video-link").value = ""; $("video-titel").value = ""; }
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
