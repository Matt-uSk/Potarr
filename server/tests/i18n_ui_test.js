// Langues et « Ajoutés récemment » (serveur rempli par catalog_seed.py).
const fs = require("fs"), path = require("path"); const { JSDOM } = require("jsdom");
const BASE = process.env.BASE || "http://127.0.0.1:7676", root = path.join(__dirname, "..", "static");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8"), js = fs.readFileSync(path.join(root, "app.js"), "utf8");
const tick = (ms = 300) => new Promise((r) => setTimeout(r, ms));
let n = 0; const ok = (c, l) => { if (!c) { console.log("ÉCHEC :", l); process.exit(1); } n++; console.log("  ✓", l); };
async function page(jar, store, langs) {
  const dom = new JSDOM(html, { runScripts: "outside-only", url: BASE + "/" });
  const w = dom.window, errors = [];
  w.addEventListener("error", (e) => errors.push(e.message));
  Object.defineProperty(w, "localStorage", { value: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } } });
  Object.defineProperty(w.navigator, "languages", { value: langs, configurable: true });
  w.fetch = async (p, o = {}) => { const h = { ...(o.headers || {}) }; if (jar.c) h.Cookie = jar.c;
    const r = await fetch(BASE + p, { ...o, headers: h }); const sc = r.headers.get("set-cookie"); if (sc) jar.c = sc.split(";")[0];
    const t = await r.text(); return { ok: r.ok, status: r.status, json: async () => JSON.parse(t || "{}") }; };
  w.eval(js); await tick(600);
  return { w, $: (s) => w.document.querySelector(s), all: (s) => [...w.document.querySelectorAll(s)], errors };
}
(async () => {
  // repart d'un compte sans langue enregistrée
  const lr = await fetch(BASE + "/api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: "matt", password: "motdepasse-matt" }) });
  await fetch(BASE + "/api/account/lang", { method: "POST", headers: { "Content-Type": "application/json", Cookie: lr.headers.get("set-cookie").split(";")[0] }, body: JSON.stringify({ lang: "en" }) });
  let store = {}, jar = {};
  let p = await page(jar, store, ["en-GB", "en"]);
  ok(p.$("h1").textContent === "Sign in" && p.$("#go").textContent === "Sign in", "navigateur en anglais : écran de connexion en anglais");
  ok(p.$('[data-view="account"]').textContent === "My account" && p.$('#theme option[value="black"]').textContent === "OLED black", "menu et thèmes traduits");
  p.$("#u").value = "matt"; p.$("#p").value = "mauvais-mot-de-passe"; p.$("#go").click(); await tick(900);
  ok(p.$("#e").textContent === "Wrong username or password", "message d'erreur du serveur traduit : " + p.$("#e").textContent);
  p.$("#p").value = "motdepasse-matt"; p.$("#go").click(); await tick(1200);
  ok(p.$("#count").textContent.startsWith("302 titles · 1–48"), "catalogue en anglais : " + p.$("#count").textContent);
  ok(p.$("#sort option").textContent === "Recently added" && p.$("#q").placeholder === "Search a title or a year", "tri et recherche traduits");
  ok(!p.$("#recent").hidden && p.all("#recent .tile").length === 12 && p.$("#recent h2").textContent === "Recently added", "« Recently added » : 12 derniers titres en haut");
  ok(/ago$|just now/.test(p.$("#recent .tile .s").textContent), "date relative en anglais : " + p.$("#recent .tile .s").textContent);
  p.$("#q").value = "dune"; p.$("#q").dispatchEvent(new p.w.Event("input")); await tick(400);
  ok(p.$("#recent").hidden, "bandeau masqué pendant une recherche");
  p.$("#q").value = ""; p.$("#q").dispatchEvent(new p.w.Event("input")); await tick(400);
  p.$("#hide").checked = true; p.$("#hide").dispatchEvent(new p.w.Event("change")); p.$("#k").value = "episode"; p.$("#k").dispatchEvent(new p.w.Event("change")); await tick(200);
  ok(!p.$("#recent").hidden && p.all("#recent .tile").length === 12, "filtres actifs : bandeau toujours là");
  const firstRecent = p.$("#recent .tile .t").textContent;
  p.$("#recent .tile").click(); await tick(700);
  ok(p.$(".detail h1").textContent.startsWith(firstRecent), "et il ouvre la bonne fiche : " + firstRecent);
  p.$("#back").click(); await tick(800); p.$("#reset").click(); await tick(800);
  p.$('#pager [data-page="3"]').click(); await tick(200); ok(p.$("#recent").hidden, "page 3 : bandeau masqué");
  const again = await page(jar, store, ["en"]); await tick(800);
  ok(!again.$("#recent").hidden && again.$("#count").textContent.includes("1–48"), "nouvelle visite : page 1, bandeau visible");
  ok(again.w.document.title === "potarr" && again.$("#sname").hidden, "nom par défaut : pas de pastille en double");
  again.$('[data-view="admin"]').click(); await tick(800); again.$("#s-name").value = "M4tt <b>test</b>"; again.$("#s-go").click(); await tick(600);
  ok(again.$("#sname").textContent === "M4tt <b>test</b>" && !again.$("#sname b") && again.w.document.title === "M4tt <b>test</b>", "nom du serveur : pastille et onglet, sans interpréter le HTML");
  p.$('#pager [data-page="1"]').click(); await tick(200);
  p.$("#recent .tile").click(); await tick(700);
  ok(p.$("#back") && p.$("#back").textContent.includes("Catalogue") && p.$(".detail h1"), "clic dans le bandeau : fiche ouverte");
  p.$('[data-view="account"]').click(); await tick(700);
  ok(p.$("#lang").value === "en" && p.all("#lang option").length === 2, "Mon compte : choix de la langue (2 langues)");
  p.$("#lang").value = "fr"; p.$("#lang").dispatchEvent(new p.w.Event("change")); await tick(1200);
  ok(p.$('[data-view="account"]').textContent === "Mon compte" && p.$("h2").textContent.includes("Brancher"), "passage en français immédiat");
  const me = await (await fetch(BASE + "/api/me", { headers: { Cookie: jar.c } })).json();
  ok(me.user.lang === "fr", "langue enregistrée sur le compte");
  // autre navigateur, anglais, même compte : la langue du compte s'applique après connexion
  const p2 = await page(jar, {}, ["en-US"]); await tick(800);
  ok(p2.$('[data-view="catalog"]').textContent === "Catalogue" && p2.$("#count").textContent.includes("titres"), "autre navigateur : la langue du compte suit");
  ok(!p.errors.length && !p2.errors.length, "aucune erreur JavaScript" + (p.errors.concat(p2.errors).join(" | ")));
  console.log(`\n${n} vérifications passées`); process.exit(0);
})();
