"""Filtres des releases d'une fiche, dans Chrome (serveur neuf, sur BASE). SHOTS=<dossier> pour les captures."""
import base64, hashlib, os, sys
import requests
from playwright.sync_api import sync_playwright
B, SHOTS = os.environ.get("BASE", "http://127.0.0.1:7686"), os.environ.get("SHOTS"); n = 0
def ok(c, l, i=""):
    global n
    if not c: print("ÉCHEC :", l, i); sys.exit(1)
    n += 1; print("  ✓", l)
adm = requests.Session(); adm.trust_env = False
post = lambda p, j, **h: adm.post(B + p, json=j, headers=h).json()
post("/api/setup", {"username": "matt", "password": "motdepasse-matt", "public_url": B}); svc = {"qbittorrent": True, "sonarr": True, "radarr": True}
tok = {"matt": post("/api/agent/register", {"username": "matt", "password": "motdepasse-matt", "services": svc})["agent_token"]}
for u in ("bob", "carl"): tok[u] = post("/api/agent/register", {"invite": post("/api/admin/invites", {})["code"], "username": u, "password": "motdepasse-" + u, "services": svc})["agent_token"]
def ep(s, es, grp, res): return {"id": f"{s}-{es}-{grp}", "kind": "episode", "title": "Serie", "tvdb_id": 9, "season": s, "episodes": es, "release_name": f"Serie.S0{s}E{es[0]:02}.{res}p-{grp}", "size": res * 1000 + es[0], "quality": {"name": f"WEB-{res}p", "resolution": res}}
def mov(tm, grp, res): return {"id": f"m{tm}{grp}", "kind": "movie", "title": f"Film{tm}", "tmdb_id": tm, "release_name": f"Film{tm}.{res}p-{grp}", "size": res * 7, "quality": {"name": "x", "resolution": res}}
push = lambda u, items: post("/api/agent/catalog", {"items": items}, Authorization="Bearer " + tok[u])
push("matt", [ep(1, [1], "TFA", 2160), ep(2, [1], "AMEN", 2160), ep(2, [3], "GLOP", 1080), ep(2, [4], "GLOP", 1080), mov(5, "A", 1080)])
push("bob", [ep(1, [1], "TYHD", 1080), ep(2, [1], "GLOP", 1080), ep(2, [3], "GLOP", 1080), ep(2, [4], "GLOP", 1080), ep(3, [1], "GLOP", 1080), mov(5, "A", 1080), mov(6, "Z", 1080)])
push("carl", [ep(2, [4], "UHD", 2160), ep(3, [1], "GLOP", 1080), mov(5, "B", 2160)])
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import bencode
def ready(u, it):
    info = bencode.encode({"length": it["size"], "name": it["release_name"] + ".mkv", "piece length": 16384, "pieces": hashlib.sha1(b"x").digest() * (-(-it["size"] // 16384)), "private": 1, "source": "potarr"})
    r = adm.put(f"{B}/api/agent/torrents/{it['id']}", json={"info": base64.b64encode(info).decode()}, headers={"Authorization": "Bearer " + tok[u]}); assert r.ok, r.text
for u in ("matt", "bob"): ready(u, ep(2, [3], "GLOP", 1080))
for u in ("bob", "carl"): ready(u, ep(3, [1], "GLOP", 1080))
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"]); errs = []
    def page(u, w=1100):
        g = b.new_context(viewport={"width": w, "height": 900}, locale="fr-CH", color_scheme="dark").new_page(); g.on("pageerror", lambda e: errs.append(str(e)))
        g.goto(B); g.fill("#u", u); g.fill("#p", "motdepasse-" + u); g.click("#go"); g.wait_for_selector("#nav:not([hidden])"); return g
    def go(g, h): g.evaluate(f"location.hash = '#{h}'"); g.reload(); g.wait_for_selector(".detail h1"); g.wait_for_timeout(300)
    chips = lambda g: {x.split("\u00a0")[0].rsplit(" ", 1)[0]: int(x.rsplit(" ", 1)[1]) for x in g.locator(".chip").all_inner_texts()}
    rows = lambda g: [x.inner_text().split(" · ")[-1] for x in g.locator("[data-rel]:visible .rel").all()]
    pick = lambda g, v: g.click(f'[data-view-rel="{v}"]')
    g = page("matt"); go(g, "title/episode/tvdb/9")
    ok(chips(g) == {"Tout": 9, "En commun": 3, "Pas chez moi": 4, "Épisodes qui me manquent": 1, "Mieux que ma version": 1, "Seulement chez moi": 2}, "compteurs, S02E04 en préparation des deux côtés compris", chips(g))
    ok(g.locator("details.season[open]").count() == 0, "au départ : rien de déplié, comme avant")
    pick(g, "common"); ok(rows(g) == ["Serie.S02E03.1080p-GLOP", "Serie.S02E04.1080p-GLOP", "Serie.S02E04.1080p-GLOP"] and g.locator("details.season:visible").count() == 1, "en commun : seule la saison concernée, dépliée", rows(g))
    SHOTS and g.screenshot(path=f"{SHOTS}/filtre.png", full_page=True)
    pick(g, "absent"); ok(sorted(rows(g)) == ["Serie.S01E01.1080p-TYHD", "Serie.S02E01.1080p-GLOP", "Serie.S02E04.2160p-UHD", "Serie.S03E01.1080p-GLOP"], "pas chez moi", rows(g))
    pick(g, "missing"); ok(rows(g) == ["Serie.S03E01.1080p-GLOP"], "épisodes qui me manquent vraiment", rows(g))
    pick(g, "better"); ok(rows(g) == ["Serie.S02E04.2160p-UHD"], "mieux que ma version")
    pick(g, "only"); ok(rows(g) == ["Serie.S01E01.2160p-TFA", "Serie.S02E01.2160p-AMEN"], "seulement chez moi")
    pick(g, "all"); g.select_option("#rel-who", "carl"); ok(sorted(rows(g)) == ["Serie.S02E04.2160p-UHD", "Serie.S03E01.1080p-GLOP"] and chips(g)["Tout"] == 2, "par membre, compteurs adaptés")
    pick(g, "missing"); g.select_option("#rel-who", "matt"); ok(rows(g) == [] and g.is_visible("#rel-none"), "combinaison vide : expliquée"); pick(g, "all"); g.select_option("#rel-who", "")
    ok(len(rows(g)) == 9 and g.is_hidden("#rel-none"), "tout réafficher")
    go(g, "title/movie/tmdb/5"); pick(g, "better"); ok(rows(g) == ["Film5.2160p-B"] and "Épisodes qui me manquent" not in chips(g), "film : mêmes filtres, sans celui des épisodes", chips(g))
    go(g, "title/movie/tmdb/6"); ok(g.is_hidden("#rel-filter"), "une seule release : pas de filtre")
    c = page("carl", 375); go(c, "title/episode/tvdb/9"); pick(c, "absent"); ok(c.evaluate("document.documentElement.scrollWidth <= innerWidth"), "pas de débordement sur téléphone")
    SHOTS and c.screenshot(path=f"{SHOTS}/filtre-m.png", full_page=True); ok(not errs, "aucune erreur JavaScript", errs); b.close()
print(f"\n{n} vérifications passées")
