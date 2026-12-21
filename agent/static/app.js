/* potarr — interface de l'agent. JS sans dépendance. */
const $ = (s, r = document) => r.querySelector(s);
const app = $("#app");
const nav = $("#nav");

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, credentials: "same-origin", ...opts, body: opts.body ? JSON.stringify(opts.body) : undefined });
  let data = {};
  try { data = await res.json(); } catch (_) { /* vide */ }
  if (!res.ok && !("ok" in data)) throw Object.assign(new Error(data.error || `HTTP ${res.status}`), data);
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
const fmtSize = (b) => { if (!b) return "0 o"; const u = ["o", "Ko", "Mo", "Go", "To"]; const i = Math.min(4, Math.floor(Math.log(b) / Math.log(1024))); return `${(b / 1024 ** i).toFixed(i > 1 ? 1 : 0)} ${u[i]}`; };
const ago = (ts) => { if (!ts) return "jamais"; const m = Math.round((Date.now() / 1000 - ts) / 60); return m < 1 ? "à l'instant" : m < 60 ? `il y a ${m} min` : m < 1440 ? `il y a ${Math.round(m / 60)} h` : `il y a ${Math.round(m / 1440)} j`; };
const onEnter = (el, fn) => { el.onkeydown = (e) => { if (e.key === "Enter") fn(); }; };
async function copyText(text) {
  try { if (window.isSecureContext && navigator.clipboard) { await navigator.clipboard.writeText(text); return true; } } catch (_) { /* repli */ }
  const ta = document.createElement("textarea"); ta.value = text; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;top:0;left:0;opacity:0";
  document.body.appendChild(ta); ta.focus(); ta.select(); ta.setSelectionRange(0, text.length);
  let ok = false; try { ok = document.execCommand("copy"); } catch (_) { ok = false; } ta.remove(); return ok;
}
const bindCopy = () => app.querySelectorAll("[data-copy]").forEach((b) => (b.onclick = async () => { b.textContent = (await copyText(b.dataset.copy)) ? "Copié" : "Sélectionne et copie"; }));

/* ------------------------------------------------------------------ boot */
async function boot() {
  const st = await api("/api/state");
  if (st.version) $("#ver").textContent = `v${st.version}`;
  if (!st.configured) return wizard();
  if (!st.authenticated) return login();
  nav.hidden = false;
  show(location.hash.slice(1) || "home");
}

function login() {
  nav.hidden = true;
  app.innerHTML = `<section class="card narrow"><h1>Connexion</h1>
    <p class="muted small">Le même identifiant et mot de passe que sur le serveur potarr.</p>
    <label>Identifiant<input id="u" autocomplete="username"></label>
    <label>Mot de passe<input id="p" type="password" autocomplete="current-password"></label>
    <p class="err" id="e"></p><button class="primary" id="go">Se connecter</button></section>`;
  const go = async () => {
    try { await api("/api/login", { method: "POST", body: { username: $("#u").value, password: $("#p").value } }); boot(); }
    catch (e) { $("#e").textContent = e.message; }
  };
  $("#go").onclick = go; onEnter($("#p"), go); $("#u").focus();
}
$("#logout").onclick = async () => { await api("/api/logout", { method: "POST" }); location.hash = ""; boot(); };

