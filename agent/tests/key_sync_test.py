"""Clé régénérée sur le serveur : l'agent l'apprend et le rappelle, sans toucher aux seeds. Banc juste après e2e_agent.py."""
import os
import sys
import time

import requests
from playwright.sync_api import sync_playwright

SRV, AG, QB, SHOTS = "http://127.0.0.1:7676", "http://127.0.0.1:7677", "http://127.0.0.1:8181/api/v2", os.environ.get("SHOTS")
n = 0


def ok(cond, label, info=""):
    global n
    if not cond:
        print("ÉCHEC :", label, info)
        sys.exit(1)
    n += 1
    print("  ✓", label)


def session(url):
    s = requests.Session()
    s.trust_env = False
    if url:
        s.post(f"{url}/api/login", json={"username": "bobby", "password": "motdepasse-bob"}).raise_for_status()
    return s


srv, ag, qb = session(SRV), session(AG), session(None)
qb.post(f"{QB}/auth/login", data={"username": "admin", "password": "qbit-pass-bob"}, headers={"Referer": "http://127.0.0.1:8181"})
status = lambda: ag.get(f"{AG}/api/status").json()
seeds = lambda: sorted((t["hash"], t["tracker"]) for t in qb.get(f"{QB}/torrents/info", params={"tag": "potarr"}).json())
old, before = status()["torznab"], seeds()
ok(not old["changed"] and before, "clé à jour, un seed potarr en cours", (old, before))
key = srv.post(f"{SRV}/api/account/rotate-torznab").json()["api_key"]
search = lambda k: srv.get(f"{SRV}/torznab/api", params={"t": "search", "q": "", "apikey": k}).text
ok("<error" in search(old["api_key"]) and "<error" not in search(key), "ancienne clé refusée, nouvelle acceptée")
for _ in range(75):
    if status()["torznab"]["changed"]:
        break
    time.sleep(1)
now = status()["torznab"]
ok(now["changed"] and now["api_key"] == key, "l'agent a reçu la nouvelle clé", now)
ok(key not in open("/tmp/pa/config/settings.json").read(), "clé chiffrée sur le disque de l'agent")
acc = srv.get(f"{SRV}/api/account").json()
ok(seeds() == before and any(acc["tracker"]["passkey"] in t for _, t in before), "seeds intacts, avec la passkey du tracker affichée sur le serveur", before)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    errs = []

    def page(url):
        g = b.new_context(viewport={"width": 1000, "height": 900}, locale="fr-CH").new_page()
        g.on("pageerror", lambda e: errs.append(str(e)))
        g.goto(url); g.fill("#u", "bobby"); g.fill("#p", "motdepasse-bob"); g.click("#go"); g.wait_for_selector("#nav:not([hidden])"); g.wait_for_timeout(800)
        return g

    g = page(AG)
    ok("a changé sur le serveur" in g.inner_text("#torznab") and key in g.inner_text("#torznab"), "accueil de l'agent : rappel et nouvelle clé")
    if SHOTS:
        g.locator("#torznab").screenshot(path=f"{SHOTS}/cle.png")
    g.click("#tz-done"); g.wait_for_timeout(1000)
    ok("a changé" not in g.inner_text("#torznab") and not status()["torznab"]["changed"], "« C'est fait » : le rappel disparaît")
    g.evaluate("location.hash = '#settings/security'"); g.reload(); g.wait_for_selector("#totp")
    txt = g.inner_text("#totp")
    ok("seulement cet agent" in txt and "serveur est inactive" in txt and "sans remplacer" not in txt, "2FA de l'agent : distincte de celle du serveur", txt)
    if SHOTS:
        g.locator("#totp").screenshot(path=f"{SHOTS}/2fa.png")
    g = page(SRV); g.evaluate("location.hash = '#account/arr'"); g.reload(); g.wait_for_selector("#tpk")
    ok(acc["tracker"]["passkey"] not in g.inner_text("#app"), "serveur : passkey du tracker masquée par défaut")
    g.click("#tpk-show"); ok(g.inner_text("#tpk") == acc["tracker"]["passkey"], "affichée sur demande")
    if SHOTS:
        g.screenshot(path=f"{SHOTS}/tracker.png", full_page=True)
    ok(not errs, "aucune erreur JavaScript", errs)
    b.close()
time.sleep(62)
ok(not status()["torznab"]["changed"], "le rappel ne revient pas au contrôle suivant")
print(f"\n{n} vérifications passées")
