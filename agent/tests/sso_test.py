"""« Se connecter avec le serveur », attaques comprises, puis dans Chrome. Banc juste après e2e_agent.py."""
import hashlib
import os
import re
import sys

import requests
from playwright.sync_api import sync_playwright

SRV, AG, SHOTS = "http://127.0.0.1:7676", "http://127.0.0.1:7677", os.environ.get("SHOTS")
PW = {"bobby": "motdepasse-bob", "matt": "motdepasse-matt"}
n = 0


def ok(cond, label, info=""):
    global n
    if not cond:
        print("ÉCHEC :", label, info)
        sys.exit(1)
    n += 1
    print("  ✓", label)


def new(url=None, user="bobby"):
    s = requests.Session()
    s.trust_env = False
    if url:
        assert s.post(f"{url}/api/login", json={"username": user, "password": PW[user]}).json()["ok"]
    return s


rid_of = lambda r: r.json()["url"].rsplit("/", 1)[1]
begin = lambda s: s.post(f"{AG}/api/login/server")
end = lambda s, rid, code: s.post(f"{AG}/api/login/server/finish", json={"id": rid, "code": code})
approve = lambda s, rid: s.post(f"{SRV}/api/connect/{rid}")
code_of = lambda r: r.json()["url"].rsplit("/", 1)[1]
inside = lambda s: s.get(f"{AG}/api/settings").status_code == 200

ag, bob, matt = new(AG), new(SRV), new(SRV, "matt")
ok(new().get(f"{AG}/api/state").json()["sso"] == "" and begin(new()).status_code == 403, "désactivé par défaut")
other = new(AG)
ok(new().post(f"{AG}/api/account/sso", json={"on": True}).status_code == 401, "activation : il faut être connecté")
ok(ag.post(f"{AG}/api/account/sso", json={"on": True, "password": "faux", "origin": AG}).status_code == 403, "activation : mot de passe exigé")
ok(ag.post(f"{AG}/api/account/sso", json={"on": True, "password": PW["bobby"], "origin": AG}).json()["ok"], "activation")
ok(inside(ag) and not inside(other), "les autres sessions sont fermées")

v = new()
rid = rid_of(begin(v))
ok(approve(new(), rid).status_code == 401, "serveur : il faut être connecté au site")
ok(approve(matt, rid).status_code == 403, "un autre compte, même admin, ne peut pas valider")
r = approve(bob, rid)
ok(r.json()["url"].startswith(AG + "/#sso/"), "le code ne part que vers l'adresse de l'agent")
ok(approve(bob, rid).status_code == 410, "demande validée une seule fois")
ok(end(new(), rid, code_of(r)).status_code == 410, "code volé, sans la session de départ : refusé")
ok(end(v, rid, code_of(r)).json()["ok"] and inside(v), "bonne session : connecté")
ok(end(v, rid, code_of(r)).status_code == 410, "code déjà utilisé : refusé")
evil, victim = new(), None
rid = rid_of(begin(evil)); r = approve(bob, rid)
ok(end(evil, rid, "devine").status_code == 401 and end(evil, rid, code_of(r)).status_code == 410, "code deviné : une seule tentative, puis la demande est morte")
a, b = new(), new()
ra, rb = rid_of(begin(a)), rid_of(begin(b)); cb = code_of(approve(bob, rb)); approve(bob, ra)
ok(end(a, rb, cb).status_code == 401 and not inside(a), "code d'une autre demande : refusé")
ok(end(new(), "x", "y").status_code == 410, "sans demande : refusé")
ok(new().post(f"{SRV}/api/agent/sso/start", json={"challenge": "0" * 64, "back": AG}).status_code == 401, "serveur : jeton d'agent exigé")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["DATA_DIR"] = "/tmp/pa/config"
from app.config import Settings  # noqa: E402
tok = {"Authorization": "Bearer " + Settings().get()["server"]["agent_token"]}
bad = lambda back: new().post(f"{SRV}/api/agent/sso/start", json={"challenge": "0" * 64, "back": back}, headers=tok).status_code
ok(bad(AG) == 200 and all(bad(x) == 400 for x in ("javascript:alert(1)", "//evil", "http://a@evil", "http://a/b", "http://a#x", "")), "adresses de retour douteuses refusées")

with sync_playwright() as p:
    br = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 900, "height": 800}, locale="fr-CH")
    g, errs = ctx.new_page(), []
    g.on("pageerror", lambda e: errs.append(str(e)))
    g.goto("http://localhost:7677")   # autre adresse du même agent
    g.wait_for_selector("#sso")
    if SHOTS:
        g.screenshot(path=f"{SHOTS}/sso-login.png")
    g.click("#sso")
    g.wait_for_url(re.compile(r"^http://127\.0\.0\.1:7676/#connect/"))
    g.wait_for_selector("#go")
    ok(True, "depuis une autre adresse, pas connecté au site : page de connexion du serveur")
    g.fill("#u", "bobby"); g.fill("#p", PW["bobby"]); g.click("#go")
    g.wait_for_url(re.compile(r"^http://127\.0\.0\.1:7677/")); g.wait_for_selector("#sync")
    ok("sso" not in g.url, "retour dans l'agent, connecté, sans code dans l'adresse", g.url)
    g.click("#logout"); g.wait_for_selector("#sso"); g.click("#sso"); g.wait_for_selector("#sync")
    ok(g.url.startswith(AG), "déjà connecté au site : un seul clic")
    g.evaluate("location.hash = '#settings/security'"); g.reload(); g.wait_for_selector("#ssocard")
    ok(g.inner_text("#ssocard .pill") == "active", "réglage affiché comme actif")
    if SHOTS:
        g.locator("#ssocard").screenshot(path=f"{SHOTS}/sso-card.png")
    g.click("#logout"); g.wait_for_selector("#sso")
    g.fill("#u", "bobby"); g.fill("#p", PW["bobby"]); g.click("#go"); g.wait_for_selector("#sync")
    ok(True, "le mot de passe de l'agent marche toujours")
    s2 = br.new_context(locale="fr-CH"); h = s2.new_page()
    h.goto(SRV); h.fill("#u", "matt"); h.fill("#p", PW["matt"]); h.click("#go"); h.wait_for_selector("#nav:not([hidden])")
    h.goto(AG); h.click("#sso"); h.wait_for_selector("#cx.err")
    ok("autre compte" in h.inner_text("#cx"), "mauvais compte sur le site : expliqué")
    g.evaluate("location.hash = '#settings/security'"); g.reload(); g.wait_for_selector("#sso-go"); g.click("#sso-go"); g.wait_for_selector("#sso-pw")
    ok(new().get(f"{AG}/api/state").json()["sso"] == "" and not inside(v) and inside(new(AG)), "désactivation : sessions ouvertes par le serveur fermées")
    ok(not errs, "aucune erreur JavaScript", errs)
    br.close()
print(f"\n{n} vérifications passées")
