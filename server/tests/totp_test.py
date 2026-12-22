"""Double authentification : algorithme, serveur, rattachement d'agent (sans réseau)."""
import concurrent.futures as cf, os, shutil, sqlite3, subprocess, sys, time
D = "/tmp/potarr-totp"; shutil.rmtree(D, ignore_errors=True); os.environ.update(DATA_DIR=D, WAN_AUTODETECT="0")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
from app import create_app, totp
n = 0
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)
RFC = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # RFC 6238, annexe B (6 derniers chiffres)
ok([totp.code_at(RFC, t // 30) for t in (59, 1111111109, 1234567890, 20000000000)] == ["287082", "081804", "005924", "353130"], "codes conformes à la RFC 6238")
ok(open(ROOT + "/app/totp.py").read() == open(ROOT + "/../agent/app/totp.py").read(), "même fichier côté agent")

app = create_app(); PW = "motdepasse-matt"
def sql(q, *a):
    c = sqlite3.connect(D + "/potarr.db"); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r
def new(): return app.test_client()
a = new(); a.post("/api/setup", json={"username": "matt", "password": PW, "public_url": "http://p.test"})
other = new(); login = lambda c, **k: c.post("/api/login", json={"username": "matt", "password": PW, **k})
def reset(): app.guesses.hits.clear(); app.codes.hits.clear()
now = lambda d=0: totp.code_at(secret, int(time.time()) // 30 + d)
rewind = lambda: sql("UPDATE users SET totp_last=0")
ok(login(other).get_json()["ok"], "sans 2FA : connexion habituelle")
ok(a.post("/api/account/2fa/start", json={"password": "faux"}).status_code == 403, "activation : mot de passe exigé")
r = a.post("/api/account/2fa/start", json={"password": PW}).get_json(); secret = r["secret"]
ok(r["qr"].startswith("data:image/svg+xml") and len(secret) == 32, "QR code et clé fournis")
ok(login(new()).get_json()["ok"], "pas encore confirmée : la connexion n'est pas bloquée")
ok(a.post("/api/account/2fa/start", json={"password": PW}).get_json()["secret"] == secret, "recommencer sans valider : même clé, le QR code déjà scanné reste bon")
ok(a.post("/api/account/2fa/enable", json={"code": "000000"}).status_code == 400, "activation : mauvais code refusé")
rec = a.post("/api/account/2fa/enable", json={"code": now()}).get_json()["recovery"]
ok(len(set(rec)) == 8, "8 codes de secours")
row = sql("SELECT totp_secret, totp_recovery FROM users")[0]
ok(secret not in row[0] and rec[0] not in row[1] and rec[0].replace("-", "") not in row[1], "secret chiffré et codes hachés dans la base")
ok(a.get("/api/account").status_code == 200 and other.get("/api/account").status_code == 401, "les autres sessions sont fermées, pas la mienne")
x = new(); r = login(x)
ok(r.get_json() == {"ok": False, "totp": True} and x.get("/api/account").status_code == 401, "mot de passe seul : pas de session")
ok(x.post("/api/login", json={"username": "matt", "password": "faux", "code": now()}).get_json() == {"error": "Identifiants incorrects"}, "mauvais mot de passe : rien ne révèle la 2FA")
ok(login(x, code=now()).status_code == 401, "code déjà utilisé à l'activation : refusé")
rewind(); ok(login(x, code=now()).get_json()["ok"] and x.get("/api/account").get_json()["totp"], "bon code : connecté")
ok(login(new(), code=now()).status_code == 401, "même code une 2e fois : refusé")
rewind(); ok(login(new(), code=now(-3)).status_code == 401, "code périmé refusé")
reset(); rewind(); c = now()
with cf.ThreadPoolExecutor(8) as ex: got = [r.status_code for r in ex.map(lambda _: login(new(), code=c), range(8))]
ok(got.count(200) == 1, "8 connexions simultanées avec le même code : une seule passe")
reset(); ok(login(new(), code=rec[0].lower()).get_json()["ok"] and login(new(), code=rec[0]).status_code == 401, "code de secours : une seule fois")
ok(a.get("/api/account").get_json()["recovery_left"] == 7, "7 codes de secours restants")
reset(); codes = [new().post("/api/login", json={"username": "matt", "password": PW, "code": "000000"}, environ_base={"REMOTE_ADDR": f"9.9.9.{i}"}).status_code for i in range(12)]
ok(codes[:10] == [401] * 10 and codes[10:] == [429] * 2, "10 codes faux : bloqué, même en changeant d'adresse IP")
reset(); reg = lambda **k: new().post("/api/agent/register", json={"username": "matt", "password": PW, "services": {"qbittorrent": True, "radarr": True}, **k})
r = reg(); ok(r.status_code == 401 and r.get_json()["totp"] and "agent_token" not in r.get_json(), "rattacher un agent avec le mot de passe seul : refusé")
rewind(); ok(reg(code=now()).get_json()["ok"], "rattacher un agent avec le code : accepté")
reset(); rewind(); ok(a.post("/api/account/2fa/disable", json={"password": PW}).status_code == 401 and a.post("/api/account/2fa/disable", json={"password": "faux", "code": now()}).status_code == 403, "désactiver : mot de passe et code exigés")
sql("UPDATE users SET totp_secret='illisible'"); reset(); ok(login(new(), code=now()).status_code == 401, "secret illisible : connexion refusée, pas ouverte")
ok(login(new(), code=rec[1]).get_json()["ok"], "secret illisible : les codes de secours marchent encore")
out = subprocess.run([sys.executable, "-m", "app.reset_2fa", "matt"], cwd=ROOT, capture_output=True, text=True).stdout
ok("désactivée" in out and login(new()).get_json()["ok"], "commande de secours : 2FA retirée")
login(a); code = a.post("/api/admin/invites", json={}).get_json()["code"]
new().post("/api/agent/register", json={"invite": code, "username": "bob", "password": "motdepasse-bob", "services": {"qbittorrent": True, "radarr": True}})
b = new(); b.post("/api/login", json={"username": "bob", "password": "motdepasse-bob"}); secret = b.post("/api/account/2fa/start", json={"password": "motdepasse-bob"}).get_json()["secret"]; b.post("/api/account/2fa/enable", json={"code": now()})
uid = sql("SELECT id FROM users WHERE username='bob'")[0][0]
ok(b.post(f"/api/admin/users/{uid}/reset-2fa").status_code == 403 and a.post(f"/api/admin/users/{uid}/reset-2fa").status_code == 200, "seul l'admin retire la 2FA d'un membre")
ok(new().post("/api/login", json={"username": "bob", "password": "motdepasse-bob"}).get_json()["ok"], "bob se reconnecte sans code")
reset(); pw = [a.post("/api/account/password", json={"current": "x", "new": "y" * 12}).status_code for _ in range(12)]
ok(pw[-1] == 429, "changer de mot de passe : essais limités")
print(f"\n{n} vérifications passées")
