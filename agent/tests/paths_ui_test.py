"""Étape « Fichiers » dans un vrai Chrome : dossier absent, correction, retour au vert sans clic.
Banc lancé (run_bench.sh). SHOTS=<dossier> pour garder des captures."""
import os
import shutil
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
AG, CFG, SHOTS = "http://127.0.0.1:7679", "/tmp/pa/cfg-paths", os.environ.get("SHOTS")
MEDIA, AWAY = "/tmp/pa/data/media", "/tmp/pa/data/media-parti"
n = 0


def ok(cond, label, info=""):
    global n
    if not cond:
        print("ÉCHEC :", label, info)
        stop(); os.path.isdir(AWAY) and os.rename(AWAY, MEDIA)
        sys.exit(1)
    n += 1
    print("  ✓", label)


def start():
    global proc
    proc = subprocess.Popen([sys.executable, "-c", "from app import create_app; create_app().run(host='127.0.0.1', port=7679, threaded=True)"],
                            cwd=os.path.join(HERE, ".."), env=dict(os.environ, DATA_DIR=CFG), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(3)


def stop():
    proc.terminate(); proc.wait()


def shot(page, name):
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/{name}.png", full_page=True)


shutil.rmtree(CFG, ignore_errors=True)
os.rename(MEDIA, AWAY)
start()
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    page = b.new_page(viewport={"width": 1000, "height": 900}, locale="fr-CH")
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(AG)
    for port, key in ((7878, "radarr-key"), (8989, "sonarr-key")):
        page.check("#on"); page.fill("#url", f"http://127.0.0.1:{port}"); page.fill("#key", key)
        page.click("#test"); page.wait_for_selector("#res.ok"); page.click("#next")
    page.fill("#url", "http://127.0.0.1:8181"); page.fill("#usr", "admin"); page.fill("#pwd", "qbit-pass-bob")
    page.click("#test"); page.wait_for_selector("#res.ok"); page.click("#next")
    page.wait_for_selector(".path.error")
    txt = page.inner_text("#paths")
    ok("pas media" in txt and "torrents" in txt, "la cause s'affiche sans aucun clic", txt)
    ok(".mkv" not in txt and "Dune" not in txt and "Arrival" not in txt, "aucun nom de film affiché")
    ok(page.locator(".fix").get_attribute("open") is not None, "l'aide s'ouvre toute seule")
    shot(page, "rouge")
    page.click("#next")
    ok("en rouge" in page.inner_text("#e"), "impossible de continuer")
    page.fill(".fix textarea", "n'importe quoi")
    page.wait_for_selector(".sol .err")
    ok("Je ne reconnais pas" in page.inner_text(".sol"), "mauvais collage expliqué")
    page.fill(".fix textarea", "#potarr|/radarr|x/radarr|/volume1/data=>/tmp/pa/data|#fin\n#potarr|/sonarr|x/sonarr|/volume1/data=>/tmp/pa/data|#fin\n"
              "#potarr|/qbittorrent|x/qbittorrent|/volume1/data=>/downloads|#fin\n")
    page.wait_for_selector(".sol pre")
    ok("- /volume1/data:/tmp/pa/data:ro" in page.inner_text(".sol"), "ligne exacte proposée")
    ok(page.input_value("#mf") == "/tmp/pa/data" and page.input_value("#mt") == "/downloads", "correspondance qBittorrent remplie")
    shot(page, "solution")
    page.wait_for_timeout(5500)
    ok("- /volume1/data" in page.inner_text(".sol") and page.input_value(".fix textarea"), "la revérification n'efface ni le collage ni la réponse")
    page.set_viewport_size({"width": 375, "height": 800})
    ok(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "pas de débordement sur téléphone")
    shot(page, "mobile")
    page.set_viewport_size({"width": 1000, "height": 900})
    stop(); page.wait_for_timeout(5500)   # docker compose up -d : l'agent s'arrête, revient
    os.rename(AWAY, MEDIA); start()
    page.wait_for_selector("#paths .path.ok", timeout=15000)
    ok(page.locator(".path.ok").count() == page.locator(".path").count(), "passe au vert tout seul après le redémarrage de l'agent", page.inner_text("#paths"))
    ok(page.inner_text("#e") == "" and page.locator(".fix").get_attribute("open") is None, "aide repliée, message effacé")
    shot(page, "vert")
    page.click("#next")
    ok(page.inner_text(".rail .cur") == "Serveur", "on peut continuer")
    page.click("#prev"); page.wait_for_selector(".path.ok")
    ok(page.input_value("#mt") == "/downloads", "la correspondance survit à un aller-retour")
    ok(not errs, "aucune erreur JavaScript", errs)
    b.close()
stop()
print(f"\n{n} vérifications passées")