/* ------------------------------------------------------------- assistant */
function wizard() {
  nav.hidden = true;
  const S = {
    radarr: { enabled: false, url: "", api_key: "", root_folders: [], available: [], ok: false },
    sonarr: { enabled: false, url: "", api_key: "", root_folders: [], available: [], ok: false },
    qbit: { url: "", username: "", password: "", api_key: "", useKey: false, ok: false },
    pathsOk: false, mappings: [],
    server: { url: "", invite: "", ok: false },
    account: { username: "", password: "", agent_name: "" },
  };
  const titles = ["Radarr", "Sonarr", "qBittorrent", "Fichiers", "Serveur", "Compte"];
  let step = 0;

  const arrStep = (name, label, port) => {
    const s = S[name];
    return {
      html: () => `<h1>${label}</h1>
        <p class="muted">Facultatif, mais il faut au moins Radarr ou Sonarr. La clé est dans ${label} → Réglages → Général.</p>
        <label class="check"><input type="checkbox" id="on" ${s.enabled ? "checked" : ""}> J'utilise ${label}</label>
        <div id="form" ${s.enabled ? "" : "hidden"}>
          <label>URL<input id="url" placeholder="http://192.168.1.10:${port}" value="${esc(s.url)}"></label>
          <label>Clé API<input id="key" type="password" value="${esc(s.api_key)}"></label>
          <div class="row tight"><button class="sm" id="test">Tester la connexion</button><span id="res" class="small"></span></div>
          <div id="roots" style="margin-top:1rem"></div>
        </div>`,
      bind: () => {
        const paintRoots = () => {
          $("#roots").innerHTML = s.ok ? `<h2>Dossiers à partager</h2><p class="small muted">Décoche ce que tu ne veux pas partager : il restera invisible pour tes potes.</p>` +
            s.available.map((r) => `<label class="check"><input type="checkbox" data-root="${esc(r.path)}" ${s.root_folders.includes(r.path) ? "checked" : ""}> <span class="mono">${esc(r.path)}</span></label>`).join("") : "";
          $("#roots").onchange = () => { s.root_folders = [...app.querySelectorAll("[data-root]:checked")].map((i) => i.dataset.root); };
        };
        $("#on").onchange = () => { s.enabled = $("#on").checked; $("#form").hidden = !s.enabled; };
        $("#url").oninput = () => { s.url = $("#url").value.trim(); s.ok = false; };
        $("#key").oninput = () => { s.api_key = $("#key").value.trim(); s.ok = false; };
        $("#test").onclick = async () => {
          $("#res").className = "small muted"; $("#res").textContent = "Test…";
          const r = await api("/api/setup/arr", { method: "POST", body: { url: s.url, api_key: s.api_key } });
          if (r.ok) {
            s.ok = true; s.available = r.root_folders;
            if (!s.root_folders.length) s.root_folders = r.root_folders.map((x) => x.path);
            $("#res").className = "small ok"; $("#res").textContent = `${r.app} ${r.version}`;
          } else { s.ok = false; $("#res").className = "small err"; $("#res").textContent = r.error; }
          paintRoots();
        };
        paintRoots();
      },
      check: () => {
        if (s.enabled && !s.ok) return `Teste la connexion à ${label} avant de continuer`;
        if (s.enabled && !s.root_folders.length) return "Choisis au moins un dossier à partager";
        if (name === "sonarr" && !S.radarr.enabled && !S.sonarr.enabled) return "Il faut au moins Radarr ou Sonarr";
      },
    };
  };

  const steps = [
    arrStep("radarr", "Radarr", 7878),
    arrStep("sonarr", "Sonarr", 8989),
    {
      html: () => `<h1>qBittorrent</h1>
        <p class="muted">Obligatoire : c'est lui qui seede quand un pote demande un de tes fichiers, et qui télécharge ce que tu prends chez eux.</p>
        <label>URL de l'interface web<input id="url" placeholder="http://192.168.1.10:8080" value="${esc(S.qbit.url)}"></label>
        <label class="check"><input type="checkbox" id="mode" ${S.qbit.useKey ? "checked" : ""}> Utiliser une clé API (qBittorrent 5.2 et plus)</label>
        <div id="up" ${S.qbit.useKey ? "hidden" : ""} class="grid2">
          <label>Utilisateur<input id="usr" value="${esc(S.qbit.username)}" autocomplete="off"></label>
          <label>Mot de passe<input id="pwd" type="password" value="${esc(S.qbit.password)}" autocomplete="off"></label>
        </div>
        <label id="kw" ${S.qbit.useKey ? "" : "hidden"}>Clé API<input id="key" type="password" value="${esc(S.qbit.api_key)}"></label>
        <div class="row tight"><button class="sm" id="test">Tester la connexion</button><span id="res" class="small"></span></div>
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
          $("#res").className = "small muted"; $("#res").textContent = "Test…";
          const body = { url: S.qbit.url, ...(S.qbit.useKey ? { api_key: S.qbit.api_key } : { username: S.qbit.username, password: S.qbit.password }) };
          const r = await api("/api/setup/qbit", { method: "POST", body });
          S.qbit.ok = !!r.ok;
          $("#res").className = r.ok ? "small ok" : "small err"; $("#res").textContent = r.ok ? `qBittorrent ${r.version}` : r.error;
          $("#warn").textContent = r.warning || "";
        };
      },
      check: () => { if (!S.qbit.ok) return "Teste la connexion à qBittorrent avant de continuer"; },
    },
    {
      html: () => `<h1>Accès aux fichiers</h1>
        <p class="muted">L'agent doit lire tes fichiers au même chemin que Radarr et Sonarr. On vérifie sur un vrai fichier de chaque dossier.</p>
        <button id="test">Vérifier l'accès aux fichiers</button><div id="res" class="small" style="margin-top:.75rem"></div>
        <details ${S.mappings.length ? "open" : ""}><summary>qBittorrent voit mes fichiers sous un autre chemin</summary>
          <p class="small muted">Inutile si qBittorrent, Radarr et Sonarr montent tous le même dossier au même endroit (le cas classique). Sinon : chemin vu par l'agent → chemin vu par qBittorrent.</p>
          <div class="grid2"><label>Chemin côté agent<input id="mf" placeholder="/data" value="${esc((S.mappings[0] || {}).from || "")}"></label>
          <label>Chemin côté qBittorrent<input id="mt" placeholder="/downloads" value="${esc((S.mappings[0] || {}).to || "")}"></label></div>
        </details>`,
      bind: () => {
        $("#test").onclick = async () => {
          $("#res").innerHTML = '<span class="muted">Vérification…</span>';
          const r = await api("/api/setup/paths", { method: "POST", body: { radarr: S.radarr, sonarr: S.sonarr } });
          S.pathsOk = !!r.ok;
          $("#res").innerHTML = (r.results || []).map((x) => `<p class="${x.state === "ok" ? "ok" : x.state === "empty" ? "warn" : "err"}">${esc(x.root)} — ${esc(x.detail)}</p>`).join("") || '<p class="muted">Rien à vérifier.</p>';
        };
      },
      collect: () => { const f = $("#mf").value.trim(), t = $("#mt").value.trim(); S.mappings = f && t ? [{ from: f, to: t }] : []; },
      check: () => { if (!S.pathsOk) return "Lance la vérification et corrige les dossiers en rouge"; },
    },
    {
      html: () => `<h1>Serveur potarr</h1>
        <p class="muted">L'adresse et le code d'invitation que t'a donnés la personne qui héberge le serveur. Le code ne sert qu'une fois.</p>
        <p class="small muted">Tu as déjà un compte sur ce serveur (réinstallation, nouvelle machine, hébergeur du serveur) ? Laisse le code vide : tu mettras ton identifiant et ton mot de passe existants à l'étape suivante.</p>
        <label>Adresse du serveur<input id="url" placeholder="https://potarr.exemple.ch" value="${esc(S.server.url)}"></label>
        <label>Code d'invitation<input id="inv" placeholder="XXXX-XXXX-XXXX-XXXX" value="${esc(S.server.invite)}" style="text-transform:uppercase"></label>
        <div class="row tight"><button class="sm" id="test">Vérifier</button><span id="res" class="small"></span></div>`,
      bind: () => {
        $("#url").oninput = () => { S.server.url = $("#url").value.trim().replace(/\/+$/, ""); S.server.ok = false; };
        $("#inv").oninput = () => { S.server.invite = $("#inv").value.trim().toUpperCase(); S.server.ok = false; };
        $("#test").onclick = async () => {
          $("#res").className = "small muted"; $("#res").textContent = "Vérification…";
          const r = await api("/api/setup/server", { method: "POST", body: { url: S.server.url, invite: S.server.invite } });
          S.server.ok = !!r.ok;
          $("#res").className = r.ok ? "small ok" : "small err"; $("#res").textContent = r.ok ? (S.server.invite ? `${r.name} répond, code valide` : `${r.name} répond (compte existant)`) : r.error;
        };
      },
      check: () => { if (!S.server.ok) return "Vérifie l'adresse et le code avant de continuer"; },
    },
    {
      html: () => `<h1>Ton compte</h1>
        ${S.server.invite ? `<p class="muted">Il te servira à te connecter au catalogue du serveur et à cet agent. Le compte n'est créé qu'en cliquant sur Terminer, une fois tout le reste validé.</p>`
          : `<p class="muted">Ton identifiant et ton mot de passe <b>existants</b> sur le serveur. Cet agent remplacera celui qui était éventuellement rattaché à ton compte.</p>`}
        <label>Identifiant<input id="u" value="${esc(S.account.username)}" autocomplete="username"></label>
        <label>Mot de passe (10 caractères minimum)<input id="p" type="password" value="${esc(S.account.password)}" autocomplete="new-password"></label>
        <label>Nom de cette machine (facultatif)<input id="n" placeholder="NAS du salon" value="${esc(S.account.agent_name)}"></label>`,
      collect: () => { S.account = { username: $("#u").value.trim(), password: $("#p").value, agent_name: $("#n").value.trim() }; },
      check: () => {
        if (!/^[A-Za-z0-9_.-]{2,32}$/.test(S.account.username)) return "Identifiant : 2 à 32 caractères, lettres, chiffres, . _ -";
        if (S.account.password.length < 10) return "Mot de passe : 10 caractères minimum";
      },
    },
  ];

  const paint = () => {
    const rail = titles.map((t, i) => `<li class="${i < step ? "done" : i === step ? "cur" : ""}">${t}</li>`).join("");
    app.innerHTML = `<section class="card narrow" style="max-width:600px"><ol class="rail">${rail}</ol>${steps[step].html()}
      <p class="err" id="e"></p>
      <div class="row"><button class="ghost" id="prev" ${step ? "" : "disabled"}>Retour</button><button class="primary" id="next">${step === steps.length - 1 ? "Terminer" : "Continuer"}</button></div></section>`;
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
    $("#next").disabled = true; $("#e").textContent = ""; $("#next").textContent = "Inscription…";
    const strip = (s) => ({ enabled: s.enabled, url: s.url, api_key: s.api_key, root_folders: s.root_folders });
    const q = S.qbit.useKey ? { url: S.qbit.url, api_key: S.qbit.api_key } : { url: S.qbit.url, username: S.qbit.username, password: S.qbit.password };
    const r = await api("/api/setup/finish", { method: "POST", body: { radarr: strip(S.radarr), sonarr: strip(S.sonarr), qbit: q, mappings: S.mappings, server: S.server, account: S.account, agent_url: location.origin } });
    if (!r.ok) { $("#e").textContent = r.error; $("#next").disabled = false; $("#next").textContent = "Terminer"; return; }
    done(r.torznab);
  };
  paint();
}

function done(tz) {
  app.innerHTML = `<section class="card narrow" style="max-width:600px">
    <h1>C'est fait</h1>
    <p>Ton agent est inscrit et commence à envoyer ton catalogue. Dernière étape : ajouter potarr comme indexer dans Radarr et Sonarr.</p>
    <p class="small muted">Radarr / Sonarr → Réglages → Indexeurs → + → Torznab. Ton client de téléchargement reste ton qBittorrent habituel.</p>
    <label>URL</label><div class="keybox"><span class="mono">${esc(tz.url)}</span><button class="sm" data-copy="${esc(tz.url)}">Copier</button></div>
    <label>Clé API</label><div class="keybox"><span class="mono">${esc(tz.api_key)}</span><button class="sm" data-copy="${esc(tz.api_key)}">Copier</button></div>
    <button class="primary" id="go">Voir le tableau de bord</button></section>`;
  bindCopy();
  $("#go").onclick = boot;
}

/* ------------------------------------------------------------------ vues */
const views = {};
let timer = null;
function show(name) {
  if (!views[name]) name = "home";
  location.hash = name;
  clearTimeout(timer);
  nav.querySelectorAll("[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  views[name]().catch((e) => { if (e.setup || e.message === "Non authentifié") boot(); else app.innerHTML = `<p class="err">${esc(e.message)}</p>`; });
}
nav.querySelectorAll("[data-view]").forEach((b) => (b.onclick = () => show(b.dataset.view)));

views.home = async () => {
  const s = await api("/api/status");
  const svc = (k, label) => k in s.services ? `<span class="pill ${s.services[k] ? "on" : "off"}">${label}</span>` : "";
  const p = s.prepare;
  const ready = Math.max(0, s.counts.total - s.counts.needed);
  const pct = p.size ? Math.min(100, (p.done / p.size) * 100) : 0;
  app.innerHTML = `
    <section class="card">
      <div class="row between tight"><h1 style="margin:0">${esc(s.username)}</h1>
        <span class="pill ${s.server.ok ? "on" : s.server.ok === false ? "off" : ""}">${s.server.ok ? "serveur joignable" : s.server.ok === false ? "serveur injoignable" : "connexion…"}</span></div>
      <p class="meta" style="margin-top:.4rem"><a href="${esc(s.server.url)}" target="_blank" rel="noopener">Ouvrir le serveur potarr ↗</a> <span class="muted">${esc(s.server.url)}</span> ${s.server.error ? `· <span class="err">${esc(s.server.error)}</span>` : ""}</p>
      <div class="row tight">${svc("radarr", "Radarr")} ${svc("sonarr", "Sonarr")} ${svc("qbittorrent", "qBittorrent")}</div>
    </section>
    <section class="card">
      <div class="row between tight"><h2 style="margin:0">Ce que je partage</h2><button class="sm" id="sync">Synchroniser maintenant</button></div>
      <div class="stats" style="margin-top:.75rem">
        <div class="stat"><b>${s.counts.movies}</b><span>films</span></div>
        <div class="stat"><b>${s.counts.episodes}</b><span>épisodes</span></div>
        <div class="stat"><b>${ready}</b><span>prêts à partager</span></div>
        <div class="stat"><b>${s.seeding}</b><span>en seed pour un pote</span></div>
      </div>
      <p class="small muted" style="margin-top:.75rem">Synchronisé ${ago(s.last_sync)}${s.sync_error ? ` · <span class="err">${esc(s.sync_error)}</span>` : ""}</p>
    </section>
    <section class="card">
      <h2>Préparation</h2>
      ${p.current ? `<p class="small">${esc(p.current)}</p><div class="bar"><span style="width:${pct}%"></span></div>
        <p class="meta">${fmtSize(p.done)} / ${fmtSize(p.size)} · ${fmtSize(p.rate)}/s${s.hashing.max_mbps ? ` · limité à ${s.hashing.max_mbps} Mo/s (Réglages)` : ""}</p>` : ""}
      <p class="small muted">${p.queue ? `${p.queue} fichier${p.queue > 1 ? "s" : ""} en attente${p.priority ? `, dont ${p.priority} demandé${p.priority > 1 ? "s" : ""} par des potes (traité${p.priority > 1 ? "s" : ""} en premier)` : ""}. ` : s.counts.needed ? "" : "Tout est prêt. "}Depuis le démarrage : ${p.exported} repris de qBittorrent sans calcul${p.packs ? ` (dont ${p.packs} dans des packs de saison)` : ""}, ${p.hashed} haché${p.hashed > 1 ? "s" : ""}.</p>
      ${Object.keys(p.reasons || {}).length ? `<details class="small"><summary class="muted">Pourquoi certains fichiers doivent être hachés</summary><ul class="list">${Object.entries(p.reasons).sort((a, b) => b[1] - a[1]).map(([k, v]) => `<li><span>${esc(k)}</span><span class="meta">${v}</span></li>`).join("")}</ul>
        <p class="small muted">« Absent de qBittorrent » : le torrent d'origine n'y est plus (supprimé après import, ou fichier ajouté à la main). Seuls ceux-là demandent un vrai calcul.</p></details>` : ""}
      <p class="small muted">${s.index.torrents ? `${s.index.torrents} torrents terminés de qBittorrent examinés, ${s.index.files} fichiers reconnus dans ta bibliothèque.` : s.index.error ? `<span class="err">${esc(s.index.error)}</span>` : ""}</p>
    </section>
    <section class="card"><h2>Brancher Radarr et Sonarr</h2>
      <p class="small muted">Indexeurs → + → Torznab, avec :</p>
      <div class="keybox"><span class="mono">${esc(s.torznab.url)}</span><button class="sm" data-copy="${esc(s.torznab.url)}">Copier</button></div>
      <div class="keybox"><span class="mono">${esc(s.torznab.api_key)}</span><button class="sm" data-copy="${esc(s.torznab.api_key)}">Copier</button></div>
    </section>
    ${s.jobs.length ? `<section class="card"><h2>Demandes récentes</h2><ul class="list">${s.jobs.map((j) => `<li><span class="rel">${esc(j.name)}</span><span class="meta">${esc(j.result)} · ${ago(j.at)}</span></li>`).join("")}</ul></section>` : ""}
    ${s.errors.length ? `<section class="card"><h2>Derniers problèmes</h2><ul class="list">${s.errors.map((e) => `<li><span class="small err">${esc(e.msg)}</span><span class="meta">${ago(e.at)}</span></li>`).join("")}</ul></section>` : ""}`;
  bindCopy();
  // Agents installés avant que cette adresse existe : on la renseigne depuis le navigateur.
  if (!s.agent_url) api("/api/settings", { method: "POST", body: { agent_url: location.origin } }).catch(() => {});
  $("#sync").onclick = async () => { await api("/api/sync", { method: "POST" }); $("#sync").textContent = "Lancée"; };
  timer = setTimeout(() => { if (location.hash === "#home" || !location.hash) views.home().catch(() => {}); }, 5000);
};

views.settings = async () => {
  const { settings: s } = await api("/api/settings");
  const m = (s.paths.mappings || [])[0] || {};
  app.innerHTML = `<h1>Réglages <span class="ver">v${esc($("#ver").textContent.slice(1) || "?")}</span></h1>
    <section class="card"><h2>Seed pour les potes</h2>
      <label>Retirer un torrent de qBittorrent après (jours sans activité)<input id="idle" type="number" min="1" max="90" value="${s.seeding.idle_days}"></label>
      <p class="small muted">Seuls les torrents ajoutés par potarr sont retirés, et jamais leurs fichiers.</p></section>
    <section class="card"><h2>Préparation des fichiers</h2>
      <label class="check"><input type="checkbox" id="hon" ${s.hashing.enabled ? "checked" : ""}> Hacher les fichiers qui ne sont plus dans qBittorrent</label>
      <label>Débit maximal de lecture (Mo/s, 0 = illimité)<input id="mbps" type="number" min="0" value="${s.hashing.max_mbps}"></label>
      <p class="small muted">Sur des disques mécaniques, une limite évite de gêner Plex pendant le premier passage.</p>
      <label>Synchroniser le catalogue toutes les (minutes)<input id="sync" type="number" min="5" value="${s.sync_minutes}"></label></section>
    <section class="card"><h2>Ajouts depuis le catalogue</h2>
      <p class="small muted">Le bouton « Ajouter à Radarr / Sonarr » d'une fiche du serveur passe par cet agent. Choisis où vont les ajouts.</p>
      <div id="arr-opts" class="small muted">Chargement des profils…</div>
      <label class="check" style="margin-top:.75rem"><input type="checkbox" id="via" ${s.adding.via_seerr ? "checked" : ""}> Passer plutôt par Seerr (Overseerr / Jellyseerr)</label>
      <div id="seerr" ${s.adding.via_seerr ? "" : "hidden"}>
        <div class="grid2"><label>Adresse de Seerr<input id="surl" placeholder="http://192.168.1.10:5055" value="${esc(s.seerr.url)}"></label>
        <label>Clé API (Seerr → Réglages → Général)<input id="skey" type="password" value="${esc(s.seerr.api_key)}"></label></div>
        <div class="row tight"><button class="sm" id="stest">Tester</button><span id="sres" class="small"></span></div>
        <p class="small muted">Seerr applique alors ses propres règles (approbation, serveur, profil).</p>
      </div></section>
    <section class="card"><h2>Adresse de cet agent</h2>
      <p class="small muted">Sert au lien « Mon agent » sur le site du serveur. Remplie automatiquement à l'installation.</p>
      <label>Adresse<input id="aurl" placeholder="http://192.168.1.10:7677" value="${esc(s.agent_url || "")}"></label></section>
    <section class="card"><h2>Chemins</h2>
      <p class="small muted">Seulement si qBittorrent voit tes fichiers sous un autre chemin que l'agent.</p>
      <div class="grid2"><label>Chemin côté agent<input id="mf" value="${esc(m.from || "")}"></label><label>Chemin côté qBittorrent<input id="mt" value="${esc(m.to || "")}"></label></div></section>
    <p class="err" id="e"></p><div class="row"><button class="primary" id="save">Enregistrer</button><span id="ok" class="small ok"></span></div>`;
  $("#via").onchange = () => { $("#seerr").hidden = !$("#via").checked; };
  $("#stest").onclick = async () => {
    $("#sres").className = "small muted"; $("#sres").textContent = "Test…";
    const r = await api("/api/seerr/test", { method: "POST", body: { url: $("#surl").value.trim(), api_key: $("#skey").value } });
    $("#sres").className = r.ok ? "small ok" : "small err"; $("#sres").textContent = r.ok ? `Seerr ${r.version}` : r.error;
  };
  const opts = await api("/api/arr-options").catch(() => ({}));
  const block = (name, label) => {
    const o = opts[name];
    if (!o) return "";
    if (o.error) return `<p class="err">${label} : ${esc(o.error)}</p>`;
    const prof = s.adding[`${name}_profile`], root = s.adding[`${name}_root`];
    return `<div class="grid2"><label>Profil ${label}<select id="${name}-p">${o.profiles.map((x) => `<option value="${x.id}" ${x.id === prof ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>
      <label>Dossier ${label}<select id="${name}-r">${o.roots.map((x) => `<option ${x === root ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label></div>`;
  };
  $("#arr-opts").className = "";
  $("#arr-opts").innerHTML = block("radarr", "Radarr") + block("sonarr", "Sonarr") || '<p class="small muted">Ni Radarr ni Sonarr configuré.</p>';
  const val = (id) => ($(id) ? $(id).value : "");
  $("#save").onclick = async () => {
    const f = $("#mf").value.trim(), t = $("#mt").value.trim();
    $("#e").textContent = ""; $("#ok").textContent = "";
    try {
      await api("/api/settings", { method: "POST", body: {
        seeding: { idle_days: +$("#idle").value }, hashing: { enabled: $("#hon").checked, max_mbps: +$("#mbps").value },
        sync_minutes: +$("#sync").value, paths: { mappings: f && t ? [{ from: f, to: t }] : [] },
        adding: { radarr_profile: +val("#radarr-p") || 0, radarr_root: val("#radarr-r"), sonarr_profile: +val("#sonarr-p") || 0, sonarr_root: val("#sonarr-r"), via_seerr: $("#via").checked },
        seerr: { url: $("#surl").value.trim(), api_key: $("#skey").value }, agent_url: $("#aurl").value.trim(),
      } });
      $("#ok").textContent = "Enregistré";
    } catch (e) { $("#e").textContent = e.message; }
  };
};

boot();
