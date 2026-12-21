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
  if (!res.ok) throw Object.assign(new Error(data.error || `HTTP ${res.status}`), data);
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
    b.textContent = ok ? "Copié" : "Sélectionne et copie";
  }));
}
const onEnter = (el, fn) => { el.onkeydown = (e) => { if (e.key === "Enter") fn(); }; };

let ME = null;

/* ------------------------------------------------------------------ boot */
async function boot() {
  const me = await api("/api/me");
  ME = me;
  if (me.version) $("#ver").textContent = `v${me.version}`;
  if (!me.configured) return setupWizard();
  if (!me.user) return login();
  nav.hidden = false;
  $("#nav-admin").hidden = !me.user.is_admin;
  $("#nav-agent").hidden = !me.user.agent_url;
  if (me.user.agent_url) $("#nav-agent").href = me.user.agent_url;
  show(location.hash.slice(1) || "catalog");
}

function login() {
  nav.hidden = true;
  app.innerHTML = `
    <section class="card narrow">
      <h1>Connexion</h1>
      <p class="muted small">Ton compte a été créé par l'assistant de ton agent potarr.</p>
      <label>Identifiant<input id="u" autocomplete="username"></label>
      <label>Mot de passe<input id="p" type="password" autocomplete="current-password"></label>
      <p class="err" id="e"></p>
      <button class="primary" id="go">Se connecter</button>
    </section>`;
  const go = async () => {
    $("#e").textContent = "";
    try { await api("/api/login", { method: "POST", body: { username: $("#u").value, password: $("#p").value } }); boot(); }
    catch (e) { $("#e").textContent = e.message; }
  };
  $("#go").onclick = go; onEnter($("#p"), go); $("#u").focus();
}
$("#logout").onclick = async () => { await api("/api/logout", { method: "POST" }); location.hash = ""; boot(); };

