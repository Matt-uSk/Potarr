"""Retour, Suivant et rechargement dans un vrai Chrome.
BASE : serveur rempli par catalog_seed.py ; AGENT (facultatif) : agent du banc run_bench.sh."""
import asyncio, os, sys
from playwright.async_api import async_playwright
BASE, AGENT = os.environ.get("BASE", "http://127.0.0.1:7696"), os.environ.get("AGENT")
n = 0
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"]); bad = []
        x = await b.new_context(viewport={"width": 1000, "height": 700}, locale="fr-CH"); g = await x.new_page()
        g.on("pageerror", lambda e: bad.append(str(e)))
        async def login(url, u, pw): await g.goto(url); await g.fill("#u", u); await g.fill("#p", pw); await g.click("#go"); await g.wait_for_selector("nav#nav:not([hidden])"); await g.wait_for_timeout(700)
        at = lambda: g.evaluate("location.hash"); y = lambda: g.evaluate("Math.round(scrollY)")
        head = lambda: g.evaluate("(document.querySelector('.detail h1,.who h1,#app h1')||{}).textContent || (document.querySelector('#grid') ? 'grille' : '?')")
        async def back(): await g.go_back(); await g.wait_for_timeout(700)
        async def fwd(): await g.go_forward(); await g.wait_for_timeout(700)
        await login(BASE, "matt", "motdepasse-matt")
        look = await g.evaluate("(() => { const c = getComputedStyle(document.querySelector('.posters .tile')); return [c.padding, c.backgroundColor]; })()")
        ok(look == ["0px", "rgba(0, 0, 0, 0)"], "affiches du catalogue sans cadre : aucun style d'une autre page ne déborde dessus")
        await g.click('#pager-top [data-page="3"]'); await g.wait_for_timeout(300)
        tile = g.locator("#grid .tile").nth(30); await tile.scroll_into_view_if_needed(); await g.wait_for_timeout(200); y0 = await y(); first = await g.locator("#grid .tile .t").first.text_content()
        await tile.click(); await g.wait_for_selector(".detail h1"); await g.wait_for_timeout(300); title, h = await head(), await at()
        ok(h.startswith("#title/") and await y() == 0, f"fiche : adresse propre ({h}), affichée depuis le haut")
        await back(); ok(await head() == "grille" and y0 > 300 and abs(await y() - y0) < 5 and await g.locator("#grid .tile .t").first.text_content() == first, f"Retour : catalogue, même page et même hauteur ({y0} px)")
        await fwd(); ok(await head() == title, "Suivant : la fiche revient")
        await g.reload(); await g.wait_for_selector(".detail h1"); ok(await head() == title, "rechargement : même fiche")
        await g.click("#back"); await g.wait_for_timeout(700); ok(await head() == "grille" and abs(await y() - y0) < 5, "bouton « ← Catalogue » : même endroit aussi")
        await g.click('#nav [data-view="account"]'); await g.click('[data-tabgo="security"]'); await g.wait_for_timeout(300); await g.click('#nav [data-view="stats"]'); await g.wait_for_timeout(400)
        await back(); ok(await at() == "#account/security" and await g.is_visible("#totp"), "Retour : Mon compte, sur l'onglet quitté")
        await back(); ok(await head() == "grille", "encore Retour : catalogue")
        await g.evaluate("document.querySelectorAll('#grid .tile')[0].click(); history.back()"); await g.wait_for_timeout(900); ok(await head() == "grille", "Retour avant la fin du chargement : la fiche en retard ne s'affiche pas par-dessus")
        if await g.evaluate("fetch('/api/person/3').then(r => r.ok)"):
            await g.goto(BASE + "/#title/movie/tmdb/1003"); await g.wait_for_selector("[data-person]"); t1 = await head(); await g.click('[data-person="3"]'); await g.wait_for_selector(".who h1"); who = await head()
            await g.click("#pgrid .tile >> nth=0"); await g.wait_for_selector(".detail h1"); await back(); ok(await head() == who, "acteur → film → Retour : l'acteur"); await g.click("#back"); await g.wait_for_timeout(700); ok(await head() == t1, "« ← » de l'acteur : la fiche d'où l'on vient")
        await g.click('#nav [data-view="stats"]'); await g.wait_for_timeout(400); await g.click("#logout"); await g.wait_for_selector("#go"); await g.go_back(); await g.wait_for_timeout(500); ok(await g.is_visible("#go"), "Retour après déconnexion : toujours l'écran de connexion")
        if AGENT:
            await login(AGENT, "bobby", "motdepasse-bob"); await g.click('#nav [data-view="settings"]'); await g.wait_for_timeout(500); await g.click('[data-tabgo="adding"]'); await g.click('#nav [data-view="history"]'); await g.wait_for_timeout(400)
            await back(); ok(await at() == "#settings/adding", "agent, Retour : Réglages, sur l'onglet quitté"); await back(); ok(await g.is_visible("#sync"), "agent, encore Retour : tableau de bord"); await fwd(); ok(await at() == "#settings/adding", "agent, Suivant")
        ok(not bad, f"aucune erreur JavaScript {bad or ''}"); print(f"\n{n} vérifications passées"); await b.close()
asyncio.run(main())
