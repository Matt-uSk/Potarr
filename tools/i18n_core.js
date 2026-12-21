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