/* --------------------------------------------------------- assistant admin */
function setupWizard() {
  nav.hidden = true;
  const st = { username: "", password: "", public_url: location.origin, server_name: "potarr", tmdb_key: "", tmdb_language: "fr-FR" };
  let step = 0;
  const steps = ["Administrateur", "Adresse publique", "TMDB"];
  const render = () => {
    const rail = steps.map((s, i) => `<li class="${i < step ? "done" : i === step ? "cur" : ""}">${s}</li>`).join("");
    let body = "";
    if (step === 0) body = `
      <h1>Bienvenue sur potarr</h1>
      <p class="muted">Ce compte administre le serveur : invitations, membres, réglages. Tes potes auront chacun le leur, créé par leur agent.</p>
      <label>Identifiant<input id="f-u" value="${esc(st.username)}" autocomplete="username"></label>
      <label>Mot de passe (10 caractères minimum)<input id="f-p" type="password" value="${esc(st.password)}" autocomplete="new-password"></label>`;
    if (step === 1) body = `
      <h1>Adresse publique</h1>
      <p class="muted">L'adresse à laquelle les agents et les qBittorrent de tes potes joindront ce serveur. Elle sert pour l'indexer et pour le tracker : ce doit être une adresse joignable depuis Internet, idéalement en HTTPS derrière ton reverse proxy.</p>
      <label>Adresse publique<input id="f-url" value="${esc(st.public_url)}" placeholder="https://potarr.exemple.ch"></label>
      <label>Nom affiché<input id="f-name" value="${esc(st.server_name)}"></label>`;
    if (step === 2) body = `
      <h1>TMDB (facultatif)</h1>
      <p class="muted">Sert à afficher jaquettes et synopsis dans le catalogue. Clé API v3 ou jeton de lecture v4, sur themoviedb.org → Paramètres → API. Ajoutable plus tard dans l'administration.</p>
      <label>Clé TMDB<input id="f-k" type="password" value="${esc(st.tmdb_key)}"></label>
      <label>Langue<select id="f-l">${["fr-FR", "fr-CA", "en-US", "de-DE", "it-IT"].map((l) => `<option ${l === st.tmdb_language ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <div class="row tight"><button class="sm" id="f-test">Tester la clé</button><span id="f-res" class="small"></span></div>`;
    app.innerHTML = `<section class="card narrow"><ol class="rail">${rail}</ol>${body}
      <p class="err" id="e"></p>
      <div class="row"><button class="ghost" id="prev" ${step ? "" : "disabled"}>Retour</button><button class="primary" id="next">${step === steps.length - 1 ? "Terminer" : "Continuer"}</button></div></section>`;
    if (step === 2) $("#f-test").onclick = async () => {
      const r = await api("/api/setup/tmdb-test", { method: "POST", body: { key: $("#f-k").value.trim() } });
      $("#f-res").textContent = r.ok ? "Clé valide" : r.error; $("#f-res").className = r.ok ? "small ok" : "small err";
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
    if (step === 0 && !/^[A-Za-z0-9_.-]{2,32}$/.test(st.username)) return (err.textContent = "Identifiant : 2 à 32 caractères, lettres, chiffres, . _ -");
    if (step === 0 && st.password.length < 10) return (err.textContent = "Mot de passe : 10 caractères minimum");
    if (step === 1 && !/^https?:\/\/[^\s/]+/.test(st.public_url)) return (err.textContent = "Adresse : http:// ou https:// requis");
    if (step < steps.length - 1) { step++; return render(); }
    $("#next").disabled = true;
    try { await api("/api/setup", { method: "POST", body: st }); boot(); }
    catch (e) { err.textContent = e.message; $("#next").disabled = false; }
  };
  render();
}

/* ---------------------------------------------------------------- vues */
const views = {};
function show(name) {
  if (!views[name] || (name === "admin" && !ME?.user?.is_admin)) name = "catalog";
  location.hash = name;
  nav.querySelectorAll("[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  app.innerHTML = '<p class="muted">Chargement…</p>';
  views[name]().catch((e) => { if (e.setup || e.message === "Non authentifié") boot(); else app.innerHTML = `<p class="err">${esc(e.message)}</p>`; });
}
nav.querySelectorAll("[data-view]").forEach((b) => (b.onclick = () => show(b.dataset.view)));

/* Catalogue */
const PAGE_SIZES = [24, 48, 96, 200, 0];  // 0 = tout
const loadPrefs = () => { try { return JSON.parse(localStorage.getItem("potarr.catalog") || "{}") || {}; } catch { return {}; } };
const savePrefs = (p) => { try { localStorage.setItem("potarr.catalog", JSON.stringify(p)); } catch { /* stockage indisponible */ } };
const norm = (t) => String(t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const addedTs = (it) => (typeof it.added === "number" ? it.added * 1000 : Date.parse(it.added) || 0);
const byTitle = (a, b) => norm(a.title).localeCompare(norm(b.title), "fr");
const SORTS = {
  added: ["Ajoutés récemment", (a, b) => addedTs(b) - addedTs(a)],
  title: ["Titre A → Z", byTitle],
  title_desc: ["Titre Z → A", (a, b) => byTitle(b, a)],
  year: ["Année, récents d'abord", (a, b) => (b.year || 0) - (a.year || 0) || byTitle(a, b)],
  year_asc: ["Année, anciens d'abord", (a, b) => (a.year || 9999) - (b.year || 9999) || byTitle(a, b)],
  holders: ["Les plus partagés", (a, b) => b.holders - a.holders || byTitle(a, b)],
  quality: ["Meilleure qualité", (a, b) => b.best - a.best || byTitle(a, b)],
  size: ["Taille, plus gros d'abord", (a, b) => b.size - a.size],
};
const QUAL = { "": "Toutes qualités", "2160": "4K", "1080": "1080p", "720": "720p", "sd": "Sous 720p" };
const tileKey = (it) => `${it.kind}|${it.tmdb_id || ""}|${it.tvdb_id || ""}|${it.tmdb_id || it.tvdb_id ? "" : it.title}`;
const tileHtml = (it, i) => `
      <button class="tile" data-i="${i}" data-key="${esc(tileKey(it))}">
        <div class="img">${it.poster ? `<img src="${esc(it.poster)}" alt="" loading="lazy" decoding="async">` : `<span>${esc(it.title)}</span>`}${it.mine ? '<span class="badge">Chez moi</span>' : ""}</div>
        <div class="t">${esc(it.title)}${it.year ? ` <span class="muted">(${it.year})</span>` : ""}</div>
        <div class="s">${it.kind === "episode" ? `${it.files} épisode${it.files > 1 ? "s" : ""}` : resLabel(it.best) || "Film"} · ${it.holders} pote${it.holders > 1 ? "s" : ""}</div>
      </button>`;

views.catalog = async () => {
  const DEFAULTS = { q: "", kind: "", sort: "added", qual: "", member: "", hideMine: false, ready: false, per: 48, page: 1 };
  const st = Object.assign({}, DEFAULTS, loadPrefs());
  if (!PAGE_SIZES.includes(+st.per)) st.per = 48;
  app.innerHTML = `
    <div class="toolbar">
      <input id="q" placeholder="Rechercher un titre ou une année" aria-label="Rechercher" value="${esc(st.q)}">
      <select id="k" aria-label="Type"><option value="">Films et séries</option><option value="movie">Films</option><option value="episode">Séries</option></select>
      <select id="sort" aria-label="Trier">${Object.entries(SORTS).map(([k, [l]]) => `<option value="${k}">${l}</option>`).join("")}</select>
      <select id="qual" aria-label="Qualité">${Object.entries(QUAL).map(([k, l]) => `<option value="${k}">${l}</option>`).join("")}</select>
      <select id="member" aria-label="Pote"><option value="">Tous les potes</option></select>
    </div>
    <div class="toolbar filters">
      <label class="check"><input type="checkbox" id="hide"> Masquer ce que j'ai déjà</label>
      <label class="check"><input type="checkbox" id="ready"> Prêts à télécharger seulement</label>
      <button class="sm ghost" id="reset">Réinitialiser</button>
    </div>
    <div class="row between tight pagebar"><p class="muted small" id="count" style="margin:0"></p>
      <label class="perpage small">Par page <select id="per" aria-label="Titres par page">${PAGE_SIZES.map((n) => `<option value="${n}">${n || "Tout"}</option>`).join("")}</select></label></div>
    <nav class="pager" id="pager-top" aria-label="Pages"></nav>
    <div class="posters" id="grid"></div>
    <nav class="pager" id="pager" aria-label="Pages"></nav>`;
  $("#k").value = st.kind; $("#sort").value = SORTS[st.sort] ? st.sort : "added"; $("#qual").value = st.qual;
  $("#hide").checked = st.hideMine; $("#ready").checked = st.ready; $("#per").value = String(st.per);
  let all = [], list = [], pending = 0, poll;

  const keep = (it) => {
    if (st.kind && it.kind !== st.kind) return false;
    if (st.hideMine && it.mine) return false;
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
    let out = `<button class="sm" data-page="${c - 1}" ${c <= 1 ? "disabled" : ""} aria-label="Page précédente">‹</button>`, prev = 0;
    for (const x of nums) {
      if (x - prev > 1) out += '<span class="muted gap">…</span>';
      out += `<button class="sm${x === c ? " cur" : ""}" data-page="${x}" ${x === c ? 'aria-current="page"' : ""}>${x}</button>`;
      prev = x;
    }
    return out + `<button class="sm" data-page="${c + 1}" ${c >= n ? "disabled" : ""} aria-label="Page suivante">›</button>`;
  };
  // filtering = true : retour en page 1 (nouveau tri, filtre, recherche)
  const render = (filtering = false, scroll = false) => {
    list = all.filter(keep).sort(SORTS[st.sort][1]);
    if (filtering) st.page = 1;
    st.page = Math.min(Math.max(1, +st.page || 1), pages());
    savePrefs(st);
    const per = +st.per, from = per ? (st.page - 1) * per : 0, slice = per ? list.slice(from, from + per) : list;
    $("#grid").innerHTML = !all.length ? `<p class="muted">Rien pour l'instant. Le catalogue se remplit quand les agents de tes potes ont envoyé le leur.</p>`
      : !list.length ? '<p class="muted">Aucun titre ne correspond à ces filtres.</p>'
      : slice.map((it, j) => tileHtml(it, from + j)).join("");
    const pend = pending ? ` · récupération des affiches en cours (${pending} restantes)` : "";
    const range = per && list.length > per ? ` · ${from + 1}–${from + slice.length}` : "";
    $("#count").textContent = all.length ? `${list.length} titre${list.length > 1 ? "s" : ""}${list.length !== all.length ? ` sur ${all.length}` : ""}${range}${pend}` : "";
    $("#pager").innerHTML = $("#pager-top").innerHTML = pagerHtml();
    if (scroll) $("#pager-top").scrollIntoView?.({ block: "nearest" });
  };
  const fetchAll = async () => {
    const r = await api("/api/catalog");
    all = r.items; pending = r.posters_pending || 0;
    const members = [...new Set(all.flatMap((it) => it.members))].sort((a, b) => a.localeCompare(b, "fr"));
    $("#member").innerHTML = `<option value="">Tous les potes</option>` + members.map((m) => `<option>${esc(m)}</option>`).join("");
    $("#member").value = members.includes(st.member) ? st.member : (st.member = "");
  };
  // Affiches encore en route : on les glisse dans les tuiles déjà affichées, sans tout redessiner.
  const refreshPosters = async () => {
    if (!document.body.contains($("#grid"))) return;
    const r = await api("/api/catalog").catch(() => null);
    if (!r) return;
    pending = r.posters_pending || 0;
    const byKey = new Map(r.items.map((it) => [tileKey(it), it]));
    all.forEach((it) => { const f = byKey.get(tileKey(it)); if (f && f.poster && !it.poster) { it.poster = f.poster; it.title = f.title; it.year = f.year; } });
    $("#grid").querySelectorAll(".tile").forEach((t) => {
      const it = list[+t.dataset.i];
      if (it && it.poster && !t.querySelector("img")) t.querySelector(".img").innerHTML = `<img src="${esc(it.poster)}" alt="" loading="lazy" decoding="async">${it.mine ? '<span class="badge">Chez moi</span>' : ""}`;
    });
    const pend = pending ? ` · récupération des affiches en cours (${pending} restantes)` : "";
    $("#count").textContent = $("#count").textContent.replace(/ · récupération.*$/, "") + pend;
    if (pending) poll = setTimeout(refreshPosters, 6000);
  };

  let timer;
  $("#q").oninput = () => { clearTimeout(timer); timer = setTimeout(() => { st.q = $("#q").value.trim(); render(true); }, 150); };
  $("#k").onchange = () => { st.kind = $("#k").value; render(true); };
  $("#sort").onchange = () => { st.sort = $("#sort").value; render(true); };
  $("#qual").onchange = () => { st.qual = $("#qual").value; render(true); };
  $("#member").onchange = () => { st.member = $("#member").value; render(true); };
  $("#hide").onchange = () => { st.hideMine = $("#hide").checked; render(true); };
  $("#ready").onchange = () => { st.ready = $("#ready").checked; render(true); };
  $("#per").onchange = () => { st.per = +$("#per").value; render(true); };
  $("#reset").onclick = () => { Object.assign(st, DEFAULTS, { per: st.per }); savePrefs(st); views.catalog(); };
  const goto = (e) => { const b = e.target.closest("[data-page]"); if (b && !b.disabled) { st.page = +b.dataset.page; render(false, true); } };
  $("#pager").onclick = goto; $("#pager-top").onclick = goto;
  $("#grid").onclick = (e) => { const t = e.target.closest(".tile"); if (t) { clearTimeout(poll); detail(list[+t.dataset.i]); } };

  await fetchAll();
  render();
  if (pending) poll = setTimeout(refreshPosters, 6000);
};

const relRow = (r, kind) => `
  <li><div style="flex:1;min-width:0">
      <div class="rel">${kind === "episode" ? `<b>${r.pack ? `Pack S${String(r.season).padStart(2, "0")}` : epLabel(r.season, r.episodes)}</b> · ` : ""}${esc(r.release_name)}</div>
      <div class="meta">${esc(r.quality || "")} · ${fmtSize(r.size)} · ${esc(r.languages.join(", ") || "langue ?")} · chez ${esc(r.holders.join(", "))}</div>
    </div>
    <div>${r.mine ? `<span class="pill">tu l'as</span>` : r.ready ? `<span class="pill on">prêt${r.seeders ? ` · ${r.seeders} en seed` : ""}</span>` : `<span class="pill wait">en préparation</span>`}</div></li>`;
const reqState = (r) => r.state === "done" ? `<span class="ok">${esc(r.detail || "fait")}</span>` : r.state === "failed" ? `<span class="err">${esc(r.detail || "échec")}</span>` : `<span class="muted">envoyé à ton agent…</span>`;

async function detail(it) {
  const p = new URLSearchParams({ kind: it.kind });
  if (it.tmdb_id) p.set("tmdb_id", it.tmdb_id); else if (it.tvdb_id) p.set("tvdb_id", it.tvdb_id);
  else { app.insertAdjacentHTML("afterbegin", `<p class="err">Ce titre n'a pas d'identifiant TMDB ou TVDB : pas de fiche.</p>`); return; }
  const d = await api(`/api/title?${p}`);
  const series = d.kind === "episode";
  const target = series ? "Sonarr" : "Radarr";
  let body;
  if (series) {
    const seasons = new Map();
    d.releases.forEach((r) => { const k = r.season ?? -1; if (!seasons.has(k)) seasons.set(k, []); seasons.get(k).push(r); });
    const order = [...seasons.keys()].sort((x, y) => x - y);
    body = order.map((n) => {
      const rels = seasons.get(n).sort((x, y) => (y.pack - x.pack) || ((x.episodes[0] || 0) - (y.episodes[0] || 0)));
      const eps = new Set(rels.flatMap((r) => r.episodes));
      const ready = rels.filter((r) => r.ready).length, mine = rels.every((r) => r.mine);
      const who = [...new Set(rels.flatMap((r) => r.holders))];
      return `<details class="season" data-season="${n}">
        <summary><span class="chev" aria-hidden="true"></span>
          <span class="sname">${n < 0 ? "Saison inconnue" : n === 0 ? "Spéciaux" : `Saison ${n}`}</span>
          <span class="meta">${eps.size} épisode${eps.size > 1 ? "s" : ""} · ${ready}/${rels.length} prêt${ready > 1 ? "s" : ""} · chez ${esc(who.join(", "))}</span>
          ${mine ? '<span class="pill">tu l\'as</span>' : d.can_request && n >= 0 ? `<button class="sm" data-season-req="${n}">Ajouter à ${target}</button>` : ""}
        </summary>
        <ul class="list">${rels.map((r) => relRow(r, "episode")).join("")}</ul>
      </details>`;
    }).join("");
  } else {
    body = `<ul class="list">${d.releases.map((r) => relRow(r, "movie")).join("")}</ul>`;
  }
  const allMine = d.releases.length && d.releases.some((r) => r.mine) && !series;
  app.innerHTML = `
    <button class="ghost sm" id="back">← Catalogue</button>
    <section class="detail" style="margin-top:1rem">
      <div class="img" style="${d.poster ? `background-image:url('${esc(d.poster)}')` : ""}" role="img" aria-label="Affiche"></div>
      <div>
        <h1>${esc(d.title)}${d.year ? ` <span class="muted">(${d.year})</span>` : ""}</h1>
        <p class="muted">${esc(d.overview || "Pas de synopsis.")}</p>
        <div class="row tight" style="margin-bottom:1rem">
          ${d.can_request ? (allMine ? `<span class="pill">déjà chez toi</span>` : `<button class="primary" id="req-all">${series ? `Ajouter toute la série à ${target}` : `Ajouter à ${target}`}</button>`)
            : `<span class="small muted">Installe l'agent pour ajouter directement à ${target}.</span>`}
          <span class="small" id="req-msg">${d.requests.length ? reqState(d.requests[0]) : ""}</span>
        </div>
        <section class="card">
          <h2>${series ? "Saisons disponibles" : "Releases disponibles"}</h2>
          ${body}
          <p class="small muted" style="margin-top:.75rem">« Ajouter à ${target} » passe par ton agent : il ajoute le titre à ton ${target} (ou à Seerr si tu l'as choisi dans l'agent) et lance la recherche, qui trouvera les releases de tes potes via potarr.</p>
        </section>
      </div>
    </section>`;
  $("#back").onclick = () => show("catalog");
  let poll;
  const watch = (tries = 0) => {
    clearTimeout(poll);
    poll = setTimeout(async () => {
      if (!document.body.contains($("#req-msg"))) return;
      const n = await api(`/api/title?${p}`).catch(() => null);
      if (!n || !n.requests.length) return;
      $("#req-msg").innerHTML = reqState(n.requests[0]);
      if (["queued", "taken"].includes(n.requests[0].state) && tries < 40) watch(tries + 1);
    }, 3000);
  };
  const send = async (seasons, btn) => {
    btn.disabled = true;
    try {
      await api("/api/requests", { method: "POST", body: { kind: d.kind, tmdb_id: d.tmdb_id, tvdb_id: d.tvdb_id, seasons } });
      $("#req-msg").innerHTML = '<span class="muted">envoyé à ton agent…</span>';
      btn.textContent = "Envoyé";
      watch();
    } catch (e) { $("#req-msg").innerHTML = `<span class="err">${esc(e.message)}</span>`; btn.disabled = false; }
  };
  if ($("#req-all")) $("#req-all").onclick = (e) => send(null, e.currentTarget);
  app.querySelectorAll("[data-season-req]").forEach((b) => (b.onclick = (e) => { e.preventDefault(); e.stopPropagation(); send([+b.dataset.seasonReq], b); }));
  if (d.requests.length && ["queued", "taken"].includes(d.requests[0].state)) watch();
}

/* Mon compte */
views.account = async () => {
  const a = await api("/api/account");
  const s = a.agent.status || {};
  const svc = (n, label) => {
    const v = (s.services || {})[n];
    if (v === undefined) return "";
    return `<li><span>${label}</span><span class="pill ${v ? "on" : "off"}">${v ? "joignable" : "injoignable"}</span></li>`;
  };
  const fresh = a.agent.seen_at && Date.now() / 1000 - a.agent.seen_at < 900;
  app.innerHTML = `
    <h1>${esc(a.username)}</h1>
    <section class="card">
      <h2>Brancher Radarr et Sonarr</h2>
      <p class="muted small">Radarr / Sonarr → Réglages → Indexeurs → + → Torznab. Tes potes y apparaîtront à côté de tes trackers. Le client de téléchargement reste ton qBittorrent habituel.</p>
      <label>URL</label>
      <div class="keybox"><span class="mono">${esc(a.torznab.url)}</span><button class="sm" data-copy="${esc(a.torznab.url)}">Copier</button></div>
      <label>Clé API (personnelle, ne la partage pas)</label>
      <div class="keybox"><span class="mono" id="tzk">${esc(a.torznab.api_key)}</span><button class="sm" data-copy="${esc(a.torznab.api_key)}">Copier</button></div>
      <div class="row tight"><button class="sm" id="rot">Régénérer la clé</button><span class="small muted">L'ancienne cessera de fonctionner dans Radarr et Sonarr.</span></div>
    </section>
    <section class="card">
      <div class="row between tight"><h2 style="margin:0">Mon agent</h2>${a.agent.registered ? `<span class="pill ${fresh ? "on" : "off"}">${fresh ? "en ligne" : "hors ligne"}</span>` : `<span class="pill">aucun</span>`}</div>
      ${a.agent.registered ? `
        <p class="meta" style="margin-top:.5rem">${esc(a.agent.name || "")} · version ${esc(a.agent.version || "?")} · vu ${ago(a.agent.seen_at)}${a.agent.url ? ` · <a href="${esc(a.agent.url)}" target="_blank" rel="noopener">ouvrir l'agent ↗</a>` : ""}</p>
        <ul class="list">${svc("radarr", "Radarr")}${svc("sonarr", "Sonarr")}${svc("qbittorrent", "qBittorrent")}</ul>
        <p class="small muted">Je partage ${a.shared.total} fichier${a.shared.total > 1 ? "s" : ""}, dont ${a.shared.ready} prêt${a.shared.ready > 1 ? "s" : ""} à être téléchargé${a.shared.ready > 1 ? "s" : ""}.${s.hashing && s.hashing.pending ? ` Préparation en cours : ${s.hashing.pending} restant${s.hashing.pending > 1 ? "s" : ""}.` : ""}</p>
        ${(s.errors || []).map((e) => `<p class="small err">${esc(e)}</p>`).join("")}`
      : `<p class="muted small">Ce compte n'a pas d'agent.${a.is_admin ? " Pour partager ta bibliothèque toi aussi : installe l'agent, et à l'étape Serveur de son assistant <b>laisse le code d'invitation vide</b> puis mets ton identifiant et ton mot de passe admin. L'agent se rattache à ce compte." : ""}</p>`}
    </section>
    <p class="small muted">Serveur potarr version ${esc(ME?.version || "?")}${a.agent.version ? ` · ton agent : version ${esc(a.agent.version)}` : ""}</p>
    <section class="card">
      <h2>Mot de passe</h2>
      <div class="grid2">
        <label>Actuel<input id="pw0" type="password" autocomplete="current-password"></label>
        <label>Nouveau (10 caractères minimum)<input id="pw1" type="password" autocomplete="new-password"></label>
      </div>
      <p class="err" id="pwe"></p>
      <button class="sm" id="pwgo">Changer le mot de passe</button>
    </section>`;
  bindCopy();
  $("#rot").onclick = async () => {
    if (!confirm("Régénérer la clé ? Il faudra la recopier dans Radarr et Sonarr.")) return;
    await api("/api/account/rotate-torznab", { method: "POST" }); show("account");
  };
  $("#pwgo").onclick = async () => {
    $("#pwe").textContent = "";
    try { await api("/api/account/password", { method: "POST", body: { current: $("#pw0").value, new: $("#pw1").value } }); $("#pwe").className = "ok"; $("#pwe").textContent = "Mot de passe changé"; }
    catch (e) { $("#pwe").className = "err"; $("#pwe").textContent = e.message; }
  };
};

/* Administration */
views.admin = async () => {
  const d = await api("/api/admin/overview");
  const userRow = (u) => `
    <tr>
      <td><b>${esc(u.username)}</b>${u.is_admin ? ' <span class="pill">admin</span>' : ""}${u.banned ? ' <span class="pill off">suspendu</span>' : ""}<div class="meta">${esc(u.agent_name || "")}</div></td>
      <td>${u.agent_seen_at ? `<span class="pill ${u.online ? "on" : "off"}">${u.online ? "en ligne" : "hors ligne"}</span><div class="meta">vu ${ago(u.agent_seen_at)}</div>` : '<span class="meta">pas d\'agent</span>'}
        ${["radarr", "sonarr", "qbittorrent"].filter((k) => k in u.services).map((k) => `<span class="pill ${u.services[k] ? "on" : "off"}">${k}</span>`).join(" ")}
        ${u.errors.map((e) => `<div class="small err">${esc(e)}</div>`).join("")}</td>
      <td>${u.items}<div class="meta">${u.ready} prêts</div></td>
      <td>${u.is_admin ? "" : `<div class="row tight">
        <button class="sm" data-ban="${u.id}" data-state="${u.banned ? 0 : 1}">${u.banned ? "Réactiver" : "Suspendre"}</button>
        <button class="sm danger" data-del="${u.id}" data-name="${esc(u.username)}">Supprimer</button></div>`}</td>
    </tr>`;
  const inviteRow = (i) => {
    const expired = i.expires_at && i.expires_at < Date.now() / 1000;
    const state = i.used_by_name ? `<span class="pill">utilisé par ${esc(i.used_by_name)}</span>` : expired ? '<span class="pill off">expiré</span>' : '<span class="pill on">libre</span>';
    return `<li><div><span class="mono">${esc(i.code)}</span> ${state}<div class="meta">${esc(i.note || "")}${i.expires_at && !i.used_by_name ? ` · expire ${new Date(i.expires_at * 1000).toLocaleDateString("fr-CH")}` : ""}</div></div>
      ${i.used_by_name ? "" : `<div class="row tight"><button class="sm" data-copy="${esc(i.code)}">Copier</button><button class="sm danger" data-rev="${esc(i.code)}">Révoquer</button></div>`}</li>`;
  };
  app.innerHTML = `
    <h1>Administration <span class="ver">v${esc(ME?.version || "?")}</span></h1>
    <section class="card">
      <h2>Inviter un pote</h2>
      <p class="muted small">Un code sert une seule fois. Ton pote le saisit dans l'assistant de son agent, avec l'adresse <span class="mono">${esc(d.settings.public_url)}</span>.</p>
      <div class="grid2">
        <label>Pour qui (note)<input id="inv-note" placeholder="Bobby"></label>
        <label>Validité<select id="inv-days"><option value="7">7 jours</option><option value="30">30 jours</option><option value="0">Sans limite</option></select></label>
      </div>
      <button class="primary" id="inv-go">Créer un code</button>
      <ul class="list" style="margin-top:1rem" id="inv-list">${d.invites.length ? d.invites.map(inviteRow).join("") : '<li class="muted">Aucun code.</li>'}</ul>
    </section>
    <section class="card">
      <h2>Membres</h2>
      <div class="scroll"><table><thead><tr><th>Membre</th><th>Agent</th><th>Fichiers</th><th></th></tr></thead>
        <tbody id="users">${d.users.map(userRow).join("")}</tbody></table></div>
      <p class="small muted" style="margin-top:.75rem">Tracker : ${d.tracker.torrents} torrents, ${d.tracker.swarms} essaims actifs, ${d.tracker.peers} pairs. Suspendre coupe immédiatement l'indexer et le tracker pour ce membre ; ce qu'il a déjà téléchargé reste chez lui.</p>
    </section>
    <section class="card">
      <h2>Réglages</h2>
      <div class="grid2">
        <label>Adresse publique<input id="s-url" value="${esc(d.settings.public_url)}"></label>
        <label>Nom affiché<input id="s-name" value="${esc(d.settings.server_name)}"></label>
        <label>Clé TMDB ${d.settings.tmdb_key_set ? '<span class="pill on">enregistrée</span>' : '<span class="pill">absente</span>'}<input id="s-tmdb" type="password" placeholder="laisser vide pour garder l'actuelle"></label>
        <label>Langue TMDB<input id="s-lang" value="${esc(d.settings.tmdb_language)}"></label>
        <label>IP publique de ce réseau <span class="pill ${d.settings.wan_effective ? "on" : "off"}">${d.settings.wan_effective ? esc(d.settings.wan_effective) + (d.settings.wan_ip ? "" : " · détectée") : "inconnue"}</span><input id="s-wan" value="${esc(d.settings.wan_ip)}" placeholder="vide = détection automatique"></label>
      </div>
      <p class="small muted">L'IP publique sert à présenter les qBittorrent du réseau du serveur (le tien) à tes potes : sans elle, ils ne verraient que ton adresse locale. ${d.settings.wan_effective ? "" : '<span class="warn">Inconnue pour l\'instant : tes potes ne pourront pas télécharger chez toi.</span>'}</p>
      <p class="err" id="s-e"></p>
      <div class="row tight"><button class="primary" id="s-go">Enregistrer</button><button class="sm" id="s-test">Tester TMDB</button><button class="sm" id="s-refresh">Rafraîchir les fiches</button><span class="small" id="s-res"></span></div>
    </section>`;
  bindCopy();
  $("#inv-go").onclick = async () => {
    await api("/api/admin/invites", { method: "POST", body: { note: $("#inv-note").value, days: +$("#inv-days").value } }); show("admin");
  };
  $("#inv-list").addEventListener("click", async (e) => {
    const c = e.target.dataset.rev;
    if (c && confirm(`Révoquer le code ${c} ?`)) { await api(`/api/admin/invites/${encodeURIComponent(c)}`, { method: "DELETE" }); show("admin"); }
  });
  $("#users").onclick = async (e) => {
    const t = e.target;
    if (t.dataset.ban) {
      const banning = t.dataset.state === "1";
      if (banning && !confirm("Suspendre ce membre ? Son indexer et son accès au tracker sont coupés immédiatement.")) return;
      await api(`/api/admin/users/${t.dataset.ban}/ban`, { method: "POST", body: { banned: banning } }); show("admin");
    }
    if (t.dataset.del && confirm(`Supprimer ${t.dataset.name} ? Son catalogue disparaît du serveur.`)) {
      await api(`/api/admin/users/${t.dataset.del}`, { method: "DELETE" }); show("admin");
    }
  };
  $("#s-go").onclick = async () => {
    $("#s-e").textContent = "";
    const body = { public_url: $("#s-url").value.trim(), server_name: $("#s-name").value.trim(), tmdb_language: $("#s-lang").value.trim(), wan_ip: $("#s-wan").value.trim() };
    if ($("#s-tmdb").value.trim()) body.tmdb_key = $("#s-tmdb").value.trim();
    try { await api("/api/admin/settings", { method: "POST", body }); $("#s-res").className = "small ok"; $("#s-res").textContent = "Enregistré"; }
    catch (e) { $("#s-e").textContent = e.message; }
  };
  $("#s-test").onclick = async () => {
    const r = await api("/api/setup/tmdb-test", { method: "POST", body: { key: $("#s-tmdb").value.trim() } });
    $("#s-res").className = r.ok ? "small ok" : "small err"; $("#s-res").textContent = r.ok ? "TMDB répond" : r.error;
  };
  $("#s-refresh").onclick = async () => {
    const r = await api("/api/admin/tmdb-refresh", { method: "POST" });
    $("#s-res").className = "small ok"; $("#s-res").textContent = `${r.queued} fiches à récupérer`;
  };
};

boot();
