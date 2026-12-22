/* potarr — interface de l'agent. JS sans dépendance. */
const $ = (s, r = document) => r.querySelector(s);
const app = $("#app");
const nav = $("#nav");

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, credentials: "same-origin", ...opts, body: opts.body ? JSON.stringify(opts.body) : undefined });
  let data = {};
  try { data = await res.json(); } catch (_) { /* vide */ }
  if (!res.ok && !("ok" in data)) throw Object.assign(new Error(tm(data.error) || `HTTP ${res.status}`), data, { raw: data.error });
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
const onEnter = (el, fn) => { el.onkeydown = (e) => { if (e.key === "Enter") fn(); }; };
async function copyText(text) {
  try { if (window.isSecureContext && navigator.clipboard) { await navigator.clipboard.writeText(text); return true; } } catch (_) { /* repli */ }
  const ta = document.createElement("textarea"); ta.value = text; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;top:0;left:0;opacity:0";
  document.body.appendChild(ta); ta.focus(); ta.select(); ta.setSelectionRange(0, text.length);
  let ok = false; try { ok = document.execCommand("copy"); } catch (_) { ok = false; } ta.remove(); return ok;
}
const bindCopy = () => app.querySelectorAll("[data-copy]").forEach((b) => (b.onclick = async () => { b.textContent = (await copyText(b.dataset.copy)) ? t("Copié") : t("Sélectionne et copie"); }));

/* ------------------------------------------------- accès aux fichiers (assistant et réglages) */
function pathReason(r) {
  const app = SERVICES[r.service], b = (x) => `<span class="mono">${esc(x)}</span>`;
  const f = (key, vars = {}) => { // variables échappées après traduction
    const names = Object.keys(vars), marks = Object.fromEntries(names.map((n, i) => [n, `\u0001${i}\u0001`]));
    return esc(t(key, marks)).replace(/\u0001(\d+)\u0001/g, (_, i) => vars[names[+i]]);
  };
  switch (r.code) {
    case "ok": return f(N_("L'agent voit bien les fichiers."));
    case "no_files": return f(N_("{app} n'a encore rien dans ce dossier : rien à vérifier."), { app });
    case "arr": return esc(tm(r.error));
    case "windows": return f(N_("C'est un chemin Windows : l'agent ne peut pas l'ouvrir depuis Docker."));
    case "denied": return f(N_("Le dossier est là, mais l'agent n'a pas le droit de le lire. C'est un problème de droits sur le disque, pas de chemin."));
    case "no_mount": return f(N_("L'agent n'a aucun dossier {at} : il manque une ligne dans son docker-compose.yml."), { at: b(r.at) });
    case "empty_mount": return f(N_("L'agent a bien un dossier {at}, mais il est vide : la partie gauche de la ligne n'est pas la bonne."), { at: b(r.at) });
    case "wrong_folder": return f(N_("Dans {at}, l'agent voit {seen}, mais pas {missing} : ce n'est pas le bon dossier qui est branché."), { at: b(r.at), seen: r.seen.map(b).join(", "), missing: b(r.missing) });
    case "other_files": return f(N_("Le dossier existe, mais les fichiers que {app} y range n'y sont pas : ce n'est sûrement pas le bon disque."), { app });
    case "elsewhere": return f(N_("L'agent a trouvé tes fichiers, mais sous {mount}. Dans la ligne qui finit par {old}, remplace cette fin par {want}."), { mount: b(r.mount), old: b(`:${r.mount}:ro`), want: b(`:${r.want}:ro`) })
      + (r.add ? " " + f(N_("Ajoute aussi {add} juste avant, à la fin de la partie gauche."), { add: b(r.add) }) : "");
    default: return f(N_("L'agent ne voit pas ce dossier."));
  }
}
const FIXABLE = ["no_mount", "empty_mount", "wrong_folder", "other_files", "elsewhere"];
const codeBox = (text) => `<div class="keybox"><pre class="mono">${esc(text)}</pre><button class="sm" data-copy="${esc(text)}">${t("Copier")}</button></div>`;
/* Vérifie en boucle tant que c'est rouge : corriger le compose suffit, la page passe au vert toute seule. */
function pathsPanel(box, { check, solve, onState, onMappings }) {
  box.innerHTML = `<div class="paths" aria-live="polite"><p class="muted small">${t("Vérification…")}</p></div>
    <details class="fix" hidden><summary></summary>
      <p class="small"><b>1.</b> ${t("Copie cette commande et lance-la en SSH sur la machine où tourne Radarr. Elle ne modifie rien, elle affiche seulement tes dossiers.")}</p><div class="cmd"></div>
      <label class="small"><b>2.</b> ${t("Colle ici tout ce qu'elle a affiché")}<textarea rows="3" class="mono" spellcheck="false" placeholder="#potarr|/radarr|…"></textarea></label>
      <div class="sol" aria-live="polite"></div>
      <p class="small muted">${t("Pas de SSH ? Ouvre le docker-compose.yml de Radarr, copie la ligne de tes médias dans celui de l'agent et ajoute :ro à la fin.")}</p>
    </details>`;
  const q = (s) => box.querySelector(s), fix = q(".fix"), sol = q(".sol");
  let wasBad = null, last = "";
  const paint = (r) => {
    const bad = r.results.some((x) => FIXABLE.includes(x.code));
    const html = r.results.map((x) => `<div class="path ${x.state}"><b>${x.state === "ok" ? "✓" : x.state === "empty" ? "–" : "✗"}</b><div>
        <div>${esc(SERVICES[x.service])}${x.root ? ` · <span class="mono">${esc(x.root)}</span>` : ""}</div><div class="small why">${pathReason(x)}</div></div></div>`).join("")
      + (r.ok ? `<p class="ok">${t("Tout est bon.")}</p>` : `<p class="small muted">${t("Vérification automatique toutes les 5 secondes : laisse cette page ouverte pendant que tu corriges.")}</p>`);
    if (html !== last) { q(".paths").innerHTML = last = html; }
    if (!q(".cmd").innerHTML) { q(".cmd").innerHTML = codeBox(r.command); bindCopy(); }
    if (bad !== wasBad) {
      fix.hidden = !bad && r.results.some((x) => x.state === "error");
      fix.open = bad; wasBad = bad;
      fix.querySelector("summary").textContent = bad ? t("Trouver la bonne ligne pour moi") : t("Vérifier aussi que qBittorrent voit ces dossiers (facultatif)");
      if (!bad && q("textarea").value) solveNow();
    }
    if (onState) onState(!!r.ok);
  };
  const loop = async () => {
    if (!box.isConnected) return;
    let ok = false;
    if (!last || box.offsetParent !== null || !box.dataset.idle) {
      try { const r = await check(); if (!box.isConnected) return; if (r.results) { paint(r); ok = r.ok; } } catch (_) { /* l'agent redémarre */ }
    }
    if (!ok) setTimeout(loop, 5000);
  };
  const restart = (lines) => `<p class="small"><b>3.</b> ${t("Dans le docker-compose.yml de l'agent, sous « volumes: », garde la ligne qui finit par :/config et remplace les autres par :")}</p>${codeBox(lines.map((l) => "      " + l).join("\n"))}
      <p class="small"><b>4.</b> ${t("Enregistre, puis relance l'agent depuis son dossier :")}</p>${codeBox("sudo docker compose up -d")}
      <p class="small muted">${t("Reste sur cette page sans la recharger : elle passera au vert toute seule.")}</p>`;
  const solveNow = async () => {
    const text = q("textarea").value;
    if (!text.trim()) { sol.innerHTML = ""; return; }
    const r = await solve(text).catch(() => null);
    if (!r || !box.isConnected || text !== q("textarea").value) return;
    let html = "";
    if (r.ok) {
      if (wasBad) html += restart(r.lines);
      html += r.unknown.map((u) => `<p class="small warn">${esc(t("Aucun conteneur ne montre {root} : ce dossier-là reste à ajouter à la main.", { root: u.root }))}</p>`).join("");
      if (r.qbit_unseen.length) html += `<p class="small warn">${esc(t("qBittorrent ne voit pas {root} : il ne pourra pas envoyer ces fichiers à tes potes. Ajoute-lui aussi, sans :ro à la fin :", { root: r.qbit_unseen.join(", ") }))}</p>${codeBox(r.lines.map((l) => l.replace(/:ro("?)$/, "$1")).join("\n"))}`;
      else if (r.mappings.length) html += `<p class="small ok">${t("qBittorrent voit tes fichiers sous un autre chemin : j'ai rempli la correspondance plus bas.")}</p>`;
      else if (r.qbit_found) html += `<p class="small ok">${t("qBittorrent voit bien ces dossiers, au même chemin.")}</p>`;
      else html += `<p class="small muted">${t("qBittorrent n'est pas dans ce résultat : il tourne ailleurs ou hors de Docker. Vérifie qu'il voit tes films et séries.")}</p>`;
      if (r.mappings.length && onMappings) onMappings(r.mappings);
    } else if (r.code === "conflict") html = `<p class="small err">${esc(t("Radarr et Sonarr utilisent tous les deux {at}, mais pour deux dossiers différents ({a} et {b}). L'agent ne peut pas avoir les deux : change ce chemin dans l'un des deux.", { at: r.at, a: r.a, b: r.b }))}</p>`;
    else if (r.code === "no_container") html = (r.unknown || []).some((u) => u.container)
      ? `<p class="small err">${t("Radarr ou Sonarr est bien là, mais aucun de ses volumes ne correspond aux dossiers partagés.")}</p>`
      : `<p class="small err">${t("Ni Radarr ni Sonarr dans ce résultat : lance la commande sur la machine où ils tournent.")}</p>`;
    else html = `<p class="small err">${t("Je ne reconnais pas ce texte. Copie tout ce que la commande a affiché, de #potarr jusqu'à #fin. Si elle n'a rien affiché, Radarr ne tourne pas dans Docker sur cette machine.")}</p>`;
    if (!r.ok && r.code !== "conflict" && (r.host_lines || []).length) html += `<p class="small">${t("S'il est installé sans Docker, sur la même machine que l'agent, voici les lignes à utiliser :")}</p>${restart(r.host_lines)}`;
    sol.innerHTML = html; bindCopy();
  };
  q("textarea").oninput = solveNow;
  loop();
}
const otherMappings = (list) => list.length > 1 ? `<p class="small muted mono">${list.slice(1).map((m) => esc(`${m.from} → ${m.to}`)).join("<br>")}</p>` : "";
const readMappings = (list) => { const f = $("#mf").value.trim(), to = $("#mt").value.trim(); return f && to ? [{ from: f, to }, ...list.slice(1)] : []; };
const showMappings = (list) => { $("#mf").value = list[0].from; $("#mt").value = list[0].to; $("#mrest").innerHTML = otherMappings(list); };

