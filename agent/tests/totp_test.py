"""Double authentification de l'agent (sans réseau)."""
import json, os, shutil, subprocess, sys, time
D = "/tmp/potarr-agent-totp"; shutil.rmtree(D, ignore_errors=True); os.environ["DATA_DIR"] = D
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
from werkzeug.security import generate_password_hash
from app import create_app, totp, worker
worker.Agent.start = lambda self: None
n = 0
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)
PW = "motdepasse-bob"; app = create_app()
app.settings.update({"configured": True, "ui": {"username": "bob", "password_hash": generate_password_hash(PW)}})
new = app.test_client; login = lambda c, app_=None, **k: c.post("/api/login", json={"username": "bob", "password": PW, **k})
now = lambda: totp.code_at(secret, int(time.time()) // 30)
rewind = lambda: app.settings.update({"ui": {"totp_last": 0}})
a, other = new(), new(); login(a); login(other)
with a.session_transaction() as s: s.pop("fp")
ok(a.get("/api/account/2fa").get_json() == {"totp": False, "recovery_left": 0, "sso": False}, "session d'avant la mise à jour : toujours valable")
secret = a.post("/api/account/2fa/start", json={"password": PW}).get_json()["secret"]
ok(a.post("/api/account/2fa/start", json={"password": PW}).get_json()["secret"] == secret, "recommencer sans valider : même clé, le QR code déjà scanné reste bon")
rec = a.post("/api/account/2fa/enable", json={"code": now()}).get_json()["recovery"]
ok(a.get("/api/settings").status_code == 200 and other.get("/api/settings").status_code == 401, "activée : les autres sessions sont fermées")
raw = open(D + "/settings.json").read(); ok(secret not in raw and rec[0].replace("-", "") not in raw, "secret chiffré et codes hachés sur disque")
ok(secret not in a.get("/api/settings").get_data(as_text=True), "secret jamais renvoyé par l'interface")
x = new(); ok(login(x).get_json() == {"ok": False, "totp": True} and x.get("/api/settings").status_code == 401, "mot de passe seul : pas de session")
ok(login(x, code=now()).status_code == 401, "code déjà utilisé : refusé")
rewind(); ok(login(x, code=now()).get_json()["ok"] and x.get("/api/settings").status_code == 200, "bon code : connecté")
ok(login(new(), code=rec[0]).get_json()["ok"] and login(new(), code=rec[0]).status_code == 401, "code de secours : une seule fois")
app.guesses.hits.clear(); app.codes.hits.clear()
ok([new().post("/api/login", json={"username": "bob", "password": PW, "code": "000000"}, environ_base={"REMOTE_ADDR": f"9.9.9.{i}"}).status_code for i in range(11)][-1] == 429, "10 codes faux : bloqué")
os.environ["SECRET_KEY"] = "une-autre-cle-secrete-1234"; app2 = create_app()
ok(not app2.settings.get()["ui"]["totp_secret"] and login(app2.test_client()).get_json() == {"ok": False, "totp": True} and login(app2.test_client(), code=now()).status_code == 401, "clé de chiffrement changée : connexion refusée, pas ouverte")
del os.environ["SECRET_KEY"]
subprocess.run([sys.executable, "-m", "app.reset_2fa"], cwd=ROOT, capture_output=True, check=True)
ok(login(create_app().test_client()).get_json()["ok"], "commande de secours puis redémarrage : 2FA retirée")
app.codes.hits.clear(); rewind(); ok(a.post("/api/account/2fa/disable", json={"password": PW, "code": now()}).get_json()["ok"] and login(new()).get_json()["ok"], "désactivation avec mot de passe et code")
print(f"\n{n} vérifications passées")
