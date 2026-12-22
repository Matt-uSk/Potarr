"""Notifications, port et filtre dans Chrome, avec l'agent du banc (run_bench.sh puis e2e_agent.py). SHOTS=<dossier> pour les captures."""
import http.server, json, os, sys, threading, time
import requests
from playwright.sync_api import sync_playwright
SRV, AG, SHOTS = "http://127.0.0.1:7676", "http://127.0.0.1:7677", os.environ.get("SHOTS")
n, got = 0, []
def ok(c, l, i=""):
    global n
    if not c: print("ÉCHEC :", l, i); sys.exit(1)
    n += 1; print("  ✓", l)
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))); self.send_response(204); self.end_headers()
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
HOOK = f"http://127.0.0.1:{srv.server_port}/hook"
s = requests.Session(); s.trust_env = False
s.post(f"{SRV}/api/login", json={"username": "bobby", "password": "motdepasse-bob"}).raise_for_status()
import sqlite3
c = sqlite3.connect("/tmp/pcfg-bench/potarr.db", timeout=30)
c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('wan_ip', '85.1.1.1')"); c.commit()  # comme en vrai : IP publique connue
port = lambda: s.get(f"{SRV}/api/account").json()["agent"]["port"]
for _ in range(75):
    if port()["reason"] == "no_friend": break
    time.sleep(1)
ok(port()["port"] and port()["reason"] == "no_friend", "port lu dans le vrai qBittorrent, agent local reconnu", port())
def until(f, secs=90):
    for _ in range(secs * 2):
        if f(): return
        time.sleep(.5)
MEDIA = "/tmp/pa/data/media"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"]); errs = []
    def page(url, u, pw, **k):
        g = b.new_context(viewport=k.get("vp", {"width": 1000, "height": 900}), locale="fr-CH").new_page(); g.on("pageerror", lambda e: errs.append(str(e)))
        g.goto(url); g.fill("#u", u); g.fill("#p", pw); g.click("#go"); g.wait_for_selector("#nav:not([hidden])"); g.wait_for_timeout(700); return g
    def go(g, h): g.evaluate(f"location.hash = '#{h}'"); g.reload(); g.wait_for_selector(".tabs"); g.wait_for_timeout(500)
    shot = lambda g, name: SHOTS and g.screenshot(path=f"{SHOTS}/{name}.png", full_page=True)
    g = page(SRV, "bobby", "motdepasse-bob")
    go(g, "account/agent"); ok("agent d'un pote" in g.inner_text("#port-why"), "Mon agent : état du port expliqué"); shot(g, "port")
    g.click("#port-go"); g.wait_for_timeout(600); ok(g.is_disabled("#port-go") and "Test en cours" in g.inner_text("#port-why"), "Retester : test en cours")
    until(lambda: g.is_enabled("#port-go")); ok("agent d'un pote" in g.inner_text("#port-why"), "résultat affiché sans recharger")
    go(g, "account/notify"); g.fill("#n-url", HOOK); g.click("#n-save"); g.wait_for_selector("#n-res.err")
    ok("réseau local" in g.inner_text("#n-res") and not got, "membre : adresse locale refusée et expliquée")
    g.fill("#n-url", "https://discord.com/api/webhooks/1/abc"); ok(g.input_value("#n-kind") == "discord", "Discord reconnu tout seul"); shot(g, "notify")
    a = page(SRV, "matt", "motdepasse-matt"); go(a, "account/notify"); a.fill("#n-url", HOOK); a.check('[data-ev="done"]'); a.click("#n-save"); a.wait_for_selector("#n-res.ok")
    ok(len(got) == 1 and got[0]["event"] == "test" and a.inner_text("#notify .pill") == "actives", "admin : activé, essai reçu", got); shot(a, "notify-on")
    a.click("#n-test"); until(lambda: "envoyé" in a.inner_text("#n-res")); ok(len(got) == 2, "envoyer un essai")
    a.uncheck('[data-ev="done"]'); a.click("#n-save"); a.wait_for_selector("#n-res.ok"); ok(len(got) == 2 and not a.is_checked('[data-ev="done"]'), "cases enregistrées sans nouvel essai")
    go(a, "admin/members"); ok("bobby" in a.inner_text("#users"), "administration : page intacte")
    g.click('#nav [data-view="catalog"]'); g.wait_for_selector("#better"); g.check("#hide"); g.check("#better")
    ok(not g.is_checked("#hide"), "« Mieux que ma version » et « Masquer ce que j'ai » s'excluent"); g.click("#reset"); g.wait_for_timeout(500); ok(not g.is_checked("#better"), "réinitialiser")
    m = page(SRV, "bobby", "motdepasse-bob", vp={"width": 375, "height": 800}); go(m, "account/notify")
    ok(m.evaluate("document.documentElement.scrollWidth <= innerWidth"), "pas de débordement sur téléphone")
    h = page(AG, "bobby", "motdepasse-bob"); ok("port non testé" not in h.inner_text("#app"), "accueil de l'agent : rien d'affiché tant qu'on ne sait pas")
    # La vraie boucle : dossier disparu chez bobby, abonné à la même adresse (écrite en base, comme un admin).
    c.execute("UPDATE users SET is_admin=1, notify_url=(SELECT notify_url FROM users WHERE username='matt'), notify_kind='json', notify_events='[\"folder\"]' WHERE username='bobby'"); c.commit()
    got.clear(); os.rename(MEDIA, MEDIA + "-x")
    try:
        h.click("#sync")
        for _ in range(150):
            if got: break
            time.sleep(1)
    finally: os.rename(MEDIA + "-x", MEDIA)
    ok([x["title"] for x in got] == ["Dossier invisible"] and got[0]["user"] == "bobby", "dossier disparu : message reçu pour de vrai", got)
    h.click("#sync")
    for _ in range(150):
        if len(got) > 1: break
        time.sleep(1)
    ok(got[-1]["title"] == "Dossiers de retour", "dossier revenu : message reçu", got)
    c.execute("UPDATE users SET is_admin=0, notify_url=NULL WHERE username='bobby'"); c.commit()
    ok(not errs, "aucune erreur JavaScript", errs); b.close()
print(f"\n{n} vérifications passées")
