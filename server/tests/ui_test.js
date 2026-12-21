// Drives the real potarr UI in jsdom against the live test server.
const fs = require("fs");
const { JSDOM } = require("jsdom");

const BASE = "http://127.0.0.1:7676";
const html = fs.readFileSync(require("path").join(__dirname, "..", "static", "index.html"), "utf8");
const js = fs.readFileSync(require("path").join(__dirname, "..", "static", "app.js"), "utf8");
let pass = 0;
const check = (c, label) => { if (!c) { console.log("ÉCHEC :", label); process.exit(1); } pass++; console.log("  ✓", label); };
const tick = (ms = 120) => new Promise((r) => setTimeout(r, ms));

async function page(cookieJar) {
  const dom = new JSDOM(html, { runScripts: "outside-only", url: BASE + "/" });
  const w = dom.window;
  const errors = [];
  w.addEventListener("error", (e) => errors.push(e.message));
  w.fetch = async (path, opts = {}) => {
    const headers = { ...(opts.headers || {}) };
    if (cookieJar.c) headers.Cookie = cookieJar.c;
    const r = await fetch(BASE + path, { ...opts, headers, redirect: "manual" });
    const sc = r.headers.get("set-cookie");
    if (sc) cookieJar.c = sc.split(";")[0];
    const text = await r.text();
    return { ok: r.ok, status: r.status, json: async () => JSON.parse(text || "{}") };
  };
  w.confirm = () => true;
  delete w.navigator.clipboard;
  let copied = null;
  w.document.execCommand = (c) => { if (c === "copy") { copied = w.document.activeElement && w.document.activeElement.value; return true; } return false; };
  w.eval(js);
  await tick(300);
  return { w, $: (s) => w.document.querySelector(s), errors, copied: () => copied };
}
const type = (w, el, text) => {
  for (const ch of text) {
    const ok = el.dispatchEvent(new w.KeyboardEvent("keydown", { key: ch, bubbles: true, cancelable: true }));
    if (ok) el.value += ch;
  }
  el.dispatchEvent(new w.Event("input", { bubbles: true }));
};

(async () => {
  console.log("connexion");
  const jar = {};
  let p = await page(jar);
  check(p.$("#u") && p.$("#p"), "écran de connexion affiché (serveur configuré)");
  type(p.w, p.$("#u"), "bobby");
  type(p.w, p.$("#p"), "motdepasse-bob");
  check(p.$("#u").value === "bobby", "la saisie n'est pas bloquée par le gestionnaire Entrée");
  p.$("#p").dispatchEvent(new p.w.KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  await tick(900);
  check(!p.$("#nav").hidden, "connecté avec la touche Entrée");
  check(p.$("#nav-admin").hidden, "bobby ne voit pas l'onglet Administration");

  console.log("catalogue");
  check(p.w.document.querySelectorAll(".tile").length >= 2, "tuiles du catalogue affichées");
  type(p.w, p.$("#q"), "arriv");
  await tick(700);
  const tiles = [...p.w.document.querySelectorAll(".tile")];
  check(tiles.length === 1 && tiles[0].textContent.includes("Arrival"), "recherche filtrée sur « arriv »");
  tiles[0].click();
  await tick(400);
  check(p.$("h1") && p.$("h1").textContent.includes("Arrival"), "fiche du film ouverte");
  check(p.w.document.querySelector(".rel").textContent.includes("Arrival.2016"), "nom de release affiché");
  check(p.w.document.querySelector(".pill.on"), "release marquée prête");

  console.log("mon compte");
  p.w.document.querySelector('[data-view="account"]').click();
  await tick(400);
  check(p.$("#tzk") && p.$("#tzk").textContent.length === 32, "clé Torznab affichée");
  const btn = p.w.document.querySelector("[data-copy]");
  btn.click(); await tick(100);
  check(btn.textContent === "Copié" && p.copied().endsWith("/torznab"), "bouton Copier fonctionne en http (repli)");
  check(p.w.document.querySelectorAll(".list li").length === 3, "état des trois services de l'agent");

  console.log("administration");
  const jarA = {};
  const a = await page(jarA);
  type(a.w, a.$("#u"), "matt"); type(a.w, a.$("#p"), "motdepasse-matt");
  a.$("#go").click(); await tick(900);
  check(!a.$("#nav-admin").hidden, "matt voit l'onglet Administration");
  a.w.document.querySelector('[data-view="admin"]').click(); await tick(500);
  const before = a.w.document.querySelectorAll("#inv-list li").length;
  type(a.w, a.$("#inv-note"), "Dédé");
  a.$("#inv-go").click(); await tick(700);
  check(a.w.document.querySelectorAll("#inv-list li").length === before + 1, "code d'invitation créé depuis l'interface");
  check(a.w.document.querySelectorAll("#users tr").length >= 5, "liste des membres affichée");
  const ban = a.w.document.querySelector("#users [data-ban]");
  ban.click(); await tick(700);
  check(a.w.document.querySelector("#users .pill.off"), "membre suspendu depuis l'interface");
  a.w.document.querySelector("#users [data-ban][data-state='0']").click(); await tick(700);

  console.log("assistant administrateur (serveur vierge)");
  const all = [...p.errors, ...a.errors];
  check(all.length === 0, `aucune erreur JavaScript (${all.join(" | ") || "—"})`);
  console.log(`\n${pass} vérifications d'interface passées`);
})();