/* ------------------------------------------------------------------ boot */
async function boot() {
  const st = await api("/api/state");
  if (st.version) $("#ver").textContent = `v${st.version}`;
  if (!st.configured) return wizard();
  // Retour du serveur : #sso/<demande>/<code> ; #sso seul : on arrive d'une autre adresse de cet agent.
  const [sso, id, code] = here().split("/");
  if (sso === "sso") {
    history.replaceState(null, "", "/");
    if (!st.authenticated && st.sso) {
      if (!id) return serverLogin(st, true);
      try { await api("/api/login/server/finish", { method: "POST", body: { id, code } }); return boot(); }
      catch (e) { return login(st, e.message); }
    }
  }
  if (!st.authenticated) return login(st);
  nav.hidden = false;
  render(here() || "home");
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
/* Deux protections distinctes : sans le dire, on croit refaire celle du serveur et on écrase son code. */
const agentTotpNote = (on, server) => `</p><p class="small"><b>${t("Celle-ci protège seulement cet agent.")}</b> ${server === true ? t("Celle du serveur est active, à part, avec un autre code.") : server === false ? t("Celle du serveur est inactive ; elle s'active sur son site.") : t("Le site du serveur a la sienne, avec un autre code.")}
  ${on || server === false ? "" : t("Dans ton application, ajoute une nouvelle entrée « potarr agent » sans remplacer celle du serveur : il te faudra les deux.")}`;
/* « Se connecter avec le serveur » : à activer soi-même, car l'hébergeur du serveur pourrait alors entrer aussi. */
const ssoCard = (sec, status, url) => `<section class="card" data-tab="security" id="ssocard"><div class="row between tight"><h2 style="margin:0">${t("Se connecter avec le serveur")}</h2><span class="pill ${sec.sso ? "on" : ""}">${sec.sso ? t("active") : t("inactive")}</span></div>
  <p class="small muted" style="margin-top:.5rem">${t("Un bouton sur la page de connexion ouvre cet agent avec ton compte du serveur, donc avec sa passkey ou sa double authentification. Aucun autre code n'est demandé. Le mot de passe de l'agent reste valable, par exemple si le serveur est en panne.")}</p>
  <p class="small">${t("À savoir : ton compte du serveur ouvre alors aussi cet agent. Si l'agent n'est joignable que sur ton réseau, il faut y être pour en profiter. S'il est ouvert sur internet, active cette option seulement si tu fais confiance à la personne qui héberge le serveur : elle pourrait entrer aussi.")}</p>
  ${status.server_totp === false ? `<p class="small warn">${t("Ton compte du serveur n'a pas de double authentification. Active-la, ou ajoute une passkey, sur son site.")}</p>` : ""}
  <p class="small muted">${t("Après connexion, le serveur te ramène à cette adresse :")} <span class="mono">${esc(url)}</span> ${t("Elle se change dans l'onglet Général.")}</p>
  ${sec.sso ? "" : `<div class="grid2"><label>${t("Mot de passe actuel")}<input id="sso-pw" type="password" autocomplete="current-password"></label>
    ${sec.totp ? `<label>${t("Code à 6 chiffres ou code de secours")}<input id="sso-code" autocomplete="one-time-code"></label>` : ""}</div>`}
  <button class="${sec.sso ? "sm" : "primary"}" id="sso-go">${sec.sso ? t("Désactiver") : t("Activer")}</button><p class="err" id="sso-e"></p></section>`;
function bindSso(on, refresh) {
  const go = async () => {
    $("#sso-e").textContent = "";
    try { await api("/api/account/sso", { method: "POST", body: on ? { on: false } : { on: true, password: $("#sso-pw").value, code: $("#sso-code") ? $("#sso-code").value : undefined, origin: location.origin } }); refresh(); }
    catch (e) { $("#sso-e").textContent = e.message; }
  };
  $("#sso-go").onclick = go; if (!on) onEnter($("#sso-pw"), go);
}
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
/* La session de connexion doit naître à l'adresse où le serveur renverra : on s'y rend d'abord s'il le faut. */
async function serverLogin(st, here) {
  if (!here && location.origin !== st.sso) { location.href = `${st.sso}/#sso`; return; }
  try { location.href = (await api("/api/login/server", { method: "POST" })).url; } catch (e) { login(st, e.message); }
}
function login(st = {}, error = "") {
  nav.hidden = true;
  app.innerHTML = `<section class="card narrow"><div class="row between tight"><h1 style="margin:0">${t("Connexion")}</h1><select id="lang-mini" class="theme" aria-label="${t("Langue")}">${langOptions()}</select></div>
    ${st.sso ? `<p style="margin-top:.75rem"><button class="primary" id="sso">${t("Se connecter avec le serveur")}</button></p><p class="muted small">${t("Ou avec le mot de passe de cet agent :")}</p>`
      : `<p class="muted small" style="margin-top:.75rem">${t("Le même identifiant et mot de passe que sur le serveur potarr.")}</p>`}
    <div id="creds"><label>${t("Identifiant")}<input id="u" autocomplete="username"></label>
    <label>${t("Mot de passe")}<input id="p" type="password" autocomplete="current-password"></label></div><div id="second"></div>
    <p class="err" id="e">${esc(error)}</p><button class="${st.sso ? "" : "primary"}" id="go">${t("Se connecter")}</button></section>`;
  $("#lang-mini").onchange = async (e) => { await setLang(e.target.value); login(st); };
  if (st.sso) $("#sso").onclick = (e) => { e.target.disabled = true; serverLogin(st); };
  bindLogin();
}
$("#logout").onclick = async () => { await api("/api/logout", { method: "POST" }); UPD = {}; $("#upd").hidden = true; history.replaceState(null, "", "/"); boot(); };

/* ------------------------------------------------------------- assistant */
function wizard() {
  nav.hidden = true;
  const S = {
    radarr: { enabled: false, url: "", api_key: "", root_folders: [], available: [], ok: false },
    sonarr: { enabled: false, url: "", api_key: "", root_folders: [], available: [], ok: false },
    qbit: { url: "", username: "", password: "", api_key: "", useKey: false, ok: false },
    pathsOk: false, mappings: [],
    server: { url: "", invite: "", ok: false },
    account: { username: "", password: "", agent_name: "", code: "" }, totp: false,
  };
  const titles = () => ["Radarr", "Sonarr", "qBittorrent", t("Fichiers"), t("Serveur"), t("Compte")];
  let step = 0;

  const arrStep = (name, label, port) => {
    const s = S[name];
    return {
      html: () => `<h1>${label}</h1>
        <p class="muted">${t("Facultatif, mais il faut au moins Radarr ou Sonarr. La clé est dans {app} → Réglages → Général.", { app: label })}</p>
        <label class="check"><input type="checkbox" id="on" ${s.enabled ? "checked" : ""}> ${t("J'utilise {app}", { app: label })}</label>
        <div id="form" ${s.enabled ? "" : "hidden"}>
          <label>URL<input id="url" placeholder="http://192.168.1.10:${port}" value="${esc(s.url)}"></label>
          <label>${t("Clé API")}<input id="key" type="password" value="${esc(s.api_key)}"></label>
          <div class="row tight"><button class="sm" id="test">${t("Tester la connexion")}</button><span id="res" class="small"></span></div>
          <div id="roots" style="margin-top:1rem"></div>
        </div>`,
      bind: () => {
        const paintRoots = () => {
          $("#roots").innerHTML = s.ok ? `<h2>${t("Dossiers à partager")}</h2><p class="small muted">${t("Décoche ce que tu ne veux pas partager : il restera invisible pour tes potes.")}</p>` +
            s.available.map((r) => `<label class="check"><input type="checkbox" data-root="${esc(r.path)}" ${s.root_folders.includes(r.path) ? "checked" : ""}> <span class="mono">${esc(r.path)}</span></label>`).join("") : "";
          $("#roots").onchange = () => { s.root_folders = [...app.querySelectorAll("[data-root]:checked")].map((i) => i.dataset.root); };
        };
        $("#on").onchange = () => { s.enabled = $("#on").checked; $("#form").hidden = !s.enabled; };
        $("#url").oninput = () => { s.url = $("#url").value.trim(); s.ok = false; };
        $("#key").oninput = () => { s.api_key = $("#key").value.trim(); s.ok = false; };
        $("#test").onclick = async () => {
          $("#res").className = "small muted"; $("#res").textContent = t("Test…");
          const r = await api("/api/setup/arr", { method: "POST", body: { url: s.url, api_key: s.api_key } });
          if (r.ok) {
            s.ok = true; s.available = r.root_folders;
            if (!s.root_folders.length) s.root_folders = r.root_folders.map((x) => x.path);
            $("#res").className = "small ok"; $("#res").textContent = `${r.app} ${r.version}`;
          } else { s.ok = false; $("#res").className = "small err"; $("#res").textContent = tm(r.error); }
          paintRoots();
        };
        paintRoots();
      },
      check: () => {
        if (s.enabled && !s.ok) return t("Teste la connexion à {app} avant de continuer", { app: label });
        if (s.enabled && !s.root_folders.length) return t("Choisis au moins un dossier à partager");
        if (name === "sonarr" && !S.radarr.enabled && !S.sonarr.enabled) return t("Il faut au moins Radarr ou Sonarr");
      },
    };
  };

  const steps = [
    arrStep("radarr", "Radarr", 7878),
    arrStep("sonarr", "Sonarr", 8989),
    {
      html: () => `<h1>qBittorrent</h1>
        <p class="muted">${t("Obligatoire : c'est lui qui seede quand un pote demande un de tes fichiers, et qui télécharge ce que tu prends chez eux.")}</p>
        <label>${t("URL de l'interface web")}<input id="url" placeholder="http://192.168.1.10:8080" value="${esc(S.qbit.url)}"></label>
        <label class="check"><input type="checkbox" id="mode" ${S.qbit.useKey ? "checked" : ""}> ${t("Utiliser une clé API (qBittorrent 5.2 et plus)")}</label>
        <div id="up" ${S.qbit.useKey ? "hidden" : ""} class="grid2">
          <label>${t("Utilisateur")}<input id="usr" value="${esc(S.qbit.username)}" autocomplete="off"></label>
          <label>${t("Mot de passe")}<input id="pwd" type="password" value="${esc(S.qbit.password)}" autocomplete="off"></label>
        </div>
        <label id="kw" ${S.qbit.useKey ? "" : "hidden"}>${t("Clé API")}<input id="key" type="password" value="${esc(S.qbit.api_key)}"></label>
        <div class="row tight"><button class="sm" id="test">${t("Tester la connexion")}</button><span id="res" class="small"></span></div>
        <p id="warn" class="small warn"></p>`,
      bind: () => {
        const sync = () => {
          Object.assign(S.qbit, { url: $("#url").value.trim(), username: $("#usr").value.trim(), password: $("#pwd").value, api_key: $("#key").value.trim(), useKey: $("#mode").checked });
          $("#up").hidden = S.qbit.useKey; $("#kw").hidden = !S.qbit.useKey;
        };
        ["#url", "#usr", "#pwd", "#key"].forEach((s) => ($(s).oninput = () => { sync(); S.qbit.ok = false; }));
        $("#mode").onchange = () => { sync(); S.qbit.ok = false; };
        $("#test").onclick = async () => {
          sync();
          $("#res").className = "small muted"; $("#res").textContent = t("Test…");
          const body = { url: S.qbit.url, ...(S.qbit.useKey ? { api_key: S.qbit.api_key } : { username: S.qbit.username, password: S.qbit.password }) };
          const r = await api("/api/setup/qbit", { method: "POST", body });
          S.qbit.ok = !!r.ok;
          $("#res").className = r.ok ? "small ok" : "small err"; $("#res").textContent = r.ok ? `qBittorrent ${r.version}` : tm(r.error);
          $("#warn").textContent = tm(r.warning || "");
        };
      },
      check: () => { if (!S.qbit.ok) return t("Teste la connexion à {app} avant de continuer", { app: "qBittorrent" }); },
    },
    {
      html: () => `<h1>${t("Accès aux fichiers")}</h1>
        <p class="muted">${t("L'agent vérifie tout seul qu'il voit les dossiers de Radarr et Sonarr. S'il y a un souci, il te dit quoi corriger.")}</p>
        <div id="paths"></div>
        <details id="mapbox" ${S.mappings.length ? "open" : ""}><summary>${t("qBittorrent voit mes fichiers sous un autre chemin")}</summary>
          <p class="small muted">${t("Inutile si qBittorrent, Radarr et Sonarr montent tous le même dossier au même endroit (le cas classique). Sinon : chemin vu par l'agent → chemin vu par qBittorrent.")}</p>
          <div class="grid2"><label>${t("Chemin côté agent")}<input id="mf" placeholder="/data" value="${esc((S.mappings[0] || {}).from || "")}"></label>
          <label>${t("Chemin côté qBittorrent")}<input id="mt" placeholder="/downloads" value="${esc((S.mappings[0] || {}).to || "")}"></label></div><div id="mrest">${otherMappings(S.mappings)}</div>
        </details>`,
      bind: () => {
        const body = () => ({ radarr: S.radarr, sonarr: S.sonarr });
        S.pathsOk = false;
        pathsPanel($("#paths"), {
          check: () => api("/api/setup/paths", { method: "POST", body: body() }),
          solve: (text) => api("/api/setup/paths/solve", { method: "POST", body: { ...body(), text } }),
          onState: (ok) => { S.pathsOk = ok; if (ok) $("#e").textContent = ""; },
          onMappings: (list) => { S.mappings = list; showMappings(list); $("#mapbox").open = true; },
        });
      },
      collect: () => { S.mappings = readMappings(S.mappings); },
      check: () => { if (!S.pathsOk) return t("Corrige d'abord les dossiers en rouge"); },
    },
    {
      html: () => `<h1>${t("Serveur potarr")}</h1>
        <p class="muted">${t("L'adresse et le code d'invitation que t'a donnés la personne qui héberge le serveur. Le code ne sert qu'une fois.")}</p>
        <p class="small muted">${t("Tu as déjà un compte sur ce serveur (réinstallation, nouvelle machine, hébergeur du serveur) ? Laisse le code vide : tu mettras ton identifiant et ton mot de passe existants à l'étape suivante.")}</p>
        <label>${t("Adresse du serveur")}<input id="url" placeholder="https://potarr.example.com" value="${esc(S.server.url)}"></label>
        <label>${t("Code d'invitation")}<input id="inv" placeholder="XXXX-XXXX-XXXX-XXXX" value="${esc(S.server.invite)}" style="text-transform:uppercase"></label>
        <div class="row tight"><button class="sm" id="test">${t("Vérifier")}</button><span id="res" class="small"></span></div>`,
      bind: () => {
        $("#url").oninput = () => { S.server.url = $("#url").value.trim().replace(/\/+$/, ""); S.server.ok = false; };
        $("#inv").oninput = () => { S.server.invite = $("#inv").value.trim().toUpperCase(); S.server.ok = false; };
        $("#test").onclick = async () => {
          $("#res").className = "small muted"; $("#res").textContent = t("Vérification…");
          const r = await api("/api/setup/server", { method: "POST", body: { url: S.server.url, invite: S.server.invite } });
          S.server.ok = !!r.ok;
          $("#res").className = r.ok ? "small ok" : "small err"; $("#res").textContent = r.ok ? (S.server.invite ? t("{name} répond, code valide", { name: r.name }) : t("{name} répond (compte existant)", { name: r.name })) : tm(r.error);
        };
      },
      check: () => { if (!S.server.ok) return t("Vérifie l'adresse et le code avant de continuer"); },
    },
    {
      html: () => `<h1>${t("Ton compte")}</h1>
        ${S.server.invite ? `<p class="muted">${t("Il te servira à te connecter au catalogue du serveur et à cet agent. Le compte n'est créé qu'en cliquant sur Terminer, une fois tout le reste validé.")}</p>`
          : `<p class="muted">${t("Ton identifiant et ton mot de passe <b>existants</b> sur le serveur. Cet agent remplacera celui qui était éventuellement rattaché à ton compte.")}</p>`}
        <label>${t("Identifiant")}<input id="u" value="${esc(S.account.username)}" autocomplete="username"></label>
        <label>${t("Mot de passe (10 caractères minimum)")}<input id="p" type="password" value="${esc(S.account.password)}" autocomplete="new-password"></label>
        <label>${t("Nom de cette machine (facultatif)")}<input id="n" placeholder="${t("NAS du salon")}" value="${esc(S.account.agent_name)}"></label>
        ${S.totp ? `<label>${t("Code de double authentification du serveur")}<input id="tc" autocomplete="one-time-code"></label>` : ""}`,
      collect: () => { S.account = { username: $("#u").value.trim(), password: $("#p").value, agent_name: $("#n").value.trim(), code: $("#tc") ? $("#tc").value.trim() : "" }; },
      check: () => {
        if (!/^[A-Za-z0-9_.-]{2,32}$/.test(S.account.username)) return t("Identifiant : 2 à 32 caractères, lettres, chiffres, . _ -");
        if (S.account.password.length < 10) return t("Mot de passe : 10 caractères minimum");
      },
    },
  ];

  const paint = () => {
    const rail = titles().map((x, i) => `<li class="${i < step ? "done" : i === step ? "cur" : ""}">${x}</li>`).join("");
    app.innerHTML = `<section class="card narrow" style="max-width:600px"><div class="row between tight" style="margin-bottom:.5rem"><span></span><select id="lang-mini" class="theme" aria-label="${t("Langue")}">${langOptions()}</select></div><ol class="rail">${rail}</ol>${steps[step].html()}
      <p class="err" id="e"></p>
      <div class="row"><button class="ghost" id="prev" ${step ? "" : "disabled"}>${t("Retour")}</button><button class="primary" id="next">${step === steps.length - 1 ? t("Terminer") : t("Continuer")}</button></div></section>`;
    $("#lang-mini").onchange = async (e) => { if (steps[step].collect) steps[step].collect(); await setLang(e.target.value); paint(); };
    if (steps[step].bind) steps[step].bind();
    $("#prev").onclick = () => { if (steps[step].collect) steps[step].collect(); step--; paint(); };
    $("#next").onclick = next;
    const f = app.querySelector("input:not([type=checkbox])"); if (f) f.focus();
  };
  const next = async () => {
    if (steps[step].collect) steps[step].collect();
    const problem = steps[step].check && steps[step].check();
    if (problem) { $("#e").textContent = problem; return; }
    if (step < steps.length - 1) { step++; return paint(); }
    $("#next").disabled = true; $("#e").textContent = ""; $("#next").textContent = t("Inscription…");
    const strip = (s) => ({ enabled: s.enabled, url: s.url, api_key: s.api_key, root_folders: s.root_folders });
    const q = S.qbit.useKey ? { url: S.qbit.url, api_key: S.qbit.api_key } : { url: S.qbit.url, username: S.qbit.username, password: S.qbit.password };
    const r = await api("/api/setup/finish", { method: "POST", body: { radarr: strip(S.radarr), sonarr: strip(S.sonarr), qbit: q, mappings: S.mappings, server: S.server, account: S.account, agent_url: location.origin } });
    if (r.totp && !S.totp) { S.totp = true; paint(); $("#tc").focus(); }
    if (!r.ok) { $("#e").textContent = tm(r.error); $("#next").disabled = false; $("#next").textContent = t("Terminer"); return; }
    done(r.torznab);
  };
  paint();
}

function done(tz) {
  app.innerHTML = `<section class="card narrow" style="max-width:600px">
    <h1>${t("C'est fait")}</h1>
    <p>${t("Ton agent est inscrit et commence à envoyer ton catalogue. Dernière étape : ajouter potarr comme indexer dans Radarr et Sonarr.")}</p>
    <p class="small muted">${t("Radarr / Sonarr → Réglages → Indexeurs → + → Torznab. Ton client de téléchargement reste ton qBittorrent habituel.")}</p>
    <label>URL</label><div class="keybox"><span class="mono">${esc(tz.url)}</span><button class="sm" data-copy="${esc(tz.url)}">${t("Copier")}</button></div>
    <label>${t("Clé API")}</label><div class="keybox"><span class="mono">${esc(tz.api_key)}</span><button class="sm" data-copy="${esc(tz.api_key)}">${t("Copier")}</button></div>
    <button class="primary" id="go">${t("Voir le tableau de bord")}</button></section>`;
  bindCopy();
  $("#go").onclick = boot;
}

/* ------------------------------------------------------------------ vues */
const views = {};
let timer = null;
/* Chaque page a son adresse (#page/détail) : Retour, Suivant et le rechargement s'y retrouvent.
   L'historique garde aussi la hauteur de défilement et la page d'où l'on vient. */
let turn = 0;
const live = () => { const n = turn; return () => n === turn; };  // faux si une autre page a été ouverte entre-temps
const here = () => location.hash.slice(1);
history.scrollRestoration = "manual";
function render(path, y = 0) {
  let name = path.split("/")[0];
  if (!views[name]) { name = path = "home"; history.replaceState(history.state, "", `#${path}`); }
  const n = ++turn;
  clearTimeout(timer);
  nav.querySelectorAll("[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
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
addEventListener("popstate", (e) => { if (!nav.hidden) render(here() || "home", e.state?.y || 0); });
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
  const which = UPD.agent ? "agent" : "";
  $("#upd").hidden = !which;
  if (which) { $("#upd").textContent = t("Mise à jour v{v}", { v: UPD.agent }); $("#upd").onclick = () => show("settings/info"); }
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

const SERVICES = { radarr: "Radarr", sonarr: "Sonarr", qbittorrent: "qBittorrent" };
/* Date et heure locales, avec l'âge en infobulle. */
const when = (ts) => `<span title="${esc(ago(ts))}">${new Date(ts * 1000).toLocaleString(document.documentElement.lang || undefined, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</span>`;
const pageNav = (d) => d.pages < 2 ? "" : `<div class="row tight" style="margin-top:1rem"><button class="sm" data-page="${d.page - 1}" ${d.page < 2 ? "disabled" : ""}>←</button><span class="small muted">${t("Page {a} sur {b}", { a: d.page, b: d.pages })}</span><button class="sm" data-page="${d.page + 1}" ${d.page >= d.pages ? "disabled" : ""}>→</button></div>`;
const options = (list, sel) => list.map(([v, l]) => `<option value="${v}" ${v === sel ? "selected" : ""}>${l}</option>`).join("");
const KIND = { seed: N_("Seed pour un pote"), download: N_("Téléchargement"), add: N_("Ajout"), remove: N_("Retrait") };
const eventRow = (x) => `<li><div style="flex:1;min-width:14rem"><div class="rel">${esc(tm(x.name))}</div><div class="meta">${t(KIND[x.kind] || x.kind)} · ${when(x.at)}${x.detail ? ` · <span class="${x.state === "failed" ? "err" : ""}">${esc(tm(x.detail))}</span>` : ""}</div></div>
  <span class="pill ${x.state === "done" ? "on" : x.state === "failed" ? "off" : "wait"}">${x.state === "done" ? t("fait") : x.state === "failed" ? t("échec") : t("en cours")}</span></li>`;
views.history = async () => {
  let page = 1, turn = 0;
  app.innerHTML = `<h1>${t("Historique")}</h1><section class="card"><p class="small muted" id="hist-help"></p>
    <div class="row tight filters"><select id="hist-kind" aria-label="${t("Type")}">${options([["", t("Tout")], ...Object.entries(KIND).map(([k, l]) => [k, t(l)])], "")}</select>
    <label class="check"><input type="checkbox" id="hist-failed"> ${t("Seulement les échecs")}</label><button class="sm ghost" id="hist-again">${t("Actualiser")}</button></div>
    <div id="hist-list"></div></section>`;
  const load = async () => {
    const n = ++turn, d = await api(`/api/history?${new URLSearchParams({ page, kind: $("#hist-kind").value, failed: $("#hist-failed").checked ? "1" : "" })}`);
    if (n !== turn || !$("#hist-list")) return;
    $("#hist-help").textContent = t("Ce que cet agent a fait. Gardé {n} jours.", { n: d.keep_days });
    $("#hist-list").innerHTML = d.items.length ? `<ul class="list">${d.items.map(eventRow).join("")}</ul>${pageNav(d)}` : `<p class="muted">${t("Rien pour l'instant.")}</p>`;
    app.querySelectorAll("[data-page]").forEach((b) => (b.onclick = () => { page = +b.dataset.page; go(); }));
  };
  const go = () => load().catch((e) => { if ($("#hist-list")) $("#hist-list").innerHTML = `<p class="err">${esc(e.message)}</p>`; });
  $("#hist-kind").onchange = $("#hist-failed").onchange = () => { page = 1; go(); };
  $("#hist-again").onclick = go;
  await load();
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
views.home = async () => {
  const ok = live(), s = await api("/api/status");
  if (!ok()) return;
  const svc = (k, label) => k in s.services ? `<span class="pill ${s.services[k] ? "on" : "off"}">${label}</span>` : "";
  const p = s.prepare;
  const ready = Math.max(0, s.counts.total - s.counts.needed);
  const pct = p.size ? Math.min(100, (p.done / p.size) * 100) : 0;
  app.innerHTML = `
    <section class="card">
      <div class="row between tight"><h1 style="margin:0">${esc(s.username)}</h1>
        <span class="pill ${s.server.ok ? "on" : s.server.ok === false ? "off" : ""}">${s.server.ok ? t("serveur joignable") : s.server.ok === false ? t("serveur injoignable") : t("connexion…")}</span></div>
      <p class="meta" style="margin-top:.4rem"><a href="${esc(s.server.url)}" target="_blank" rel="noopener">${t("Ouvrir le serveur potarr ↗")}</a> <span class="muted">${esc(s.server.url)}</span> ${s.server.error ? `· <span class="err">${esc(tm(s.server.error))}</span>` : ""}</p>
      <div class="row tight">${svc("radarr", "Radarr")} ${svc("sonarr", "Sonarr")} ${svc("qbittorrent", "qBittorrent")}<button class="sm ghost" id="recheck">${t("Retester")}</button></div>
      ${s.port && s.port.state !== "unknown" ? `<p class="small ${s.port.state === "closed" ? "err" : "muted"}" style="margin:.6rem 0 0">${portPill(s.port)} ${portWhy(s.port)}</p>` : ""}
      ${Object.entries(s.service_errors || {}).map(([k, m]) => `<p class="err" style="margin:.6rem 0 0">${esc(SERVICES[k])} : ${esc(tm(m))} · <a href="#settings/connections" data-goto="settings/connections">${t("Modifier la connexion")}</a></p>`).join("")}
    </section>
    ${(s.paths || []).length ? `<section class="card"><h2 class="err" style="margin-top:0">${t("L'agent ne voit plus certains dossiers")}</h2>
      ${s.paths.map((x) => `<p class="small"><span class="mono">${esc(x.root)}</span><br>${pathReason(x)}</p>`).join("")}
      <a href="#settings/sharing" data-goto="settings/sharing">${t("Voir comment corriger")}</a></section>` : ""}
    <section class="card">
      <div class="row between tight"><h2 style="margin:0">${t("Ce que je partage")}</h2><button class="sm" id="sync">${t("Synchroniser maintenant")}</button></div>
      <div class="stats" style="margin-top:.75rem">
        <div class="stat"><b>${s.counts.movies}</b><span>${t("films")}</span></div>
        <div class="stat"><b>${s.counts.episodes}</b><span>${t("épisodes")}</span></div>
        <div class="stat"><b>${ready}</b><span>${t("prêts à partager")}</span></div>
        <div class="stat"><b>${s.seeding}</b><span>${t("en seed pour un pote")}</span></div>
      </div>
      <p class="small muted" style="margin-top:.75rem">${t("Synchronisé {when}", { when: ago(s.last_sync) })}${s.sync_error ? ` · <span class="err">${esc(tm(s.sync_error))}</span>` : ""}</p>
    </section>
    <section class="card">
      <h2>${t("Préparation")}</h2>
      ${s.index.error ? `<p class="warn small">${t("En pause : qBittorrent ne répond pas. La préparation reprendra toute seule.")}</p>` : ""}
      ${p.current ? `<p class="small">${esc(p.current)}</p><div class="bar"><span style="width:${pct}%"></span></div>
        <p class="meta">${fmtSize(p.done)} / ${fmtSize(p.size)} · ${fmtSize(p.rate)}/s${s.hashing.max_mbps ? " · " + t("limité à {n} Mo/s (Réglages)", { n: s.hashing.max_mbps }) : ""}</p>` : ""}
      <p class="small muted">${p.queue ? tn(p.queue, "{n} fichier en attente", "{n} fichiers en attente") + (p.priority ? t(", dont {n} demandé(s) par des potes (traités en premier)", { n: p.priority }) : "") + ". " : s.counts.needed ? "" : t("Tout est prêt.") + " "}${t("Depuis le démarrage : {exported} repris de qBittorrent sans calcul", { exported: p.exported })}${p.packs ? " " + t("(dont {n} dans des packs de saison)", { n: p.packs }) : ""}, ${tn(p.hashed, "{n} haché", "{n} hachés")}.</p>
      ${Object.keys(p.reasons || {}).length ? `<details class="small"><summary class="muted">${t("Pourquoi certains fichiers doivent être hachés")}</summary><ul class="list">${Object.entries(p.reasons).sort((a, b) => b[1] - a[1]).map(([k, v]) => `<li><span>${esc(tm(k))}</span><span class="meta">${v}</span></li>`).join("")}</ul>
        <p class="small muted">${t("« Absent de qBittorrent » : le torrent d'origine n'y est plus (supprimé après import, ou fichier ajouté à la main). Seuls ceux-là demandent un vrai calcul.")}</p></details>` : ""}
      <p class="small muted">${s.index.torrents ? t("{torrents} torrents terminés de qBittorrent examinés, {files} fichiers reconnus dans ta bibliothèque.", { torrents: s.index.torrents, files: s.index.files }) : s.index.error ? `<span class="err">${esc(tm(s.index.error))}</span>` : ""}</p>
    </section>
    <section class="card" id="torznab"><h2>${t("Brancher Radarr et Sonarr")}</h2>
      ${s.torznab.changed ? `<p class="warn small"><b>${t("La clé ou l'adresse a changé sur le serveur.")}</b> ${t("Recopie celles-ci dans Radarr et Sonarr (ou Prowlarr) : avec les anciennes, ils peuvent ne plus rien trouver chez tes potes.")}</p>` : ""}
      <p class="small muted">${t("Indexeurs → + → Torznab, avec :")}</p>
      <div class="keybox"><span class="mono">${esc(s.torznab.url)}</span><button class="sm" data-copy="${esc(s.torznab.url)}">${t("Copier")}</button></div>
      <div class="keybox"><span class="mono">${esc(s.torznab.api_key)}</span><button class="sm" data-copy="${esc(s.torznab.api_key)}">${t("Copier")}</button></div>
      <div class="row tight">${s.torznab.changed ? `<button class="sm primary" id="tz-done">${t("C'est fait")}</button>` : ""}<a class="small" href="${esc(s.server.url)}/#account/arr" target="_blank" rel="noopener">${t("Régénérer la clé sur le serveur ↗")}</a></div>
    </section>
    ${s.recent.length ? `<section class="card"><div class="row between tight"><h2 style="margin:0">${t("Demandes récentes")}</h2><a href="#history" data-goto="history">${t("Tout l'historique")}</a></div><ul class="list">${s.recent.map(eventRow).join("")}</ul></section>` : ""}
    ${s.errors.length ? `<section class="card"><h2>${t("Derniers problèmes")}</h2><ul class="list">${s.errors.map((e) => `<li><span class="small err">${esc(tm(e.msg))}</span><span class="meta">${ago(e.at)}</span></li>`).join("")}</ul></section>` : ""}`;
  bindCopy();
  app.querySelectorAll("[data-goto]").forEach((el) => (el.onclick = (e) => { e.preventDefault(); show(el.dataset.goto); }));
  $("#recheck").onclick = async (e) => { clearTimeout(timer); e.target.disabled = true; e.target.textContent = t("Test…"); await api("/api/services/check", { method: "POST" }).catch(() => {}); if (location.hash === "#home") views.home(); };
  // Agents installés avant que cette adresse existe : on la renseigne depuis le navigateur.
  if (!s.agent_url) api("/api/settings", { method: "POST", body: { agent_url: location.origin } }).catch(() => {});
  if ($("#tz-done")) $("#tz-done").onclick = async () => { await api("/api/torznab/done", { method: "POST" }); clearTimeout(timer); views.home(); };
  $("#sync").onclick = async () => { await api("/api/sync", { method: "POST" }); $("#sync").textContent = t("Lancée"); };
  timer = setTimeout(() => { if (location.hash === "#home" || !location.hash) views.home().catch(() => {}); }, 5000);
};

/* Connexions : chaque service se teste et s'enregistre séparément, après un test réussi. */
function connections(s) {
  const field = (n, k, label, val, type = "text") => `<label>${label}<input data-f="${k}" id="c-${n}-${k}" type="${type}" value="${esc(val || "")}" autocomplete="off"></label>`;
  const card = (n, label, on, inner) => `<details class="conn" data-conn="${n}"><summary><b>${label}</b> <span class="pill" data-pill></span></summary>
      ${inner}<div class="roots"></div><p class="small warn" data-warn></p>
      <div class="row tight"><button class="sm" data-act="test">${t("Tester")}</button><button class="sm primary" data-act="save">${t("Tester et enregistrer")}</button><span class="small" data-res></span></div></details>`;
  const arrCard = (n, label) => card(n, label, s[n].enabled, `<label class="check"><input type="checkbox" data-f="enabled" ${s[n].enabled ? "checked" : ""}> ${t("J'utilise {app}", { app: label })}</label>
      <div class="grid2">${field(n, "url", "URL", s[n].url)}${field(n, "api_key", t("Clé API"), s[n].api_key, "password")}</div>`);
  const useKey = !!s.qbit.api_key;
  return `<section class="card" id="conns" data-tab="connections"><h2>${t("Connexions")}</h2>
    <p class="small muted">${t("Rien n'est enregistré si le test échoue : ta configuration actuelle reste en place.")}</p>
    ${arrCard("radarr", "Radarr")}${arrCard("sonarr", "Sonarr")}
    ${card("qbittorrent", "qBittorrent", true, `${field("qbittorrent", "url", t("URL de l'interface web"), s.qbit.url)}
      <label class="check"><input type="checkbox" data-f="use_key" ${useKey ? "checked" : ""}> ${t("Utiliser une clé API (qBittorrent 5.2 et plus)")}</label>
      <div class="grid2" data-mode="pwd" ${useKey ? "hidden" : ""}>${field("qbittorrent", "username", t("Utilisateur"), s.qbit.username)}${field("qbittorrent", "password", t("Mot de passe"), s.qbit.password, "password")}</div>
      <div data-mode="key" ${useKey ? "" : "hidden"}>${field("qbittorrent", "api_key", t("Clé API"), s.qbit.api_key, "password")}</div>`)}
    ${card("seerr", t("Seerr (facultatif)"), true, `<p class="small muted">${t("L'adresse seule suffit pour avoir un lien « Seerr » sur chaque fiche du serveur.")} ${t("Ajoute la clé API pour pouvoir y faire passer tes ajouts (onglet Ajouts). Vide l'adresse pour ne plus l'utiliser.")}</p>
      <div class="grid2">${field("seerr", "url", t("Adresse de Seerr"), s.seerr.url)}${field("seerr", "api_key", t("Clé API (Seerr → Réglages → Général)"), s.seerr.api_key, "password")}</div>`)}
    ${card("server", t("Serveur potarr"), true, field("server", "url", t("Adresse du serveur"), s.server.url))}</section>`;
}
function viaState(ready) {
  $("#via").disabled = !ready; $("#via-how").hidden = ready;
  if (!ready) $("#via").checked = false;
}
function bindConnections(status, s) {
  const pill = (el, on, text) => { const p = el.querySelector("[data-pill]"); p.className = `pill ${on === true ? "on" : on === false ? "off" : ""}`; p.textContent = text; };
  app.querySelectorAll("[data-conn]").forEach((el) => {
    const n = el.dataset.conn, q = (x) => el.querySelector(x), res = q("[data-res]");
    const state = n === "server" ? status.server.ok : status.services[n];
    if (n === "seerr") pill(el, undefined, s.seerr.url ? t("configuré") : t("non utilisé"));
    else pill(el, state ?? undefined, state === true ? t("joignable") : state === false ? t("injoignable") : t("non utilisé"));
    const why = n === "server" ? status.server.error : (status.service_errors || {})[n];
    if (why) { el.open = true; res.className = "small err"; res.textContent = tm(why); }
    const mode = q('[data-f="use_key"]');
    if (mode) mode.onchange = () => { q('[data-mode="pwd"]').hidden = mode.checked; q('[data-mode="key"]').hidden = !mode.checked; };
    el.querySelectorAll("[data-act]").forEach((b) => (b.onclick = async () => {
      const body = { save: b.dataset.act === "save" };
      el.querySelectorAll("[data-f]").forEach((i) => { body[i.dataset.f] = i.type === "checkbox" ? i.checked : i.value; });
      const boxes = [...el.querySelectorAll("[data-root]")];
      if (boxes.length) body.root_folders = boxes.filter((x) => x.checked).map((x) => x.dataset.root);
      const btns = el.querySelectorAll("[data-act]"); btns.forEach((x) => (x.disabled = true));
      res.className = "small muted"; res.textContent = t("Test…");
      const r = await api(`/api/services/${n}`, { method: "POST", body }).catch((e) => ({ ok: false, error: e.message }));
      btns.forEach((x) => (x.disabled = false));
      res.className = r.ok ? "small ok" : "small err";
      res.textContent = !r.ok ? tm(r.error) : r.disabled ? t("Désactivé") : r.saved ? `${r.version} · ${t("Enregistré")}` : r.version;
      q("[data-warn]").textContent = tm(r.warning || "");
      if (r.root_folders) q(".roots").innerHTML = `<p class="small muted" style="margin-bottom:.4rem">${t("Dossiers à partager")}</p>` + r.root_folders.map((p) => `<label class="check"><input type="checkbox" data-root="${esc(p)}" ${r.chosen.includes(p) ? "checked" : ""}> <span class="mono">${esc(p)}</span></label>`).join("");
      if (n === "seerr" && (r.saved || r.disabled)) {
        if (r.disabled) { q('[data-f="url"]').value = ""; q('[data-f="api_key"]').value = ""; }
        viaState(!!(q('[data-f="url"]').value.trim() && q('[data-f="api_key"]').value));
      }
      if (r.saved) { if (n === "seerr") pill(el, undefined, t("configuré")); else pill(el, true, t("joignable")); } else if (r.disabled) pill(el, undefined, t("non utilisé"));
    }));
  });
}

views.settings = async () => {
  const ok = live(), [{ settings: s }, status, sec] = await Promise.all([api("/api/settings"), api("/api/status"), api("/api/account/2fa")]);
  if (!ok()) return;
  let maps = s.paths.mappings || [];
  const m = maps[0] || {};
  app.innerHTML = `<h1>${t("Réglages")}</h1>
    ${tabBar([["connections", t("Connexions")], ["sharing", t("Partage")], ["adding", t("Ajouts")], ["general", t("Général")], ["security", t("Sécurité")], ["info", t("Informations")]])}
    <section class="card" data-tab="general"><h2>${t("Interface")}</h2>
      <label>${t("Langue")}<select id="lang">${langOptions()}</select></label>
      <p class="small muted">${t("Une langue manque ? Les traductions sont de simples fichiers, voir le dépôt GitHub.")}</p></section>
    ${connections(s)}
    <section class="card" data-tab="sharing"><h2>${t("Seed pour les potes")}</h2>
      <label>${t("Retirer un torrent de qBittorrent après (jours sans activité)")}<input id="idle" type="number" min="1" max="90" value="${s.seeding.idle_days}"></label>
      <p class="small muted">${t("Seuls les torrents ajoutés par potarr sont retirés, et jamais leurs fichiers.")}</p></section>
    <section class="card" data-tab="sharing"><h2>${t("Préparation des fichiers")}</h2>
      <label class="check"><input type="checkbox" id="hon" ${s.hashing.enabled ? "checked" : ""}> ${t("Hacher les fichiers qui ne sont plus dans qBittorrent")}</label>
      <label>${t("Débit maximal de lecture (Mo/s, 0 = illimité)")}<input id="mbps" type="number" min="0" value="${s.hashing.max_mbps}"></label>
      <p class="small muted">${t("Sur des disques mécaniques, une limite évite de gêner Plex pendant le premier passage.")}</p>
      <label>${t("Synchroniser le catalogue toutes les (minutes)")}<input id="sync" type="number" min="5" value="${s.sync_minutes}"></label></section>
    <section class="card" data-tab="adding"><h2>${t("Ajouts depuis le catalogue")}</h2>
      <p class="small muted">${t("Le bouton « Ajouter à Radarr / Sonarr » d'une fiche du serveur passe par cet agent. Choisis où vont les ajouts.")}</p>
      <div id="arr-opts" class="small muted">${t("Chargement des profils…")}</div>
        <label class="check"><input type="checkbox" id="via" ${s.adding.via_seerr ? "checked" : ""}> ${t("Faire passer les ajouts par Seerr (Overseerr / Jellyseerr)")}</label>
        <p class="small muted">${t("Seerr applique alors ses propres règles (approbation, serveur, profil).")} <span id="via-how">${t("Pour l'activer, renseigne l'adresse et la clé API de Seerr dans l'onglet Connexions.")}</span></p></section>
    <section class="card" data-tab="general"><h2>${t("Adresse de cet agent")}</h2>
      <p class="small muted">${t("Sert au lien « Mon agent » sur le site du serveur. Remplie automatiquement à l'installation.")}</p>
      <label>${t("Adresse")}<input id="aurl" placeholder="http://192.168.1.10:7677" value="${esc(s.agent_url || "")}"></label></section>
    <section class="card" data-tab="general"><h2>${t("Boutons « Ouvrir dans Radarr / Sonarr »")}</h2>
      <p class="small muted">${t("Sur les fiches du serveur, pour les titres que tu as déjà. Laisse vide si l'adresse des connexions s'ouvre aussi dans ton navigateur ; remplis si c'est un nom de conteneur ou localhost, ou pour passer par ton adresse publique.")}</p>
      <div class="grid2"><label>${t("Adresse de {app}", { app: "Radarr" })}<input id="lradarr" placeholder="${esc(s.radarr.url)}" value="${esc(s.links.radarr)}"></label>
      <label>${t("Adresse de {app}", { app: "Sonarr" })}<input id="lsonarr" placeholder="${esc(s.sonarr.url)}" value="${esc(s.links.sonarr)}"></label></div></section>
    <section class="card" data-tab="sharing"><h2>${t("Accès aux fichiers")}</h2><div id="paths" data-idle="1"></div></section>
    <section class="card" data-tab="sharing"><h2>${t("Chemins")}</h2>
      <p class="small muted">${t("Seulement si qBittorrent voit tes fichiers sous un autre chemin que l'agent.")}</p>
      <div class="grid2"><label>${t("Chemin côté agent")}<input id="mf" value="${esc(m.from || "")}"></label><label>${t("Chemin côté qBittorrent")}<input id="mt" value="${esc(m.to || "")}"></label></div><div id="mrest">${otherMappings(maps)}</div></section>
    ${ssoCard(sec, status, s.agent_url || location.origin)}
    ${totpCard(sec.totp, sec.recovery_left, agentTotpNote(sec.totp, status.server_totp))}
    ${infoCard([[t("Version de l'agent"), $("#ver").textContent.slice(1), "agent"]])}
    <div id="savebar"><p class="err" id="e"></p><div class="row"><button class="primary" id="save">${t("Enregistrer")}</button><span id="ok" class="small ok"></span></div></div>`;
  // Les connexions s'enregistrent une par une, après leur test ; un seul bouton vaut pour les autres onglets.
  bindTabs("settings", (id) => { $("#savebar").hidden = ["connections", "security", "info"].includes(id); });
  $("#lang").onchange = async (e) => { await setLang(e.target.value); show("settings/general"); };
  bindConnections(status, s);
  pathsPanel($("#paths"), {
    check: () => api("/api/paths"),
    solve: (text) => api("/api/paths/solve", { method: "POST", body: { text } }),
    onMappings: (list) => { maps = list; showMappings(list); },
  });
  bindTotp(sec.totp, () => show("settings/security"));
  bindSso(sec.sso, () => show("settings/security"));
  viaState(!!(s.seerr.url && s.seerr.api_key));
  bindCopy();
  const opts = await api("/api/arr-options").catch(() => ({}));
  const block = (name, label) => {
    const o = opts[name];
    if (!o) return "";
    if (o.error) return `<p class="err">${label} : ${esc(tm(o.error))}</p>`;
    const prof = s.adding[`${name}_profile`], root = s.adding[`${name}_root`];
    return `<div class="grid2"><label>${t("Profil {app}", { app: label })}<select id="${name}-p">${o.profiles.map((x) => `<option value="${x.id}" ${x.id === prof ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>
      <label>${t("Dossier {app}", { app: label })}<select id="${name}-r">${o.roots.map((x) => `<option ${x === root ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label></div>`;
  };
  $("#arr-opts").className = "";
  $("#arr-opts").innerHTML = block("radarr", "Radarr") + block("sonarr", "Sonarr") || `<p class="small muted">${t("Ni Radarr ni Sonarr configuré.")}</p>`;
  const val = (id) => ($(id) ? $(id).value : "");
  $("#save").onclick = async () => {
    $("#e").textContent = ""; $("#ok").textContent = "";
    try {
      await api("/api/settings", { method: "POST", body: {
        seeding: { idle_days: +$("#idle").value }, hashing: { enabled: $("#hon").checked, max_mbps: +$("#mbps").value },
        sync_minutes: +$("#sync").value, paths: { mappings: readMappings(maps) },
        adding: { radarr_profile: +val("#radarr-p") || 0, radarr_root: val("#radarr-r"), sonarr_profile: +val("#sonarr-p") || 0, sonarr_root: val("#sonarr-r"), via_seerr: $("#via").checked },
        agent_url: $("#aurl").value.trim(),
        links: { radarr: $("#lradarr").value.trim(), sonarr: $("#lsonarr").value.trim() },
      } });
      $("#ok").textContent = t("Enregistré");
    } catch (e) { $("#e").textContent = e.message; }
  };
};

(async () => {
  await loadLangs();
  await setLang(pickLang(), false);
  boot();
})();
