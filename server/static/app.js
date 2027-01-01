/* potarr — interface du serveur. JS sans dépendance. */
const $ = (s, r = document) => r.querySelector(s);
const app = $("#app");
const nav = $("#nav");

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  let data = {};
  try { data = await res.json(); } catch (_) { /* pas de corps */ }
  if (!res.ok) throw Object.assign(new Error(tm(data.error) || `HTTP ${res.status}`), data, { raw: data.error });
  return data;
}
/* Thème : auto (système), clair, sombre ou noir OLED — mémorisé dans ce navigateur. */
(() => {
  const sel = $("#theme");
  if (!sel) return;
  try { sel.value = localStorage.getItem("potarr.theme") || ""; } catch (_) { /* stockage indisponible */ }
  sel.onchange = () => {
    if (sel.value) document.documentElement.dataset.theme = sel.value; else delete document.documentElement.dataset.theme;
    try { if (sel.value) localStorage.setItem("potarr.theme", sel.value); else localStorage.removeItem("potarr.theme"); } catch (_) { /* idem */ }
  };
})();
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
/* ---------------------------------------------------------------- langues
   Le français est la langue source : les phrases françaises du code servent de clés.
   locales/<code>.json les traduit ; une clé absente reste en français.
   Les messages renvoyés par le serveur passent par tm(), qui accepte aussi des
   modèles du type « Radarr : {err} ». */
const I18N = { lang: "fr", dict: {}, tpls: [], langs: [{ code: "fr", label: "Français" }] };
function t(s, v) {
  let o = I18N.dict[s];
  if (o == null || o === "") o = s;
  return v ? o.replace(/\{(\w+)\}/g, (m, k) => (k in v ? v[k] : m)) : o;
}
const tn = (n, one, many, v = {}) => t(n > 1 ? many : one, { n, ...v });
const N_ = (s) => s;  // marque une phrase à traduire plus tard (listes de libellés)
function tm(msg) {
  if (msg == null) return "";
  const s = String(msg);
  if (I18N.dict[s]) return I18N.dict[s];
  for (const [re, names, out] of I18N.tpls) {
    const m = s.match(re);
    if (m) return out.replace(/\{(\w+)\}/g, (x, k) => { const i = names.indexOf(k); return i >= 0 ? tm(m[i + 1]) : x; });
  }
  return s;
}
const langStored = () => { try { return localStorage.getItem("potarr.lang") || ""; } catch (_) { return ""; } };
function pickLang() {
  const codes = I18N.langs.map((l) => l.code);
  const wanted = [langStored(), ...(navigator.languages || [navigator.language || ""])].filter(Boolean);
  for (const w of wanted) { const c = w.toLowerCase().split("-")[0]; if (codes.includes(c)) return c; }
  return codes.includes("en") ? "en" : "fr";
}
function applyStatic(root = document) {
  root.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
  root.querySelectorAll("[data-i18n-label]").forEach((el) => el.setAttribute("aria-label", t(el.dataset.i18nLabel)));
}
async function loadLangs() {
  try { const r = await fetch("/locales/index.json"); if (r.ok) I18N.langs = await r.json(); } catch (_) { /* hors ligne */ }
}
async function setLang(code, remember = true) {
  if (!I18N.langs.some((l) => l.code === code)) code = "fr";
  let dict = {};
  if (code !== "fr") { try { const r = await fetch(`/locales/${code}.json`); if (r.ok) dict = await r.json(); } catch (_) { /* repli en français */ } }
  delete dict._meta;
  I18N.lang = code; I18N.dict = dict;
  I18N.tpls = Object.keys(dict).filter((k) => /\{\w+\}/.test(k)).map((k) => {
    const names = [];
    const src = k.split(/(\{\w+\})/).map((part) => {
      const m = part.match(/^\{(\w+)\}$/);
      if (m) { names.push(m[1]); return "(.+?)"; }
      return part.replace(/[.*+?^$()|[\]\\]/g, "\\$&");
    }).join("");
    return [new RegExp(`^${src}$`, "s"), names, dict[k]];
  });
  document.documentElement.lang = code;
  if (remember) { try { localStorage.setItem("potarr.lang", code); } catch (_) { /* idem */ } }
  applyStatic();
}
const langOptions = () => I18N.langs.map((l) => `<option value="${l.code}" ${l.code === I18N.lang ? "selected" : ""}>${esc(l.label)}</option>`).join("");
const LOCALE = () => (I18N.lang === "fr" ? "fr-CH" : I18N.lang);
const fmtSize = (b) => { const u = t("o|Ko|Mo|Go|To").split("|"); if (!b) return `0 ${u[0]}`; const i = Math.min(4, Math.floor(Math.log(b) / Math.log(1024))); return `${(b / 1024 ** i).toFixed(i > 1 ? 1 : 0)} ${u[i]}`; };
const ago = (ts) => { if (!ts) return t("jamais"); const m = Math.round((Date.now() / 1000 - ts) / 60); return m < 1 ? t("à l'instant") : m < 60 ? t("il y a {n} min", { n: m }) : m < 1440 ? t("il y a {n} h", { n: Math.round(m / 60) }) : t("il y a {n} j", { n: Math.round(m / 1440) }); };
const resLabel = (r) => (r >= 2160 ? "4K" : r >= 1080 ? "1080p" : r >= 720 ? "720p" : r ? `${r}p` : "");
const epLabel = (s, eps) => (s == null ? "" : `S${String(s).padStart(2, "0")}` + (eps || []).map((e) => "E" + String(e).padStart(2, "0")).join(""));

/* Le presse-papiers n'existe qu'en contexte sécurisé : repli pour http:// */
async function copyText(text) {
  try { if (window.isSecureContext && navigator.clipboard) { await navigator.clipboard.writeText(text); return true; } } catch (_) { /* repli */ }
  const ta = document.createElement("textarea");
  ta.value = text; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;top:0;left:0;opacity:0";
  document.body.appendChild(ta); ta.focus(); ta.select(); ta.setSelectionRange(0, text.length);
  let ok = false; try { ok = document.execCommand("copy"); } catch (_) { ok = false; }
  ta.remove(); return ok;
}
function bindCopy(root = app) {
  root.querySelectorAll("[data-copy]").forEach((b) => (b.onclick = async () => {
    const ok = await copyText(b.dataset.copy);
    b.textContent = ok ? t("Copié") : t("Sélectionne et copie");
  }));
}
const onEnter = (el, fn) => { el.onkeydown = (e) => { if (e.key === "Enter") fn(); }; };

let ME = null;

/* ------------------------------------------------------------------ boot */
function showServerName(name) {
  const own = name && name.trim().toLowerCase() !== "potarr" ? name.trim() : "";
  $("#sname").textContent = own; $("#sname").title = own; $("#sname").hidden = !own;
  document.title = own || "potarr";
}
async function boot() {
  const me = await api("/api/me");
  ME = me;
  showServerName(me.server_name);
  const want = me.user && me.user.lang && !langStored() ? me.user.lang : (langStored() || I18N.lang);
  if (want !== I18N.lang) await setLang(want, false);
  if (me.version) $("#ver").textContent = `v${me.version}`;
  if (!me.configured) return setupWizard();
  if (!me.user) return login();
  nav.hidden = false;
  $("#nav-admin").hidden = !me.user.is_admin;
  $("#nav-agent").hidden = !me.user.agent_url;
  if (me.user.agent_url) $("#nav-agent").href = me.user.agent_url;
  render(here() || "catalog");
  checkUpdate();
}

/* Double authentification : même carte côté serveur et agent. */
const totpCard = (on, left, note) => `<section class="card" data-tab="security" id="totp"><div class="row between tight"><h2 style="margin:0">${t("Double authentification")}</h2><span class="pill ${on ? "on" : ""}">${on ? t("active") : t("inactive")}</span></div>
  <p class="small muted" style="margin-top:.5rem">${t("À chaque connexion, un code à 6 chiffres de ton application (Google Authenticator, Aegis, 2FAS, Bitwarden, 1Password…) est demandé en plus du mot de passe.")} ${note}</p>
  ${on ? `<p class="small ${left < 3 ? "warn" : "muted"}">${tn(left, "Il te reste {n} code de secours.", "Il te reste {n} codes de secours.")} ${t("Pour en avoir de nouveaux, désactive puis réactive.")}</p>` : ""}
  <div id="totp-body"><div class="grid2"><label>${t("Mot de passe actuel")}<input id="totp-pw" type="password" autocomplete="current-password"></label>
    ${on ? `<label>${t("Code à 6 chiffres ou code de secours")}<input id="totp-code" autocomplete="one-time-code"></label>` : ""}</div>
    <button class="${on ? "sm" : "primary"}" id="totp-go">${on ? t("Désactiver") : t("Activer")}</button></div>
  <p class="err" id="totp-e"></p></section>`;
function bindTotp(on, refresh) {
  const call = async (step, body, then) => {
    $("#totp-e").textContent = "";
    try { then(await api(`/api/account/2fa/${step}`, { method: "POST", body })); } catch (e) { $("#totp-e").textContent = e.message; }
  };
  const codes = (r) => {
    const all = r.recovery.join("\n");
    $("#totp .pill").className = "pill on"; $("#totp .pill").textContent = t("active");
    $("#totp-body").innerHTML = `<p><b>${t("C'est activé. Garde ces codes de secours en lieu sûr :")}</b></p>
      <p class="small muted">${t("Chacun remplace une fois ton téléphone si tu le perds. Ils ne seront plus jamais affichés.")}</p>
      <pre class="mono" id="totp-codes" style="line-height:1.7">${esc(all)}</pre>
      <div class="row tight"><button class="sm" data-copy="${esc(all)}">${t("Copier")}</button><button class="sm primary" id="totp-done">${t("Je les ai notés")}</button></div>`;
    bindCopy(); $("#totp-done").onclick = refresh;
  };
  const scan = (r) => {
    $("#totp-body").innerHTML = `<p class="small">${t("Scanne ce QR code avec ton application, puis saisis le code affiché.")} <b>${t("Rien n'est activé tant que ce code n'est pas validé.")}</b></p>
      <img src="${esc(r.qr)}" alt="QR code" style="max-width:220px;width:100%;border-radius:8px">
      <p class="small muted">${t("Impossible de scanner ? Saisis cette clé :")} <span class="mono" id="totp-secret">${esc(r.secret.replace(/(.{4})/g, "$1 ").trim())}</span></p>
      <label>${t("Code à 6 chiffres")}<input id="totp-code" inputmode="numeric" autocomplete="one-time-code" maxlength="7"></label>
      <button class="primary" id="totp-ok">${t("Vérifier et activer")}</button>`;
    const go = () => call("enable", { code: $("#totp-code").value }, codes);
    $("#totp-ok").onclick = go; onEnter($("#totp-code"), go); $("#totp-code").focus();
  };
  const first = () => call(on ? "disable" : "start", { password: $("#totp-pw").value, code: on ? $("#totp-code").value : undefined }, on ? refresh : scan);
  $("#totp-go").onclick = first; onEnter($(on ? "#totp-code" : "#totp-pw"), first);
}
/* Connexion : le code n'est demandé qu'après un mot de passe correct. */
function bindLogin() {
  const go = async () => {
    $("#e").textContent = "";
    try {
      const r = await api("/api/login", { method: "POST", body: { username: $("#u").value, password: $("#p").value, code: $("#code") ? $("#code").value : undefined } });
      if (!r.totp) return boot();
      $("#creds").hidden = true;
      $("#second").innerHTML = `<label>${t("Code à 6 chiffres")}<input id="code" autocomplete="one-time-code"></label><p class="small muted">${t("Téléphone perdu ? Saisis un de tes codes de secours à la place.")}</p>`;
      onEnter($("#code"), go); $("#code").focus();
    } catch (e) { $("#e").textContent = e.message; }
  };
  $("#go").onclick = go; onEnter($("#p"), go); $("#u").focus();
}
/* Passkeys (WebAuthn) : Touch ID, Face ID, Windows Hello, clé de sécurité, gestionnaire de mots de passe. */
const passkeysHere = () => !!window.PublicKeyCredential && !!ME?.passkey_origin && ME.passkey_origin === location.origin;
const fromB64 = (x) => Uint8Array.from(atob(x.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const toB64 = (b) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const sameKey = (list) => (list || []).map((c) => ({ ...c, id: fromB64(c.id) }));
async function passkeyCreate(o) {
  const c = await navigator.credentials.create({ publicKey: { ...o, challenge: fromB64(o.challenge), user: { ...o.user, id: fromB64(o.user.id) }, excludeCredentials: sameKey(o.excludeCredentials) } });
  return { id: c.id, rawId: toB64(c.rawId), type: c.type, response: { clientDataJSON: toB64(c.response.clientDataJSON), attestationObject: toB64(c.response.attestationObject) } };
}
async function passkeyGet(o) {
  const c = await navigator.credentials.get({ publicKey: { ...o, challenge: fromB64(o.challenge), allowCredentials: sameKey(o.allowCredentials) } }), r = c.response;
  return { id: c.id, rawId: toB64(c.rawId), type: c.type, response: { clientDataJSON: toB64(r.clientDataJSON), authenticatorData: toB64(r.authenticatorData), signature: toB64(r.signature), userHandle: r.userHandle ? toB64(r.userHandle) : null } };
}
const passkeyError = (e) => e.name === "NotAllowedError" || e.name === "AbortError" ? t("Annulé, ou aucune passkey pour ce site sur cet appareil.") : e.name === "InvalidStateError" ? t("Cet appareil a déjà une passkey pour ton compte.") : e.message;
const deviceName = () => { const u = navigator.userAgent; return /iPhone/.test(u) ? "iPhone" : /iPad/.test(u) || (/Mac/.test(u) && navigator.maxTouchPoints > 1) ? "iPad" : /Android/.test(u) ? "Android" : /Mac/.test(u) ? "Mac" : /Windows/.test(u) ? "Windows" : /Linux/.test(u) ? "Linux" : ""; };
const passkeyCard = (a) => `<section class="card" data-tab="security" id="passkeys"><h2>${t("Passkeys")}</h2>
  <p class="small muted">${t("Connecte-toi avec Touch ID, Face ID, Windows Hello ou une clé de sécurité, sans mot de passe ni code. Ton mot de passe reste valable en secours.")}</p>
  <ul class="list">${a.passkeys.map((k) => `<li><div><b>${esc(k.name)}</b>${k.usable ? "" : ` <span class="pill off">${t("ancienne adresse du serveur")}</span>`}<div class="meta">${t("ajoutée {when}", { when: ago(k.created_at) })} · ${k.last_used_at ? t("utilisée {when}", { when: ago(k.last_used_at) }) : t("jamais utilisée")}</div></div><button class="sm danger" data-pk="${k.id}" data-name="${esc(k.name)}">${t("Retirer")}</button></li>`).join("")}</ul>
  ${passkeysHere() ? `<div class="grid2"><label>${t("Nom de l'appareil")}<input id="pk-name" maxlength="40" value="${esc(deviceName())}"></label>
    <label>${t("Mot de passe actuel")}<input id="pk-pw" type="password" autocomplete="current-password"></label>
    ${a.totp ? `<label>${t("Code à 6 chiffres ou code de secours")}<input id="pk-code" autocomplete="one-time-code"></label>` : ""}</div>
    <button class="primary" id="pk-add">${t("Ajouter une passkey")}</button>`
    : `<p class="small warn">${ME?.passkey_origin ? t("Pour en ajouter une, ouvre le site par son adresse publique : {url}", { url: esc(ME.passkey_origin) }) : t("Indisponible : l'adresse publique du serveur doit être un nom de domaine en HTTPS.")}</p>`}
  <p class="err" id="pk-e"></p></section>`;
function bindPasskeys(refresh) {
  const fail = (e) => { $("#pk-e").textContent = passkeyError(e); };
  app.querySelectorAll("[data-pk]").forEach((b) => (b.onclick = () => {
    if (confirm(t("Retirer la passkey « {name} » ? Tes autres appareils connectés seront déconnectés.", { name: b.dataset.name }))) api(`/api/account/passkeys/${b.dataset.pk}`, { method: "DELETE" }).then(refresh).catch(fail);
  }));
  const add = $("#pk-add");
  if (!add) return;
  const go = async () => {
    $("#pk-e").textContent = ""; add.disabled = true;
    try {
      const r = await api("/api/account/passkeys/start", { method: "POST", body: { password: $("#pk-pw").value, code: $("#pk-code") ? $("#pk-code").value : undefined } });
      await api("/api/account/passkeys/finish", { method: "POST", body: { credential: await passkeyCreate(r.options), name: $("#pk-name").value } });
      return refresh();
    } catch (e) { fail(e); }
    add.disabled = false;
  };
  add.onclick = go; onEnter($("#pk-pw"), go); if ($("#pk-code")) onEnter($("#pk-code"), go);
}
async function passkeyLogin() {
  $("#e").textContent = "";
  try {
    const r = await api("/api/login/passkey/start", { method: "POST" });
    await api("/api/login/passkey/finish", { method: "POST", body: { credential: await passkeyGet(r.options) } });
    boot();
  } catch (e) { $("#e").textContent = passkeyError(e); }
}
function login() {
  nav.hidden = true;
  app.innerHTML = `
    <section class="card narrow">
      <div class="row between tight"><h1 style="margin:0">${t("Connexion")}</h1><select id="lang-mini" class="theme" aria-label="${t("Langue")}">${langOptions()}</select></div>
      <p class="muted small" style="margin-top:.75rem">${t("Ton compte a été créé par l'assistant de ton agent potarr.")}</p>
      <div id="creds"><label>${t("Identifiant")}<input id="u" autocomplete="username"></label>
      <label>${t("Mot de passe")}<input id="p" type="password" autocomplete="current-password"></label></div><div id="second"></div>
      <p class="err" id="e"></p>
      <div class="row tight"><button class="primary" id="go">${t("Se connecter")}</button>${passkeysHere() ? `<button id="pk-go">${t("Avec une passkey")}</button>` : ""}</div>
    </section>`;
  $("#lang-mini").onchange = async (e) => { await setLang(e.target.value); login(); };
  bindLogin();
  if ($("#pk-go")) $("#pk-go").onclick = passkeyLogin;
}
$("#logout").onclick = async () => { await api("/api/logout", { method: "POST" }); UPD = {}; $("#upd").hidden = true; history.replaceState(null, "", "/"); boot(); };

/* --------------------------------------------------------- assistant admin */
function setupWizard() {
  nav.hidden = true;
  const st = { username: "", password: "", public_url: location.origin, server_name: "potarr", tmdb_key: "", tmdb_language: "fr-FR" };
  let step = 0;
  const steps = [t("Administrateur"), t("Adresse publique"), "TMDB"];
  const render = () => {
    const rail = steps.map((s, i) => `<li class="${i < step ? "done" : i === step ? "cur" : ""}">${s}</li>`).join("");
    let body = "";
    if (step === 0) body = `
      <div class="row between tight"><h1 style="margin:0">${t("Bienvenue sur potarr")}</h1><select id="lang-mini" class="theme" aria-label="${t("Langue")}">${langOptions()}</select></div>
      <p class="muted" style="margin-top:.75rem">${t("Ce compte administre le serveur : invitations, membres, réglages. Tes potes auront chacun le leur, créé par leur agent.")}</p>
      <label>${t("Identifiant")}<input id="f-u" value="${esc(st.username)}" autocomplete="username"></label>
      <label>${t("Mot de passe (10 caractères minimum)")}<input id="f-p" type="password" value="${esc(st.password)}" autocomplete="new-password"></label>`;
    if (step === 1) body = `
      <h1>${t("Adresse publique")}</h1>
      <p class="muted">${t("L'adresse à laquelle les agents et les qBittorrent de tes potes joindront ce serveur. Elle sert pour l'indexer et pour le tracker : ce doit être une adresse joignable depuis Internet, idéalement en HTTPS derrière ton reverse proxy.")}</p>
      <label>${t("Adresse publique")}<input id="f-url" value="${esc(st.public_url)}" placeholder="https://potarr.example.com"></label>
      <label>${t("Nom affiché")}<input id="f-name" value="${esc(st.server_name)}"></label>`;
    if (step === 2) body = `
      <h1>${t("TMDB (facultatif)")}</h1>
      <p class="muted">${t("Sert à afficher jaquettes et synopsis dans le catalogue. Clé API v3 ou jeton de lecture v4, sur themoviedb.org → Paramètres → API. Ajoutable plus tard dans l'administration.")}</p>
      <label>${t("Clé TMDB")}<input id="f-k" type="password" value="${esc(st.tmdb_key)}"></label>
      <label>${t("Langue des fiches")}<select id="f-l">${["fr-FR", "fr-CA", "en-US", "de-DE", "it-IT"].map((l) => `<option ${l === st.tmdb_language ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <div class="row tight"><button class="sm" id="f-test">${t("Tester la clé")}</button><span id="f-res" class="small"></span></div>`;
    app.innerHTML = `<section class="card narrow"><ol class="rail">${rail}</ol>${body}
      <p class="err" id="e"></p>
      <div class="row"><button class="ghost" id="prev" ${step ? "" : "disabled"}>${t("Retour")}</button><button class="primary" id="next">${step === steps.length - 1 ? t("Terminer") : t("Continuer")}</button></div></section>`;
    if ($("#lang-mini")) $("#lang-mini").onchange = async (e) => { collect(); await setLang(e.target.value); render(); };
    if (step === 2) $("#f-test").onclick = async () => {
      const r = await api("/api/setup/tmdb-test", { method: "POST", body: { key: $("#f-k").value.trim() } });
      $("#f-res").textContent = r.ok ? t("Clé valide") : tm(r.error); $("#f-res").className = r.ok ? "small ok" : "small err";
    };
    $("#prev").onclick = () => { collect(); step--; render(); };
    $("#next").onclick = next;
    const first = app.querySelector("input"); if (first) first.focus();
  };
  const collect = () => {
    if (step === 0) { st.username = $("#f-u").value.trim(); st.password = $("#f-p").value; }
    if (step === 1) { st.public_url = $("#f-url").value.trim().replace(/\/+$/, ""); st.server_name = $("#f-name").value.trim(); }
    if (step === 2) { st.tmdb_key = $("#f-k").value.trim(); st.tmdb_language = $("#f-l").value; }
  };
  const next = async () => {
    collect();
    const err = $("#e");
    if (step === 0 && !/^[A-Za-z0-9_.-]{2,32}$/.test(st.username)) return (err.textContent = t("Identifiant : 2 à 32 caractères, lettres, chiffres, . _ -"));
    if (step === 0 && st.password.length < 10) return (err.textContent = t("Mot de passe : 10 caractères minimum"));
    if (step === 1 && !/^https?:\/\/[^\s/]+/.test(st.public_url)) return (err.textContent = t("Adresse : http:// ou https:// requis"));
    if (step < steps.length - 1) { step++; return render(); }
    $("#next").disabled = true;
    try { await api("/api/setup", { method: "POST", body: st }); boot(); }
    catch (e) { err.textContent = e.message; $("#next").disabled = false; }
  };
  render();
}

/* ---------------------------------------------------------------- vues */
const views = {};
/* Chaque page a son adresse (#page/détail) : Retour, Suivant et le rechargement s'y retrouvent.
   L'historique garde aussi la hauteur de défilement et la page d'où l'on vient. */
let turn = 0;
const live = () => { const n = turn; return () => n === turn; };  // faux si une autre page a été ouverte entre-temps
const here = () => location.hash.slice(1);
history.scrollRestoration = "manual";
function render(path, y = 0) {
  let name = path.split("/")[0];
  if (!views[name] || (name === "admin" && !ME?.user?.is_admin)) { name = path = "catalog"; history.replaceState(history.state, "", `#${path}`); }
  const n = ++turn;
  nav.querySelectorAll("[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === (name === "title" || name === "person" ? "catalog" : name)));
  app.classList.toggle("wide", name === "catalog" || name === "person");
  app.innerHTML = `<p class="muted">${t("Chargement…")}</p>`;
  views[name]().then(() => { if (n === turn) scrollTo(0, y); }).catch((e) => {
    if (n !== turn) return;
    if (e.setup || e.raw === "Non authentifié") boot(); else app.innerHTML = `<p class="err">${esc(e.message)}</p>`;
  });
}
function show(path, state = {}) {
  if (path !== here()) {
    history.replaceState({ ...history.state, y: scrollY }, "");
    history.pushState({ ...state, prev: here() }, "", `#${path}`);
  }
  render(path);
}
addEventListener("popstate", (e) => { if (!nav.hidden) render(here() || "catalog", e.state?.y || 0); });
nav.querySelectorAll("[data-view]").forEach((b) => (b.onclick = () => show(b.dataset.view)));

/* Onglets d'une page : chaque section porte data-tab ; l'adresse (#page/onglet) garde le choix au rechargement. */
const tabBar = (list) => `<nav class="tabs">${list.map(([id, label]) => `<button data-tabgo="${id}">${label}</button>`).join("")}</nav>`;
function bindTabs(page, onTab) {
  const btns = [...app.querySelectorAll("[data-tabgo]")];
  const go = (id) => {
    if (!btns.some((b) => b.dataset.tabgo === id)) id = btns[0].dataset.tabgo;
    btns.forEach((b) => { const on = b.dataset.tabgo === id; b.classList.toggle("active", on); if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
    app.querySelectorAll("[data-tab]").forEach((x) => (x.hidden = x.dataset.tab !== id));
    history.replaceState(history.state, "", `#${page}/${id}`);
    if (onTab) onTab(id);
  };
  btns.forEach((b) => (b.onclick = () => go(b.dataset.tabgo)));
  go(location.hash.slice(1).split("/")[1]);
  showUpdate();
}
/* Mise à jour : "0.3.8" = disponible, "" = à jour, null = inconnu (GitHub injoignable, ou vérification coupée). */
let UPD = {};
const updPill = (k) => (UPD[k] ? `<span class="pill wait">${t("v{v} disponible", { v: esc(UPD[k]) })}</span>` : UPD[k] === "" ? `<span class="pill on">${t("à jour")}</span>` : "");
function showUpdate() {
  app.querySelectorAll("[data-upd]").forEach((el) => (el.innerHTML = updPill(el.dataset.upd)));
  const how = $("#upd-how");
  if (how) how.hidden = ![...app.querySelectorAll("[data-upd]")].some((el) => UPD[el.dataset.upd]);
  const which = UPD.server ? "server" : UPD.agent ? "agent" : "";
  $("#upd").hidden = !which;
  if (which) { $("#upd").textContent = which === "server" ? t("Mise à jour v{v}", { v: UPD.server }) : t("Agent à mettre à jour"); $("#upd").onclick = () => show(which === "server" ? "admin/info" : "account/info"); }
}
const checkUpdate = () => api("/api/update").then((r) => { UPD = r; showUpdate(); }).catch(() => {});
const REPO = "https://github.com/Matt-uSk/potarr";
const infoCard = (versions) => {
  const link = (label, url, text) => `<li><span>${label}</span><a href="${url}" target="_blank" rel="noopener">${text} ↗</a></li>`;
  return `<section class="card" data-tab="info" id="info"><h2>${t("Informations")}</h2><ul class="list">
    ${versions.map(([label, v, k]) => `<li><span>${label}</span><span class="row tight"><span data-upd="${k}">${updPill(k)}</span><span class="ver">v${esc(v || "?")}</span></span></li>`).join("")}
    ${link(t("Nouveautés"), `${REPO}/releases`, "GitHub Releases")}
    ${link(t("Code source"), REPO, "GitHub")}
    ${link(t("Soutenir le projet"), "https://ko-fi.com/mattusk", "Ko-fi")}</ul>
    <div id="upd-how" hidden><p class="small muted">${t("Pour mettre à jour, dans le dossier du docker-compose.yml :")}</p>
      <div class="keybox"><span class="mono">docker compose pull && docker compose up -d</span><button class="sm" data-copy="docker compose pull && docker compose up -d">${t("Copier")}</button></div></div>
    <p class="small muted">${t("potarr est gratuit. S'il te rend service, tu peux offrir un café à son auteur.")}</p></section>`;
};

/* Catalogue */
const PAGE_SIZES = [24, 48, 96, 200, 0];  // 0 = tout
const TILE = { min: 90, max: 300, def: 150 };  // largeur minimale d'une affiche, propre à chaque écran
const tileSize = () => { let n = 0; try { n = +localStorage.getItem("potarr.tile"); } catch { /* stockage indisponible */ } return n >= TILE.min && n <= TILE.max ? n : TILE.def; };
const loadPrefs = () => { try { return JSON.parse(localStorage.getItem("potarr.catalog") || "{}") || {}; } catch { return {}; } };
let lastPage = 1;  // gardée au retour d'une fiche, pas d'une visite à l'autre
const savePrefs = ({ page, ...p }) => { lastPage = page; try { localStorage.setItem("potarr.catalog", JSON.stringify(p)); } catch { /* stockage indisponible */ } };
const norm = (t) => String(t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const addedTs = (it) => (typeof it.added === "number" ? it.added * 1000 : Date.parse(it.added) || 0);
const byTitle = (a, b) => norm(a.title).localeCompare(norm(b.title), LOCALE());
const fmtRating = (r) => Number(r).toLocaleString(LOCALE(), { minimumFractionDigits: 1, maximumFractionDigits: 1 });
// Trois votes à 10/10 ne valent pas dix mille à 8 : une note peu votée est ramenée vers la moyenne.
const score = (it) => (it.rating ? (it.votes * it.rating + 100 * 6.3) / (it.votes + 100) : -1);
const SORTS = {
  added: [N_("Ajoutés récemment"), (a, b) => addedTs(b) - addedTs(a)],
  title: [N_("Titre A → Z"), byTitle],
  title_desc: [N_("Titre Z → A"), (a, b) => byTitle(b, a)],
  rating: [N_("Mieux notés"), (a, b) => score(b) - score(a) || byTitle(a, b)],
  year: [N_("Année, récents d'abord"), (a, b) => (b.year || 0) - (a.year || 0) || byTitle(a, b)],
  year_asc: [N_("Année, anciens d'abord"), (a, b) => (a.year || 9999) - (b.year || 9999) || byTitle(a, b)],
  holders: [N_("Les plus partagés"), (a, b) => b.holders - a.holders || byTitle(a, b)],
  quality: [N_("Meilleure qualité"), (a, b) => b.best - a.best || byTitle(a, b)],
  size: [N_("Taille, plus gros d'abord"), (a, b) => b.size - a.size || byTitle(a, b)],
  size_asc: [N_("Taille, plus petits d'abord"), (a, b) => a.size - b.size || byTitle(a, b)],
};
const QUAL = { "": N_("Toutes qualités"), "2160": "4K", "1080": "1080p", "720": "720p", "sd": N_("Sous 720p") };  // traduits à l'affichage
const tileKey = (it) => `${it.kind}|${it.tmdb_id || ""}|${it.tvdb_id || ""}|${it.tmdb_id || it.tvdb_id ? "" : it.title}`;
const tileImg = (it) => `${it.poster ? `<img src="${esc(it.poster)}" alt="" loading="lazy" decoding="async">` : `<span>${esc(it.title)}</span>`}${it.mine ? `<span class="badge">${t("Chez moi")}</span>` : ""}${it.rating ? `<span class="badge note" title="TMDB">★ ${fmtRating(it.rating)}</span>` : ""}`;
const tileHtml = (it, i) => `
      <button class="tile" data-i="${i}" data-key="${esc(tileKey(it))}">
        <div class="img">${tileImg(it)}</div>
        <div class="t">${esc(it.title)}${it.year ? ` <span class="muted">(${it.year})</span>` : ""}</div>
        <div class="s">${it.kind === "episode" ? tn(it.files, "{n} épisode", "{n} épisodes") : resLabel(it.best) || t("Film")} · ${tn(it.holders, "{n} pote", "{n} potes")}</div>
      </button>`;

views.catalog = async () => {
  const DEFAULTS = { q: "", kind: "", sort: "added", qual: "", member: "", hideMine: false, better: false, ready: false, per: 48, page: 1 };
  const st = Object.assign({}, DEFAULTS, loadPrefs(), { page: lastPage });
  if (!PAGE_SIZES.includes(+st.per)) st.per = 48;
  app.innerHTML = `
    <section id="recent" class="recent" hidden></section>
    <div class="toolbar">
      <input id="q" placeholder="${t("Rechercher un titre ou une année")}" aria-label="${t("Rechercher")}" value="${esc(st.q)}">
      <select id="k" aria-label="${t("Type")}"><option value="">${t("Films et séries")}</option><option value="movie">${t("Films")}</option><option value="episode">${t("Séries")}</option></select>
      <select id="sort" aria-label="${t("Trier")}">${Object.entries(SORTS).map(([k, [l]]) => `<option value="${k}">${t(l)}</option>`).join("")}</select>
      <select id="qual" aria-label="${t("Qualité")}">${Object.entries(QUAL).map(([k, l]) => `<option value="${k}">${t(l)}</option>`).join("")}</select>
      <select id="member" aria-label="${t("Pote")}"><option value="">${t("Tous les potes")}</option></select>
    </div>
    <div class="toolbar filters">
      <label class="check"><input type="checkbox" id="hide"> ${t("Masquer ce que j'ai déjà")}</label>
      <label class="check" title="${t("Ce que j'ai déjà, mais qu'un pote a en meilleure résolution")}"><input type="checkbox" id="better"> ${t("Mieux que ma version")}</label>
      <label class="check"><input type="checkbox" id="ready"> ${t("Prêts à télécharger seulement")}</label>
      <button class="sm ghost" id="reset">${t("Réinitialiser")}</button>
    </div>
    <div class="row between tight pagebar"><p class="muted small" id="count" style="margin:0"></p>
      <div class="viewopts"><label class="sizer small">${t("Taille des affiches")} <input id="size" type="range" min="${TILE.min}" max="${TILE.max}" step="10" value="${tileSize()}"></label>
      <label class="perpage small">${t("Par page")} <select id="per" aria-label="${t("Titres par page")}">${PAGE_SIZES.map((n) => `<option value="${n}">${n || t("Tout")}</option>`).join("")}</select></label></div></div>
    <nav class="pager" id="pager-top" aria-label="Pages"></nav>
    <div class="posters" id="grid"></div>
    <nav class="pager" id="pager" aria-label="Pages"></nav>`;
  app.style.setProperty("--tile", `${tileSize()}px`);
  $("#size").oninput = (e) => { app.style.setProperty("--tile", `${e.target.value}px`); try { localStorage.setItem("potarr.tile", e.target.value); } catch { /* idem */ } };
  $("#k").value = st.kind; $("#sort").value = SORTS[st.sort] ? st.sort : "added"; $("#qual").value = st.qual;
  $("#hide").checked = st.hideMine; $("#better").checked = st.better; $("#ready").checked = st.ready; $("#per").value = String(st.per);
  let all = [], list = [], pending = 0, poll, baseCount = "";
  const pendText = () => (pending ? " · " + t("récupération des affiches et des notes en cours ({n} restantes)", { n: pending }) : "");
  // « Ajoutés récemment » : les derniers titres arrivés, en haut de la page d'accueil
  const renderRecent = () => {
    const box = $("#recent");
    if (!box) return;
    const items = [...all].filter((it) => addedTs(it)).sort((a, b) => addedTs(b) - addedTs(a)).slice(0, 24);
    box.hidden = ME?.user?.show_recent === false || !!st.q || st.page > 1 || !items.length;  // les filtres ne concernent que la grille
    if (box.hidden) return;
    box.innerHTML = `<div class="row between tight"><h2 style="margin:0">${t("Ajoutés récemment")}</h2>
      <button class="sm ghost" id="recent-all">${t("Tout voir")}</button></div>
      <div class="strip">${items.map((it, i) => {
        return `<button class="tile mini" data-r="${i}">
          <div class="img">${it.poster ? `<img src="${esc(it.poster)}" alt="" loading="lazy" decoding="async">` : `<span>${esc(it.title)}</span>`}</div>
          <div class="t">${esc(it.title)}</div><div class="s">${ago(Math.round(addedTs(it) / 1000))}</div></button>`;
      }).join("")}</div>`;
    box.onclick = (e) => {
      const b = e.target.closest("[data-r]");
      if (b) { clearTimeout(poll); openTitle(items[+b.dataset.r]); }
    };
    $("#recent-all").onclick = () => { st.sort = "added"; $("#sort").value = "added"; render(true); $("#grid").scrollIntoView?.({ block: "start" }); };
  };

  const keep = (it) => {
    if (st.kind && it.kind !== st.kind) return false;
    if (st.hideMine && it.mine) return false;
    if (st.better && !it.better) return false;
    if (st.ready && !it.ready) return false;
    if (st.member && !it.members.includes(st.member)) return false;
    if (st.qual === "sd") { if (!it.best || it.best >= 720) return false; }
    else if (st.qual) { const q = +st.qual; if (it.best < q || (q < 2160 && it.best >= (q === 720 ? 1080 : 2160))) return false; }
    if (st.q) { const n = norm(st.q); if (!norm(it.title).includes(n) && !norm(it.alt).includes(n) && String(it.year || "") !== n.trim()) return false; }
    return true;
  };
  const pages = () => (+st.per ? Math.max(1, Math.ceil(list.length / +st.per)) : 1);
  const pagerHtml = () => {
    const n = pages(), c = st.page;
    if (n <= 1) return "";
    const nums = n <= 9 ? Array.from({ length: n }, (_, i) => i + 1)
      : [...new Set([1, 2, c - 2, c - 1, c, c + 1, c + 2, n - 1, n])].filter((x) => x >= 1 && x <= n).sort((a, b) => a - b);
    let out = `<button class="sm" data-page="${c - 1}" ${c <= 1 ? "disabled" : ""} aria-label="${t("Page précédente")}">‹</button>`, prev = 0;
    for (const x of nums) {
      if (x - prev > 1) out += '<span class="muted gap">…</span>';
      out += `<button class="sm${x === c ? " cur" : ""}" data-page="${x}" ${x === c ? 'aria-current="page"' : ""}>${x}</button>`;
      prev = x;
    }
    return out + `<button class="sm" data-page="${c + 1}" ${c >= n ? "disabled" : ""} aria-label="${t("Page suivante")}">›</button>`;
  };
  // filtering = true : retour en page 1 (nouveau tri, filtre, recherche)
  const render = (filtering = false, scroll = false) => {
    list = all.filter(keep).sort(SORTS[st.sort][1]);
    if (filtering) st.page = 1;
    st.page = Math.min(Math.max(1, +st.page || 1), pages());
    savePrefs(st);
    const per = +st.per, from = per ? (st.page - 1) * per : 0, slice = per ? list.slice(from, from + per) : list;
    $("#grid").innerHTML = !all.length ? `<p class="muted">${t("Rien pour l'instant. Le catalogue se remplit quand les agents de tes potes ont envoyé le leur.")}</p>`
      : !list.length ? `<p class="muted">${t("Aucun titre ne correspond à ces filtres.")}</p>`
      : slice.map((it, j) => tileHtml(it, from + j)).join("");
    const range = per && list.length > per ? ` · ${from + 1}–${from + slice.length}` : "";
    baseCount = all.length ? `${tn(list.length, "{n} titre", "{n} titres")}${list.length !== all.length ? " " + t("sur {n}", { n: all.length }) : ""}${range}` : "";
    $("#count").textContent = baseCount + pendText();
    renderRecent();
    $("#pager").innerHTML = $("#pager-top").innerHTML = pagerHtml();
    if (scroll) $("#pager-top").scrollIntoView?.({ block: "nearest" });
  };
  const fetchAll = async () => {
    const r = await api("/api/catalog");
    all = r.items; pending = r.posters_pending || 0;
    const members = [...new Set(all.flatMap((it) => it.members))].sort((a, b) => a.localeCompare(b, LOCALE()));
    $("#member").innerHTML = `<option value="">${t("Tous les potes")}</option>` + members.map((m) => `<option>${esc(m)}</option>`).join("");
    $("#member").value = members.includes(st.member) ? st.member : (st.member = "");
  };
  // Affiches encore en route : on les glisse dans les tuiles déjà affichées, sans tout redessiner.
  const refreshPosters = async () => {
    if (!document.body.contains($("#grid"))) return;
    const r = await api("/api/catalog").catch(() => null);
    if (!r) return;
    pending = r.posters_pending || 0;
    const fresh = new Set(), byKey = new Map(r.items.map((it) => [tileKey(it), it]));
    all.forEach((it) => { const f = byKey.get(tileKey(it)); if (f && (f.poster !== it.poster || f.rating !== it.rating)) { Object.assign(it, { poster: f.poster, title: f.title, year: f.year, rating: f.rating, votes: f.votes, rt: f.rt }); fresh.add(it); } });
    $("#grid").querySelectorAll(".tile").forEach((el) => {
      const it = list[+el.dataset.i];
      if (fresh.has(it)) el.querySelector(".img").innerHTML = tileImg(it);
    });
    $("#count").textContent = baseCount + pendText();
    renderRecent();
    if (pending) poll = setTimeout(refreshPosters, 6000);
    else if (st.sort === "rating") render();  // toutes les notes sont là : on classe pour de bon
  };

  let timer;
  $("#q").oninput = () => { clearTimeout(timer); timer = setTimeout(() => { st.q = $("#q").value.trim(); render(true); }, 150); };
  $("#k").onchange = () => { st.kind = $("#k").value; render(true); };
  $("#sort").onchange = () => { st.sort = $("#sort").value; render(true); };
  $("#qual").onchange = () => { st.qual = $("#qual").value; render(true); };
  $("#member").onchange = () => { st.member = $("#member").value; render(true); };
  // Les deux filtres s'excluent : l'un cache ce que j'ai, l'autre ne montre que ça.
  const either = (a, b, ka, kb) => { $(a).onchange = () => { st[ka] = $(a).checked; if (st[ka]) { st[kb] = false; $(b).checked = false; } render(true); }; };
  either("#hide", "#better", "hideMine", "better"); either("#better", "#hide", "better", "hideMine");
  $("#ready").onchange = () => { st.ready = $("#ready").checked; render(true); };
  $("#per").onchange = () => { st.per = +$("#per").value; render(true); };
  $("#reset").onclick = () => { Object.assign(st, DEFAULTS, { per: st.per }); savePrefs(st); views.catalog(); };
  const goto = (e) => { const b = e.target.closest("[data-page]"); if (b && !b.disabled) { st.page = +b.dataset.page; render(false, true); } };
  $("#pager").onclick = goto; $("#pager-top").onclick = goto;
  $("#grid").onclick = (e) => { const el = e.target.closest(".tile"); if (el) { clearTimeout(poll); openTitle(list[+el.dataset.i]); } };

  await fetchAll();
  render();
  if (pending) poll = setTimeout(refreshPosters, 6000);
};

const offPill = (rels) => { const seen = Math.max(...rels.map((r) => r.seen_at || 0)); return `<span class="pill off">${t("hors ligne")}${seen ? " · " + t("vu {when}", { when: ago(seen) }) : ""}</span>`; };
const grabBtn = (r, d) => !d.can_grab || r.mine ? "" : `<button class="sm ${d.kind === "movie" && r.online && r.ready ? "primary" : ""}" data-grab="${esc(r.info_hash || "")}" ${r.online && r.ready ? "" : "disabled"}>${t("Télécharger cette release chez les potes")}</button>`;
/* Filtres d'une fiche : ce que j'ai en commun avec les potes, ce que je n'ai pas… et chez qui. */
const REL_VIEWS = [
  ["all", N_("Tout"), () => true],
  ["common", N_("En commun"), (r, c) => c.who(r).size > 1 && (c.mine(r) || !c.any)],
  ["absent", N_("Pas chez moi"), (r, c) => !c.mine(r) && c.any],
  ["missing", N_("Épisodes qui me manquent"), (r, c) => c.any && r.episodes.some((e) => !c.have(r.season).has(e))],
  ["better", N_("Mieux que ma version"), (r) => r.better && !r.mine],
  ["only", N_("Seulement chez moi"), (r, c) => c.mine(r) && c.who(r).size === 1],
];
function bindRelFilter(d, have) {
  // En préparation chez l'un, prête chez l'autre : deux lignes, mais c'est la même release (nom et taille).
  const key = (r) => `${r.release_name.toLowerCase()}|${r.size}`, same = new Map();
  d.releases.forEach((r) => { const s = same.get(key(r)) || { who: new Set(), mine: false }; r.holders.forEach((h) => s.who.add(h)); s.mine = s.mine || r.mine; same.set(key(r), s); });
  const box = $("#rel-filter"), c = { any: d.releases.some((r) => r.mine), have, who: (r) => same.get(key(r)).who, mine: (r) => same.get(key(r)).mine };
  const names = [...new Set(d.releases.flatMap((r) => r.holders))].sort((a, b) => a.localeCompare(b));
  if (d.releases.length < 2 || names.length < 2) return;  // rien à trier
  let view = "all", who = "";
  const at = (r) => !who || r.holders.includes(who);
  const paint = () => {
    const views = REL_VIEWS.map(([id, label, test]) => [id, label, d.releases.filter((r) => at(r) && test(r, c)).length]).filter(([id, , n]) => n || id === "all" || id === view);
    box.innerHTML = `${views.map(([id, label, n]) => `<button class="chip" data-view-rel="${id}" aria-pressed="${id === view}">${t(label)} <span>${n}</span></button>`).join("")}
      <select id="rel-who" aria-label="${t("Membre")}"><option value="">${t("Tous les membres")}</option>${names.map((x) => `<option value="${esc(x)}" ${x === who ? "selected" : ""}>${t("chez {who}", { who: esc(x) })}</option>`).join("")}</select>`;
    const test = REL_VIEWS.find(([id]) => id === view)[2], on = view !== "all" || !!who;
    let shown = 0;
    // On masque les lignes sans les redessiner : une demande en cours garde son état.
    app.querySelectorAll("[data-rel]").forEach((li) => { const r = d.releases[+li.dataset.rel]; li.hidden = !(at(r) && test(r, c)); shown += !li.hidden; });
    app.querySelectorAll("details.season").forEach((s) => { s.hidden = !s.querySelector("[data-rel]:not([hidden])"); if (on && !s.hidden) s.open = true; });
    $("#rel-none").hidden = shown > 0;
  };
  box.hidden = false;
  box.onclick = (e) => { const b = e.target.closest("[data-view-rel]"); if (b) { view = b.dataset.viewRel; paint(); box.querySelector(`[data-view-rel="${view}"]`).focus(); } };
  box.onchange = (e) => { who = e.target.value; paint(); $("#rel-who").focus(); };
  paint();
}
const relRow = (r, d) => { const kind = d.kind; return `
  <li data-rel="${d.releases.indexOf(r)}"><div style="flex:1;min-width:14rem">
      <div class="rel">${kind === "episode" ? `<b>${r.pack ? `Pack S${String(r.season).padStart(2, "0")}` : epLabel(r.season, r.episodes)}</b> · ` : ""}${esc(r.release_name)}</div>
      <div class="meta">${esc(r.quality || "")} · ${fmtSize(r.size)} · ${esc(r.languages.join(", ") || t("langue ?"))} · ${t("chez {who}", { who: esc(r.holders.join(", ")) })}</div>
      <div class="small" data-grab-msg="${esc(r.info_hash || "")}"></div>
    </div>
    <div class="row tight">${r.better && !r.mine ? `<span class="pill on">${t("mieux que la tienne")}</span>` : ""}${r.mine ? `<span class="pill">${t("tu l'as")}</span>` : !r.online ? offPill([r]) : r.ready ? `<span class="pill on">${t("prêt")}${r.seeders ? " · " + t("{n} en seed", { n: r.seeders }) : ""}</span>` : `<span class="pill wait">${t("en préparation")}</span>`}${grabBtn(r, d)}</div></li>`; };
const reqState = (r) => r.state === "done" ? `<span class="ok">${esc(tm(r.detail) || t("fait"))}</span>` : r.state === "failed" ? `<span class="err">${esc(tm(r.detail) || t("échec"))}</span>` : `<span class="muted">${t("envoyé à ton agent…")}</span>`;

/* Un acteur : ce que les potes partagent avec lui, le reste sur TMDB. */
/* Bouton « ← » : un vrai retour quand on vient de là, pour retrouver sa place dans la page. */
function bindBack(from) {
  $("#back").onclick = () => { if ((history.state?.prev || "catalog").split("/")[0] === from && history.state?.prev !== undefined) history.back(); else show("catalog"); };
}
views.person = async () => {
  const ok = live(), p = await api(`/api/person/${+here().split("/")[1] || 0}`), from = history.state?.label;
  if (!ok()) return;
  app.innerHTML = `<button class="ghost sm" id="back">← ${from ? esc(from) : t("Catalogue")}</button>
    <section class="who"><span class="face">${p.photo ? `<img src="${esc(p.photo)}" alt="">` : esc(p.name.slice(0, 1))}</span>
      <div><h1>${esc(p.name)}</h1><p class="muted">${tn(p.titles.length, "{n} titre chez les potes", "{n} titres chez les potes")}</p>
      <a class="linkbtn" href="https://www.themoviedb.org/person/${p.id}" target="_blank" rel="noopener noreferrer">${t("Toute sa filmographie sur TMDB")} ↗</a></div></section>
    <div class="posters" id="pgrid">${p.titles.map((x, i) => `<button class="tile" data-i="${i}"><div class="img">${tileImg(x)}</div>
      <div class="t">${esc(x.title)}${x.year ? ` <span class="muted">(${x.year})</span>` : ""}</div><div class="s">${esc(x.role || "")}</div></button>`).join("")}</div>`;
  app.style.setProperty("--tile", `${tileSize()}px`);
  bindBack("title");
  $("#pgrid").onclick = (e) => { const b = e.target.closest(".tile"); if (b) openTitle(p.titles[+b.dataset.i]); };
};
/* « Se connecter avec le serveur » depuis l'agent : #connect/<demande>. Le code ne part que vers l'adresse de l'agent. */
views.connect = async () => {
  const id = here().split("/")[1] || "";
  app.innerHTML = `<section class="card narrow"><h1>${t("Connexion à ton agent")}</h1><p class="muted" id="cx">${t("Un instant…")}</p></section>`;
  history.replaceState(null, "", "#catalog"); // une demande ne sert qu'une fois : ni Retour ni rechargement ne doivent la rejouer
  try { location.assign((await api(`/api/connect/${encodeURIComponent(id)}`, { method: "POST" })).url); }
  catch (e) { if (e.raw === "Non authentifié") throw e; $("#cx").className = "err"; $("#cx").textContent = e.message; }
};
/* Adresse d'une fiche : #title/movie/tmdb/603 */
function openTitle(it) {
  if (it.tmdb_id || it.tvdb_id) show(`title/${it.kind}/${it.tmdb_id ? "tmdb" : "tvdb"}/${it.tmdb_id || it.tvdb_id}`);
  else { app.insertAdjacentHTML("afterbegin", `<p class="err">${t("Ce titre n'a pas d'identifiant TMDB ou TVDB : pas de fiche.")}</p>`); scrollTo(0, 0); }
}
views.title = async () => {
  const [, kind, src, id] = here().split("/"), ok = live();
  const p = new URLSearchParams({ kind, [src === "tvdb" ? "tvdb_id" : "tmdb_id"]: id });
  const d = await api(`/api/title?${p}`);
  if (!ok()) return;
  const series = d.kind === "episode";
  const target = series ? "Sonarr" : "Radarr";
  let body;
  // Séries : ce que les potes ont et que je n'ai pas, épisode par épisode (peu importe la release).
  const mineIn = (n) => new Set((d.my_episodes || {})[String(n)] || []);
  const missing = new Map();
  const owned = series ? d.releases.some((r) => r.mine) : false;
  if (series) {
    d.releases.forEach((r) => { const n = r.season ?? -1, have = mineIn(n); r.episodes.forEach((e) => { if (!have.has(e)) { if (!missing.has(n)) missing.set(n, new Set()); missing.get(n).add(e); } }); });
    const seasons = new Map();
    d.releases.forEach((r) => { const k = r.season ?? -1; if (!seasons.has(k)) seasons.set(k, []); seasons.get(k).push(r); });
    const order = [...seasons.keys()].sort((x, y) => x - y);
    body = order.map((n) => {
      const rels = seasons.get(n).sort((x, y) => (y.pack - x.pack) || ((x.episodes[0] || 0) - (y.episodes[0] || 0)));
      const eps = new Set(rels.flatMap((r) => r.episodes));
      const ready = rels.filter((r) => r.ready).length, mine = rels.every((r) => r.mine) || (mineIn(n).size > 0 && !missing.has(n));
      const who = [...new Set(rels.flatMap((r) => r.holders))];
      return `<details class="season" data-season="${n}">
        <summary><span class="chev" aria-hidden="true"></span>
          <span class="sname">${n < 0 ? t("Saison inconnue") : n === 0 ? t("Spéciaux") : t("Saison {n}", { n })}</span>
          <span class="meta">${tn(eps.size, "{n} épisode", "{n} épisodes")} · ${t("{a}/{b} prêts", { a: ready, b: rels.length })} · ${t("chez {who}", { who: esc(who.join(", ")) })}</span>
          ${!mine && !rels.some((r) => r.online && !r.mine) ? offPill(rels.filter((r) => !r.mine)) : ""}
          ${mine ? `<span class="pill">${t("tu l'as")}</span>` : d.can_request && n >= 0 ? `<button class="sm" data-season-req="${n}">${mineIn(n).size ? t("Compléter") : t("Ajouter à {app}", { app: target })}</button>` : ""}
        </summary>
        <ul class="list">${rels.map((r) => relRow(r, d)).join("")}</ul>
      </details>`;
    }).join("");
  } else {
    body = `<ul class="list">${d.releases.map((r) => relRow(r, d)).join("")}</ul>`;
  }
  const lacking = [...missing.values()].reduce((a, x) => a + x.size, 0), lackSeasons = [...missing.keys()].filter((n) => n >= 0);
  const allMine = series ? owned && !lacking : d.releases.some((r) => r.mine);
  // Film qu'un pote peut envoyer tout de suite : le bouton de sa release passe devant.
  const direct = d.can_grab && d.releases.some((r) => !r.mine && r.online && r.ready);
  const mainButton = allMine ? `<span class="pill">${t("déjà chez toi")}</span>`
    : owned ? `<span class="pill">${t("déjà chez toi, en partie")}</span>${lackSeasons.length ? `<button class="primary" id="req-all">${tn(lacking, "Chercher l'épisode manquant", "Chercher les {n} épisodes manquants")}</button>` : ""}`
    : !series && direct ? `<button id="req-all">${t("Laisser {app} choisir", { app: target })}</button>`
    : `<button class="primary" id="req-all">${series ? t("Ajouter toute la série à {app}", { app: target }) : t("Ajouter à {app}", { app: target })}</button>`;
  const offline = !allMine && d.releases.length && !d.releases.some((r) => r.online && !r.mine);
  const ext = (url, label, id = "") => `<a class="linkbtn" ${id} href="${esc(url)}" target="_blank" rel="noopener noreferrer">${label} ↗</a>`;
  const path = `${series ? "tv" : "movie"}/${d.tmdb_id}`;
  const links = [
    d.tmdb_id ? `<button class="linkbtn" id="trailer" aria-expanded="false" hidden>▶ ${t("Bande-annonce")}</button>` : "",
    d.tmdb_id ? ext(`https://www.themoviedb.org/${path}`, "TMDB") : d.tvdb_id ? ext(`https://thetvdb.com/dereferrer/series/${d.tvdb_id}`, "TVDB") : "",
    d.tmdb_id && d.seerr_url ? ext(`${d.seerr_url}/${path}`, "Seerr") : "",
  ].join("");
  app.innerHTML = `
    <button class="ghost sm" id="back">← ${t("Catalogue")}</button>
    <section class="detail" style="margin-top:1rem">
      <div class="img" style="${d.poster ? `background-image:url('${esc(d.poster)}')` : ""}" role="img" aria-label="${t("Affiche")}"></div>
      <div>
        <h1>${esc(d.title)}${d.year ? ` <span class="muted">(${d.year})</span>` : ""}</h1>
        ${d.rating || d.rt ? `<p class="notes">${d.rating ? `<span title="${tn(d.votes, "{n} vote", "{n} votes", { n: d.votes.toLocaleString(LOCALE()) })}"><b>★ ${fmtRating(d.rating)}</b> TMDB</span>` : ""}${d.rt ? `<span><b>🍅 ${d.rt} %</b> Rotten Tomatoes</span>` : ""}</p>` : ""}
        <p class="muted">${esc(d.overview || t("Pas de synopsis."))}</p>
        <div class="row tight" style="margin-bottom:1rem">
          ${d.can_request ? mainButton
            : `<span class="small muted">${t("Installe l'agent pour ajouter directement à {app}.", { app: target })}</span>`}
          ${d.arr_url ? `<a class="linkbtn" id="open-arr" href="${esc(d.arr_url)}" target="_blank" rel="noopener noreferrer">${t("Ouvrir dans {app}", { app: target })} ↗</a>` : ""}
          <span class="small" id="req-msg"></span>
        </div>
        ${offline ? `<p class="small muted">${t("Personne en ligne n'a ce titre pour l'instant : {app} prendra une release ailleurs s'il en trouve une.", { app: target })}</p>` : ""}
        <div class="row tight links" style="margin-bottom:1rem">${links}</div>
        <div id="player" hidden></div>
        <section class="card">
          <h2>${series ? t("Saisons disponibles") : t("Releases disponibles")}</h2>
          <div class="chips" id="rel-filter" hidden></div>
          ${body}
          <p class="small muted" id="rel-none" hidden>${t("Rien ne correspond à ces filtres.")}</p>
          ${!d.can_request || allMine ? "" : !d.can_grab ? `<p class="small warn" style="margin-top:.75rem">${t("Mets ton agent à jour (0.6.0 ou plus) pour choisir une release")}</p>`
            : direct ? `<p class="small muted" style="margin-top:.75rem">${series ? t("Le téléchargement chez les potes prend exactement cette version. « Ajouter » laisse {app} choisir selon ton profil, sur tous tes trackers.", { app: target }) : t("Le téléchargement chez les potes prend exactement cette version. « Laisser {app} choisir » suit ton profil, sur tous tes trackers.", { app: target })}</p>` : ""}
        </section>
        <section id="cast" hidden></section>
      </div>
    </section>`;
  bindBack("catalog");
  bindRelFilter(d, (n) => mineIn(n ?? -1));
  const tr = $("#trailer");
  if (tr) api(`/api/trailer?${p}`).then((r) => {
    if (!r.youtube || !ok()) return;
    const id = encodeURIComponent(r.youtube), box = $("#player");
    tr.hidden = false;
    // Rien n'est chargé chez YouTube avant le clic ; refermer retire le lecteur, donc coupe le son.
    tr.onclick = () => {
      const open = box.hidden;
      box.hidden = !open; tr.setAttribute("aria-expanded", String(open));
      box.innerHTML = open ? `<iframe src="https://www.youtube-nocookie.com/embed/${id}?autoplay=1&rel=0" title="${t("Bande-annonce")}" allow="autoplay; encrypted-media; fullscreen; picture-in-picture" allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe>
        <p class="small"><a href="https://www.youtube.com/watch?v=${id}" target="_blank" rel="noopener noreferrer">${t("Ouvrir sur YouTube")} ↗</a></p>` : "";
    };
  }).catch(() => {});
  api(`/api/cast?${p}`).then((r) => {
    const box = $("#cast");
    if (!ok() || !box || !r.cast.length) return;
    box.hidden = false;
    box.innerHTML = `<h2>${t("Casting")}</h2><div class="strip cast">${r.cast.map((c) => `<button class="person" data-person="${c.id}">
      <span class="face">${c.photo ? `<img src="${esc(c.photo)}" alt="" loading="lazy" decoding="async">` : esc(c.name.slice(0, 1))}</span>
      <span class="t">${esc(c.name)}</span><span class="s">${esc(c.role)}</span>${c.others ? `<span class="s more">${tn(c.others, "{n} autre titre ici", "{n} autres titres ici")}</span>` : ""}</button>`).join("")}</div>`;
    box.onclick = (e) => { const b = e.target.closest("[data-person]"); if (b) show(`person/${b.dataset.person}`, { label: d.title }); };
  }).catch(() => {});
  let poll;
  const pending = (r) => ["queued", "taken"].includes(r.state);
  // La demande la plus récente de chaque sorte : le titre en haut, chaque release sur sa ligne.
  const paintReqs = (reqs) => {
    const last = new Map();
    reqs.forEach((r) => { const k = r.info_hash || ""; if (!last.has(k)) last.set(k, r); });
    last.forEach((r, k) => {
      const el = k ? [...app.querySelectorAll("[data-grab-msg]")].find((x) => x.dataset.grabMsg === k) : $("#req-msg");
      if (el) el.innerHTML = reqState(r);
      const b = k && app.querySelector(`[data-grab="${k}"]`);
      if (b && pending(r)) b.disabled = true;
      if (b && r.state === "failed") { b.disabled = false; b.textContent = t("Réessayer"); }
    });
    return [...last.values()].some(pending);
  };
  const watch = (tries = 0) => {
    clearTimeout(poll);
    poll = setTimeout(async () => {
      if (!ok()) return;
      const n = await api(`/api/title?${p}`).catch(() => null);
      if (!ok()) return;
      if ((!n || paintReqs(n.requests)) && tries < 120) watch(tries + 1);
    }, 3000);
  };
  const post = async (body, btn, el) => {
    btn.disabled = true;
    try {
      await api("/api/requests", { method: "POST", body: { kind: d.kind, tmdb_id: d.tmdb_id, tvdb_id: d.tvdb_id, ...body } });
      el.innerHTML = `<span class="muted">${t("envoyé à ton agent…")}</span>`;
      btn.textContent = t("Envoyé");
      watch();
    } catch (e) { el.innerHTML = `<span class="err">${esc(e.message)}</span>`; btn.disabled = false; }
  };
  const send = (seasons, btn) => post({ seasons }, btn, $("#req-msg"));
  app.querySelectorAll("[data-grab]").forEach((b) => (b.onclick = () => post({ info_hash: b.dataset.grab }, b, b.closest("li").querySelector("[data-grab-msg]"))));
  if ($("#req-all")) $("#req-all").onclick = (e) => send(owned ? lackSeasons : null, e.currentTarget);
  app.querySelectorAll("[data-season-req]").forEach((b) => (b.onclick = (e) => { e.preventDefault(); e.stopPropagation(); send([+b.dataset.seasonReq], b); }));
  if (paintReqs(d.requests)) watch();
};

/* Mon compte */
/* Date et heure locales, avec l'âge en infobulle. */
const when = (ts) => `<span title="${esc(ago(ts))}">${new Date(ts * 1000).toLocaleString(document.documentElement.lang || undefined, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</span>`;
const pageNav = (d) => d.pages < 2 ? "" : `<div class="row tight" style="margin-top:1rem"><button class="sm" data-page="${d.page - 1}" ${d.page < 2 ? "disabled" : ""}>←</button><span class="small muted">${t("Page {a} sur {b}", { a: d.page, b: d.pages })}</span><button class="sm" data-page="${d.page + 1}" ${d.page >= d.pages ? "disabled" : ""}>→</button></div>`;
const options = (list, sel) => list.map(([v, l]) => `<option value="${v}" ${v === sel ? "selected" : ""}>${l}</option>`).join("");
const span = (s) => s < 60 ? t("{n} s", { n: Math.max(1, s) }) : s < 3600 ? t("{n} min", { n: Math.round(s / 60) }) : t("{h} h {m}", { h: Math.floor(s / 3600), m: String(Math.floor((s % 3600) / 60)).padStart(2, "0") });
const TRANSFER = { done: ["on", N_("terminé")], active: ["wait", N_("en cours")], stopped: ["off", N_("arrêté")], silent: ["off", N_("sans nouvelles")] };
const ASKED = { done: ["on", N_("fait")], failed: ["off", N_("échec")], queued: ["wait", N_("en attente")], taken: ["wait", N_("en cours")] };
const statePill = ([cls, label], extra = "") => `<span class="pill ${cls}">${t(label)}${extra}</span>`;
const activityRow = {
  transfers: (x) => {
    const from = x.from.map((s) => `<b>${esc(s.who)}</b>${s.sent && x.from.length > 1 ? ` (${s.shared ? "≈ " : ""}${fmtSize(s.sent)})` : ""}`).join(", ");
    return [from ? t("{who} l'a pris chez {from}", { who: `<b>${esc(x.who)}</b>`, from }) : t("pris par {who}", { who: `<b>${esc(x.who)}</b>` }), fmtSize(x.size), when(x.started_at),
      x.finished_at && x.speed ? span(x.finished_at - x.started_at) + ` · ${fmtSize(x.speed)}/s` : ""];
  },
  requests: (x) => [x.release ? t("release choisie par {who}", { who: `<b>${esc(x.who)}</b>` }) : t("ajout demandé par {who}", { who: `<b>${esc(x.who)}</b>` }), when(x.at), esc(tm(x.detail) || "")],
  seeds: (x) => [x.asker ? t("{who} le prépare pour {asker}", { who: `<b>${esc(x.who)}</b>`, asker: `<b>${esc(x.asker)}</b>` }) : `<b>${esc(x.who)}</b>`, when(x.at), esc(tm(x.detail) || "")],
};
/* Vue d'ensemble : les chiffres du groupe et le classement. Qui a pris quoi n'y figure jamais. */
const num = (n) => n.toLocaleString(I18N.lang || "fr");
const RANKS = { size: [N_("Par taille"), (m) => fmtSize(m.size)], films: [N_("Par films"), (m) => num(m.films)], episodes: [N_("Par épisodes"), (m) => num(m.episodes)] };
async function overview(box, by) {
  const ok = live(), d = await api("/api/stats");
  if (!ok()) return;
  const tile = (value, label, note = "") => `<div class="figure"><b>${value}</b><span>${label}</span>${note ? `<small class="muted">${note}</small>` : ""}</div>`;
  const online = d.members.filter((m) => m.online).length, l = d.library;
  const paint = () => {
    const list = [...d.members].sort((a, b) => b[by] - a[by] || a.who.localeCompare(b.who)), top = Math.max(1, ...list.map((m) => m[by]));
    $("#rank").innerHTML = list.length ? list.map((m, i) => `<li class="${m.me ? "me" : ""}"><span class="pos">${m[by] ? ["🥇", "🥈", "🥉"][i] || i + 1 : "–"}</span>
      <div><div class="row between tight"><b>${esc(m.who)}</b><span>${RANKS[by][1](m)}</span></div><div class="gauge"><i></i></div>
        <div class="small muted">${t("{films} films · {episodes} épisodes · {size}", { films: num(m.films), episodes: num(m.episodes), size: fmtSize(m.size) })}</div></div></li>`).join("")
      : `<li class="muted">${t("Rien pour l'instant.")}</li>`;
    list.forEach((m, i) => { const bar = $("#rank").children[i].querySelector("i"); if (bar) bar.style.width = `${(100 * m[by]) / top}%`; });  // la CSP refuse style="" dans le HTML
  };
  box.innerHTML = `<section class="card"><h2>${t("Catalogue commun")}</h2><div class="figures">
      ${tile(num(l.films), t("Films"))}${tile(num(l.series), t("Séries"))}${tile(num(l.episodes), t("Épisodes"))}${tile(fmtSize(l.size), t("Taille"), t("chaque release comptée une fois"))}</div></section>
    <section class="card"><h2>${t("Activité")}</h2><div class="figures">
      ${tile(`${online} / ${d.members.length}`, t("Agents en ligne"))}${tile(num(d.tracker.swarms), t("Torrents actifs"), t("sur {n} enregistrés", { n: num(d.tracker.torrents) }))}${tile(num(d.tracker.downloads), t("Téléchargements en cours"))}
      ${tile(fmtSize(d.exchanged.size), t("Échangés en {n} jours", { n: d.keep_days }), t("téléchargements terminés : {n}", { n: num(d.exchanged.done) }))}</div></section>
    <section class="card"><div class="row between tight"><h2 style="margin:0">${t("Qui partage le plus ?")}</h2><select id="rank-by" class="auto" aria-label="${t("Classement")}">${options(Object.entries(RANKS).map(([k, [label]]) => [k, t(label)]), by)}</select></div><ol class="rank" id="rank"></ol></section>`;
  $("#rank-by").onchange = (e) => { by = e.target.value; paint(); };
  paint();
}
/* Ancienne adresse de la page, dans les favoris ou l'historique du navigateur. */
views.activity = async () => { const path = `stats/${here().split("/")[1] || "transfers"}`; history.replaceState(history.state, "", `#${path}`); render(path); };
views.stats = async () => {
  let tab = "transfers", page = 1, state = "", mine = "", turn = 0;
  app.innerHTML = `<h1>${t("Stats")}</h1>
    ${tabBar([["overview", t("Vue d'ensemble")], ["transfers", t("Transferts")], ["requests", t("Demandes")], ["seeds", t("Seeds")]])}
    <div data-tab="overview" id="overview"><p class="muted">${t("Chargement…")}</p></div>
    <section class="card" id="act"><p class="small muted" id="act-help"></p>
      <div class="row tight filters"><select id="act-state" aria-label="${t("État")}">${options([["", t("Tous les états")], ["active", t("En cours")], ["done", t("Terminés")], ["failed", t("Interrompus ou en échec")]], "")}</select>
      ${ME.user.is_admin ? `<select id="act-mine" aria-label="${t("Membres")}">${options([["", t("Tout le monde")], ["1", t("Seulement moi")]], "")}</select>` : ""}
      <button class="sm ghost" id="act-again">${t("Actualiser")}</button></div>
      <div id="act-list"></div></section>`;
  const HELP = { transfers: t("Les fichiers échangés entre membres, d'après leurs qBittorrent. Un transfert en cours se met à jour environ toutes les 30 minutes."),
    requests: t("Ce qui a été demandé depuis les fiches du catalogue."), seeds: t("Les agents réveillés pour envoyer un fichier à quelqu'un.") };
  const load = async () => {
    const n = ++turn, d = await api(`/api/activity/${tab}?${new URLSearchParams({ page, state, mine })}`);
    if (n !== turn || !$("#act-list")) return;  // une réponse plus récente est déjà affichée
    $("#act-help").textContent = `${HELP[tab]} ${t("Gardé {n} jours.", { n: d.keep_days })}${ME.user.is_admin ? "" : " " + t("Tu ne vois que tes propres échanges.")}`;
    $("#act-list").innerHTML = d.items.length ? `<ul class="list">${d.items.map((x) => {
      const title = tab === "requests" ? `${x.name}${x.year ? ` (${x.year})` : ""}${x.seasons ? " · " + x.seasons.map((s) => epLabel(s)).join(", ") : ""}` : x.name;
      return `<li><div style="flex:1;min-width:14rem"><div class="rel">${esc(title)}</div><div class="meta">${activityRow[tab](x).filter(Boolean).join(" · ")}</div></div>
        ${tab === "transfers" ? statePill(TRANSFER[x.state], x.state === "done" ? "" : ` · ${Math.floor(x.progress * 100)} %`) : statePill(ASKED[x.state] || ["", x.state])}</li>`;
    }).join("")}</ul>${pageNav(d)}` : `<p class="muted">${t("Rien pour l'instant.")}</p>`;
    app.querySelectorAll("[data-page]").forEach((b) => (b.onclick = () => { page = +b.dataset.page; go(); }));
  };
  const go = () => load().catch((e) => { if ($("#act-list")) $("#act-list").innerHTML = `<p class="err">${esc(e.message)}</p>`; });
  $("#act-state").onchange = (e) => { state = e.target.value; page = 1; go(); };
  if ($("#act-mine")) $("#act-mine").onchange = (e) => { mine = e.target.value; page = 1; go(); };
  $("#act-again").onclick = go;
  bindTabs("stats", (id) => {
    $("#act").hidden = id === "overview";
    if (id === "overview") return overview($("#overview"), "size").catch((e) => { if ($("#overview")) $("#overview").innerHTML = `<p class="err">${esc(e.message)}</p>`; });
    tab = id; page = 1; go();
  });
};
/* Port de qBittorrent vu d'Internet : même texte sur le serveur et sur l'agent. */
const PORT_WHY = {
  testing: N_("Test en cours, une à trois minutes."), waiting: N_("En attente du prochain contact de l'agent."),
  no_friend: N_("Tu es sur le même réseau que le serveur : c'est l'agent d'un pote qui doit faire le test. Aucun n'est en ligne en version 0.11.0 ou plus pour l'instant."),
  no_port: N_("L'agent n'a pas pu lire le port dans qBittorrent."), no_wan: N_("L'IP publique du serveur est inconnue : voir Administration → Réglages."),
  proxy: N_("Impossible à tester : TRUSTED_PROXIES n'est pas réglé sur le serveur."), no_route: N_("Le serveur n'a pas pu essayer cette adresse."),
};
const portPill = (p) => `<span class="pill ${p.state === "open" ? "on" : p.state === "closed" ? "off" : ""}">${p.state === "open" ? t("port ouvert") : p.state === "closed" ? t("port fermé") : t("port non testé")}</span>`;
const portWhy = (p) => p.state === "open" ? t("Tes potes peuvent joindre ton qBittorrent.")
  : p.state === "closed" ? t("Tes potes n'arrivent pas à joindre ton qBittorrent sur le port {n}. Ouvre ta box et redirige ce port (TCP et UDP) vers la machine de qBittorrent. S'il passe par un VPN, il faut que le VPN permette la redirection de port. Nouveau test toutes les 10 minutes.", { n: p.port })
  : t(PORT_WHY[p.reason] || PORT_WHY.waiting);
const EVENT_LABELS = [["offline", N_("Mon agent est hors ligne depuis plus d'une heure")], ["folder", N_("Un dossier de Radarr ou Sonarr n'est plus visible")], ["port", N_("Le port de mon qBittorrent est fermé")], ["done", N_("Un téléchargement chez un pote est terminé")]];
const notifyCard = (n, admin) => `<section class="card" data-tab="notify" id="notify"><div class="row between tight"><h2 style="margin:0">${t("Notifications")}</h2><span class="pill ${n.on ? "on" : ""}">${n.on ? t("actives") : t("inactives")}</span></div>
  <p class="small muted" style="margin-top:.5rem">${t("potarr envoie un message à l'adresse de ton choix, une fois quand un problème arrive et une fois quand il est réglé.")}</p>
  <label>${t("Adresse du webhook")}<input id="n-url" type="password" autocomplete="off" placeholder="${n.on ? esc(t("enregistrée ({host}), laisser vide pour la garder", { host: n.host })) : "https://"}"></label>
  <label>${t("Service")}<select id="n-kind"><option value="discord">Discord</option><option value="ntfy">ntfy</option><option value="json">${t("Autre (JSON)")}</option></select></label>
  <details class="small"><summary>${t("Où trouver cette adresse ?")}</summary>
    <p><b>Discord</b> : ${t("Paramètres du salon → Intégrations → Webhooks → Nouveau webhook → Copier l'URL.")}</p>
    <p><b>ntfy</b> : ${t("L'adresse de ton sujet, par exemple https://ntfy.sh/un-nom-difficile-a-deviner.")}</p>
    <p><b>${t("Autre (JSON)")}</b> : ${t("Toute adresse qui accepte un POST en JSON. Elle reçoit event, title, message, user et server.")}</p>
    ${admin ? "" : `<p class="muted">${t("L'adresse doit être joignable depuis Internet : une adresse locale est refusée.")}</p>`}</details>
  <p style="margin-bottom:.3rem"><b>${t("Me prévenir quand…")}</b></p>
  ${EVENT_LABELS.map(([k, l]) => `<label class="check"><input type="checkbox" data-ev="${k}" ${n.events.includes(k) ? "checked" : ""}> ${t(l)}</label>`).join("")}
  ${n.error ? `<p class="small err">${t("Dernier envoi échoué :")} ${esc(tm(n.error))}</p>` : ""}
  <div class="row tight" style="margin-top:.75rem"><button class="primary" id="n-save">${n.on ? t("Enregistrer") : t("Tester et activer")}</button>
    ${n.on ? `<button class="sm" id="n-test">${t("Envoyer un essai")}</button><button class="sm danger" id="n-off">${t("Désactiver")}</button>` : ""}</div>
  <p class="small" id="n-res" aria-live="polite"></p></section>`;
let notifyFlash = "";  // survit au réaffichage de la page
function bindNotify(n) {
  const say = (cls, text) => { $("#n-res").className = `small ${cls}`; $("#n-res").textContent = text; };
  const call = async (path, body, then) => {
    say("muted", t("Envoi…"));
    try { then(await api(path, { method: "POST", body })); } catch (e) { say("err", e.message); }
  };
  if (notifyFlash) { say("ok", notifyFlash); notifyFlash = ""; }
  if (n.kind) $("#n-kind").value = n.kind;
  $("#n-url").oninput = () => { const h = $("#n-url").value; $("#n-kind").value = /^https:\/\/([a-z]+\.)?discord(app)?\.com\//.test(h) ? "discord" : /^https?:\/\/[^/]*ntfy/.test(h) ? "ntfy" : "json"; };
  $("#n-save").onclick = () => call("/api/account/notify", { url: $("#n-url").value.trim(), kind: $("#n-kind").value, events: [...app.querySelectorAll("[data-ev]:checked")].map((x) => x.dataset.ev) },
    (r) => { notifyFlash = r.tested ? t("Enregistré. Un message d'essai est parti : vérifie qu'il est bien arrivé.") : t("Enregistré"); show("account/notify"); });
  if (n.on) {
    $("#n-test").onclick = () => call("/api/account/notify/test", {}, () => say("ok", t("Message envoyé.")));
    $("#n-off").onclick = () => call("/api/account/notify", { off: true }, () => show("account/notify"));
  }
}
views.account = async () => {
  const ok = live(), a = await api("/api/account");
  if (!ok()) return;
  const s = a.agent.status || {};
  const svc = (n, label) => {
    const v = (s.services || {})[n];
    if (v === undefined) return "";
    return `<li><span>${label}</span><span class="pill ${v ? "on" : "off"}">${v ? t("joignable") : t("injoignable")}</span></li>`;
  };
  const fresh = a.agent.online;
  app.innerHTML = `
    <h1>${esc(a.username)}</h1>
    ${tabBar([["arr", "Radarr / Sonarr"], ["agent", t("Mon agent")], ["prefs", t("Préférences")], ["notify", t("Notifications")], ["security", t("Sécurité")], ["info", t("Informations")]])}
    <section class="card" data-tab="arr">
      <h2>${t("Brancher Radarr et Sonarr")}</h2>
      <p class="muted small">${t("Radarr / Sonarr → Réglages → Indexeurs → + → Torznab. Tes potes y apparaîtront à côté de tes trackers. Le client de téléchargement reste ton qBittorrent habituel.")}</p>
      <label>URL</label>
      <div class="keybox"><span class="mono">${esc(a.torznab.url)}</span><button class="sm" data-copy="${esc(a.torznab.url)}">${t("Copier")}</button></div>
      <label>${t("Clé API pour Radarr et Sonarr (personnelle, ne la partage pas)")}</label>
      <div class="keybox"><span class="mono" id="tzk">${esc(a.torznab.api_key)}</span><button class="sm" data-copy="${esc(a.torznab.api_key)}">${t("Copier")}</button></div>
      <div class="row tight"><button class="sm" id="rot">${t("Régénérer la clé")}</button><span class="small muted">${t("L'ancienne cessera de fonctionner dans Radarr et Sonarr. Les seeds et téléchargements en cours continuent.")}</span></div>
    </section>
    <section class="card" data-tab="arr">
      <h2>${t("Passkey du tracker")}</h2>
      <p class="muted small">${t("Pour information : tu n'as à la coller nulle part. Elle est inscrite dans chaque torrent potarr que tu reçois et dit au tracker que c'est toi. Ne partage donc ni cette clé, ni tes fichiers .torrent potarr.")}</p>
      <div class="keybox"><span class="mono" id="tpk">••••••••••••••••</span><button class="sm" id="tpk-show">${t("Afficher")}</button><button class="sm" data-copy="${esc(a.tracker.passkey)}">${t("Copier")}</button></div>
      <p class="small muted">${t("Adresse du tracker :")} <span class="mono">${esc(a.tracker.announce)}</span></p>
      <p class="small muted">${t("Rien à voir avec les passkeys de connexion (Face ID, Touch ID…), dans l'onglet Sécurité.")}</p>
    </section>
    <section class="card" data-tab="agent">
      <div class="row between tight"><h2 style="margin:0">${t("Mon agent")}</h2>${a.agent.registered ? `<span class="pill ${fresh ? "on" : "off"}">${fresh ? t("en ligne") : t("hors ligne")}</span>` : `<span class="pill">${t("aucun")}</span>`}</div>
      ${a.agent.registered ? `
        <p class="meta" style="margin-top:.5rem">${esc(a.agent.name || "")} · ${t("version {v}", { v: esc(a.agent.version || "?") })} · ${t("vu {when}", { when: ago(a.agent.seen_at) })}${a.agent.url ? ` · <a href="${esc(a.agent.url)}" target="_blank" rel="noopener">${t("ouvrir l'agent ↗")}</a>` : ""}</p>
        <ul class="list">${svc("radarr", "Radarr")}${svc("sonarr", "Sonarr")}${svc("qbittorrent", "qBittorrent")}<li><span>${t("Port de qBittorrent vu d'Internet")}</span><span id="port-pill">${portPill(a.agent.port)}</span></li></ul>
        <p class="small ${a.agent.port.state === "closed" ? "err" : "muted"}" id="port-why">${portWhy(a.agent.port)}</p>
        <button class="sm" id="port-go" style="margin-bottom:.75rem">${t("Retester le port")}</button>
        <p class="small muted">${t("Je partage {total} fichier(s), dont {ready} prêt(s) à être téléchargé(s).", { total: a.shared.total, ready: a.shared.ready })}${s.hashing && s.hashing.pending ? " " + t("Préparation en cours : {n} restant(s).", { n: s.hashing.pending }) : ""}</p>
        ${(s.errors || []).map((e) => `<p class="small err">${esc(tm(e))}</p>`).join("")}`
      : `<p class="muted small">${t("Ce compte n'a pas d'agent.")}${a.is_admin ? " " + t("Pour partager ta bibliothèque toi aussi : installe l'agent, et à l'étape Serveur de son assistant <b>laisse le code d'invitation vide</b> puis mets ton identifiant et ton mot de passe admin. L'agent se rattache à ce compte.") : ""}</p>`}
    </section>
    <section class="card" data-tab="prefs">
      <h2>${t("Préférences")}</h2>
      <label>${t("Langue")}<select id="lang">${langOptions()}</select></label>
      <p class="small muted">${t("Enregistrée sur ton compte. Une langue manque ? Les traductions sont de simples fichiers, voir le dépôt GitHub.")}</p>
      <label class="check"><input type="checkbox" id="show-recent" ${ME?.user?.show_recent === false ? "" : "checked"}> ${t("Afficher « Ajoutés récemment » en haut du catalogue")}</label>
    </section>
    <section class="card" data-tab="security">
      <h2>${t("Mot de passe")}</h2>
      <div class="grid2">
        <label>${t("Actuel")}<input id="pw0" type="password" autocomplete="current-password"></label>
        <label>${t("Nouveau (10 caractères minimum)")}<input id="pw1" type="password" autocomplete="new-password"></label>
      </div>
      <p class="err" id="pwe"></p>
      <button class="sm" id="pwgo">${t("Changer le mot de passe")}</button>
    </section>
    ${notifyCard(a.notify, a.is_admin)}
    ${passkeyCard(a)}
    ${totpCard(a.totp, a.recovery_left, t("Elle protège ce site ; ton agent a la sienne, à part."))}
    ${infoCard([[t("Version du serveur"), ME?.version, "server"], ...(a.agent.version ? [[t("Version de ton agent"), a.agent.version, "agent"]] : [])])}`;
  $("#show-recent").onchange = async (e) => {
    const on = e.target.checked;
    try { await api("/api/account/prefs", { method: "POST", body: { show_recent: on } }); ME.user.show_recent = on; }
    catch (_) { e.target.checked = !on; }
  };
  $("#lang").onchange = async (e) => {
    await setLang(e.target.value);
    await api("/api/account/lang", { method: "POST", body: { lang: e.target.value } }).catch(() => {});
    show("account/prefs");
  };
  bindTabs("account");
  bindNotify(a.notify);
  if ($("#port-go")) {
    const watch = async (tries) => {
      const p = (await api("/api/account")).agent.port;
      if (!ok() || !$("#port-pill")) return;
      $("#port-pill").innerHTML = portPill(p); $("#port-why").textContent = portWhy(p); $("#port-why").className = `small ${p.state === "closed" ? "err" : "muted"}`;
      const busy = p.state === "unknown" && (p.reason === "testing" || p.reason === "waiting");
      $("#port-go").disabled = busy && tries > 0;
      if (busy && tries > 0) setTimeout(() => watch(tries - 1).catch(() => {}), 5000);
    };
    $("#port-go").onclick = async () => { $("#port-go").disabled = true; await api("/api/account/port-check", { method: "POST" }).catch(() => {}); watch(50).catch(() => {}); };
    if (a.agent.port.reason === "testing") watch(50).catch(() => {});
  }
  bindTotp(a.totp, () => show("account/security"));
  bindPasskeys(() => show("account/security"));
  bindCopy();
  $("#tpk-show").onclick = () => { $("#tpk").textContent = a.tracker.passkey; $("#tpk-show").remove(); };
  $("#rot").onclick = async () => {
    if (!confirm(t("Régénérer la clé ? Il faudra la recopier dans Radarr et Sonarr, sinon ils ne trouveront plus rien chez tes potes. Les seeds et téléchargements en cours continuent."))) return;
    await api("/api/account/rotate-torznab", { method: "POST" }); show("account/arr");
  };
  $("#pwgo").onclick = async () => {
    $("#pwe").textContent = "";
    try { await api("/api/account/password", { method: "POST", body: { current: $("#pw0").value, new: $("#pw1").value } }); $("#pwe").className = "ok"; $("#pwe").textContent = t("Mot de passe changé"); }
    catch (e) { $("#pwe").className = "err"; $("#pwe").textContent = e.message; }
  };
};

/* Administration */
views.admin = async () => {
  const ok = live(), d = await api("/api/admin/overview");
  if (!ok()) return;
  const userRow = (u) => `
    <tr>
      <td><b>${esc(u.username)}</b>${u.is_admin ? ' <span class="pill">admin</span>' : ""}${u.totp ? ` <span class="pill on">2FA</span>` : ""}${u.banned ? ` <span class="pill off">${t("suspendu")}</span>` : ""}<div class="meta">${esc(u.agent_name || "")}</div></td>
      <td>${u.agent_seen_at ? `<span class="pill ${u.online ? "on" : "off"}">${u.online ? t("en ligne") : t("hors ligne")}</span><div class="meta">${t("vu {when}", { when: ago(u.agent_seen_at) })}${u.agent_version ? " · v" + esc(u.agent_version) : ""}</div>` : `<span class="meta">${t("pas d'agent")}</span>`}
        ${["radarr", "sonarr", "qbittorrent"].filter((k) => k in u.services).map((k) => `<span class="pill ${u.services[k] ? "on" : "off"}">${k}</span>`).join(" ")} ${u.port.state === "unknown" ? "" : portPill(u.port)}
        ${u.errors.map((e) => `<div class="small err">${esc(tm(e))}</div>`).join("")}</td>
      <td>${u.items}<div class="meta">${t("{n} prêts", { n: u.ready })}</div></td>
      <td>${u.is_admin ? "" : `<div class="row tight">
        <button class="sm" data-ban="${u.id}" data-state="${u.banned ? 0 : 1}">${u.banned ? t("Réactiver") : t("Suspendre")}</button>
        ${u.totp ? `<button class="sm" data-2fa="${u.id}" data-name="${esc(u.username)}">${t("Retirer la 2FA")}</button>` : ""}
        <button class="sm danger" data-del="${u.id}" data-name="${esc(u.username)}">${t("Supprimer")}</button></div>`}</td>
    </tr>`;
  const inviteRow = (i) => {
    const expired = i.expires_at && i.expires_at < Date.now() / 1000;
    const state = i.used_by_name ? `<span class="pill">${t("utilisé par {who}", { who: esc(i.used_by_name) })}</span>` : expired ? `<span class="pill off">${t("expiré")}</span>` : `<span class="pill on">${t("libre")}</span>`;
    return `<li><div><span class="mono">${esc(i.code)}</span> ${state}<div class="meta">${esc(i.note || "")}${i.expires_at && !i.used_by_name ? " · " + t("expire le {date}", { date: new Date(i.expires_at * 1000).toLocaleDateString(LOCALE()) }) : ""}</div></div>
      ${i.used_by_name ? "" : `<div class="row tight"><button class="sm" data-copy="${esc(i.code)}">${t("Copier")}</button><button class="sm danger" data-rev="${esc(i.code)}">${t("Révoquer")}</button></div>`}</li>`;
  };
  app.innerHTML = `
    <h1>${t("Administration")}</h1>
    ${d.settings.proxy_untrusted ? `<section class="card"><p class="warn" style="margin:0">${t("Le serveur est derrière un reverse proxy, mais TRUSTED_PROXIES vaut 0 : tous tes potes sont vus avec l'adresse du proxy, et les téléchargements entre eux échoueront. Mets TRUSTED_PROXIES=1 dans le docker-compose.yml, puis relance.")}</p></section>` : ""}
    ${tabBar([["invites", t("Invitations")], ["members", t("Membres")], ["settings", t("Réglages")], ["info", t("Informations")]])}
    <section class="card" data-tab="invites">
      <h2>${t("Inviter un pote")}</h2>
      <p class="muted small">${t("Un code sert une seule fois. Ton pote le saisit dans l'assistant de son agent, avec l'adresse {url}.", { url: `<span class="mono">${esc(d.settings.public_url)}</span>` })}</p>
      <div class="grid2">
        <label>${t("Pour qui (note)")}<input id="inv-note" placeholder="Bobby"></label>
        <label>${t("Validité")}<select id="inv-days"><option value="7">${t("{n} jours", { n: 7 })}</option><option value="30">${t("{n} jours", { n: 30 })}</option><option value="0">${t("Sans limite")}</option></select></label>
      </div>
      <button class="primary" id="inv-go">${t("Créer un code")}</button>
      <ul class="list" style="margin-top:1rem" id="inv-list">${d.invites.length ? d.invites.map(inviteRow).join("") : `<li class="muted">${t("Aucun code.")}</li>`}</ul>
    </section>
    <section class="card" data-tab="members">
      <h2>${t("Membres")}</h2>
      <div class="scroll"><table><thead><tr><th>${t("Membre")}</th><th>Agent</th><th>${t("Fichiers")}</th><th></th></tr></thead>
        <tbody id="users">${d.users.map(userRow).join("")}</tbody></table></div>
      <p class="small muted" style="margin-top:.75rem">${t("Suspendre coupe immédiatement l'indexer et le tracker pour ce membre ; ce qu'il a déjà téléchargé reste chez lui.")}</p>
    </section>
    <section class="card" data-tab="settings">
      <h2>${t("Réglages")}</h2>
      <div class="grid2">
        <label>${t("Adresse publique")}<input id="s-url" value="${esc(d.settings.public_url)}"></label>
        <label>${t("Nom affiché")}<input id="s-name" value="${esc(d.settings.server_name)}"></label>
        <label>${t("Clé TMDB")} ${d.settings.tmdb_key_set ? `<span class="pill on">${t("enregistrée")}</span>` : `<span class="pill">${t("absente")}</span>`}<input id="s-tmdb" type="password" placeholder="${t("laisser vide pour garder l'actuelle")}"></label>
        <label>${t("Langue des fiches TMDB")}<input id="s-lang" value="${esc(d.settings.tmdb_language)}"></label>
        <label>${t("IP publique de ce réseau")} <span class="pill ${d.settings.wan_effective ? "on" : "off"}">${d.settings.wan_effective ? esc(d.settings.wan_effective) + (d.settings.wan_ip ? "" : " · " + t("détectée")) : t("inconnue")}</span><input id="s-wan" value="${esc(d.settings.wan_ip)}" placeholder="${t("vide = détection automatique")}"></label>
      </div>
      <p class="small muted">${t("L'IP publique sert à présenter les qBittorrent du réseau du serveur (le tien) à tes potes : sans elle, ils ne verraient que ton adresse locale.")} ${d.settings.wan_effective ? "" : `<span class="warn">${t("Inconnue pour l'instant : tes potes ne pourront pas télécharger chez toi.")}</span>`}</p>
      <p class="err" id="s-e"></p>
      <div class="row tight"><button class="primary" id="s-go">${t("Enregistrer")}</button><button class="sm" id="s-test">${t("Tester TMDB")}</button><button class="sm" id="s-refresh">${t("Rafraîchir les fiches")}</button><span class="small" id="s-res"></span></div>
    </section>
    ${infoCard([[t("Version du serveur"), ME?.version, "server"]])}`;
  bindTabs("admin");
  bindCopy();
  $("#inv-go").onclick = async () => {
    await api("/api/admin/invites", { method: "POST", body: { note: $("#inv-note").value, days: +$("#inv-days").value } }); show("admin/invites");
  };
  $("#inv-list").addEventListener("click", async (e) => {
    const c = e.target.dataset.rev;
    if (c && confirm(t("Révoquer le code {code} ?", { code: c }))) { await api(`/api/admin/invites/${encodeURIComponent(c)}`, { method: "DELETE" }); show("admin/invites"); }
  });
  $("#users").onclick = async (e) => {
    const el = e.target;
    if (el.dataset.ban) {
      const banning = el.dataset.state === "1";
      if (banning && !confirm(t("Suspendre ce membre ? Son indexer et son accès au tracker sont coupés immédiatement."))) return;
      await api(`/api/admin/users/${el.dataset.ban}/ban`, { method: "POST", body: { banned: banning } }); show("admin/members");
    }
    const lost = el.getAttribute("data-2fa");
    if (lost && confirm(t("Retirer la double authentification de {name} ? À faire seulement si tu es sûr que c'est bien lui qui le demande.", { name: el.dataset.name }))) {
      await api(`/api/admin/users/${lost}/reset-2fa`, { method: "POST" }); show("admin/members");
    }
    if (el.dataset.del && confirm(t("Supprimer {name} ? Son catalogue disparaît du serveur.", { name: el.dataset.name }))) {
      await api(`/api/admin/users/${el.dataset.del}`, { method: "DELETE" }); show("admin/members");
    }
  };
  $("#s-go").onclick = async () => {
    $("#s-e").textContent = "";
    const body = { public_url: $("#s-url").value.trim(), server_name: $("#s-name").value.trim(), tmdb_language: $("#s-lang").value.trim(), wan_ip: $("#s-wan").value.trim() };
    if ($("#s-tmdb").value.trim()) body.tmdb_key = $("#s-tmdb").value.trim();
    try { await api("/api/admin/settings", { method: "POST", body }); showServerName(body.server_name); $("#s-res").className = "small ok"; $("#s-res").textContent = t("Enregistré"); }
    catch (e) { $("#s-e").textContent = e.message; }
  };
  $("#s-test").onclick = async () => {
    const r = await api("/api/setup/tmdb-test", { method: "POST", body: { key: $("#s-tmdb").value.trim() } });
    $("#s-res").className = r.ok ? "small ok" : "small err"; $("#s-res").textContent = r.ok ? t("TMDB répond") : tm(r.error);
  };
  $("#s-refresh").onclick = async () => {
    const r = await api("/api/admin/tmdb-refresh", { method: "POST" });
    $("#s-res").className = "small ok"; $("#s-res").textContent = t("{n} fiches à récupérer", { n: r.queued });
  };
};

(async () => {
  await loadLangs();
  await setLang(pickLang(), false);
  boot();
})();
