"""Passkeys : ajout, connexion et tentatives de triche, avec un authentificateur logiciel (sans réseau)."""
import base64, hashlib, json, os, shutil, sqlite3, struct, sys, time
D = "/tmp/potarr-passkeys"; shutil.rmtree(D, ignore_errors=True); os.environ.update(DATA_DIR=D, WAN_AUTODETECT="0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from app import create_app, totp
n = 0
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)
b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
ORIGIN, RP = "https://potarr.example", "potarr.example"

class Key:
    """uv : biométrie ou PIN vérifié ; origin / rp : ce qu'un faux site enverrait."""
    def __init__(self): self.k, self.id, self.count = ec.generate_private_key(ec.SECP256R1()), os.urandom(16), 0
    def data(self, rp, uv, extra=b"", at=0):
        self.count += 1
        return hashlib.sha256(rp.encode()).digest() + bytes([1 | (4 if uv else 0) | at]) + struct.pack(">I", self.count) + extra
    def create(self, o, origin=ORIGIN, rp=RP, uv=True):
        self.user = o["user"]["id"]; pub = self.k.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: pub.x.to_bytes(32, "big"), -3: pub.y.to_bytes(32, "big")})
        auth = self.data(rp, uv, bytes(16) + struct.pack(">H", 16) + self.id + cose, 0x40)
        return {"id": b64(self.id), "rawId": b64(self.id), "type": "public-key", "response": {
            "clientDataJSON": b64(json.dumps({"type": "webauthn.create", "challenge": o["challenge"], "origin": origin}).encode()),
            "attestationObject": b64(cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth}))}}
    def get(self, o, origin=ORIGIN, rp=RP, uv=True, user=None, signer=None):
        cd = json.dumps({"type": "webauthn.get", "challenge": o["challenge"], "origin": origin}).encode(); auth = self.data(rp, uv)
        sig = (signer or self).k.sign(auth + hashlib.sha256(cd).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": b64(self.id), "rawId": b64(self.id), "type": "public-key", "response": {
            "clientDataJSON": b64(cd), "authenticatorData": b64(auth), "signature": b64(sig), "userHandle": user or self.user}}

app = create_app(); PW = "motdepasse-matt"
def new(): return app.test_client()
def sql(q, *a):
    c = sqlite3.connect(D + "/potarr.db"); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r
reset = lambda: (app.guesses.hits.clear(), app.codes.hits.clear())
a = new(); a.post("/api/setup", json={"username": "matt", "password": PW, "public_url": ORIGIN + "/"})
def add(c, key, pw=PW, name="Mac", **k):
    o = c.post("/api/account/passkeys/start", json={"password": pw, **k.pop("body", {})}).get_json()["options"]
    return c.post("/api/account/passkeys/finish", json={"credential": key.create(o, **k), "name": name})
def login(key, c=None, **k):
    reset(); c = c or new(); o = c.post("/api/login/passkey/start").get_json()["options"]
    return c.post("/api/login/passkey/finish", json={"credential": key.get(o, **k)}).status_code
ok(new().get("/api/me").get_json()["passkey_origin"] == ORIGIN, "adresse des passkeys = adresse publique")
ok(new().post("/api/account/passkeys/start", json={"password": PW}).status_code == 401, "ajout : il faut être connecté")
ok(a.post("/api/account/passkeys/start", json={"password": "faux"}).status_code == 403, "ajout : une session ouverte ne suffit pas, mot de passe exigé")
mac = Key()
ok(add(a, Key(), origin="https://potarr.evil").status_code == 400 and add(a, Key(), rp="evil").status_code == 400 and add(a, Key(), uv=False).status_code == 400, "ajout refusé : autre site, autre domaine, sans biométrie ni PIN")
ok(add(a, mac).status_code == 200 and add(a, mac).status_code == 400, "passkey ajoutée, une seule fois")
o = a.post("/api/account/passkeys/start", json={"password": PW}).get_json()["options"]
ok([x["id"] for x in o["excludeCredentials"]] == [b64(mac.id)] and o["authenticatorSelection"]["userVerification"] == "required" and "matt" not in base64.urlsafe_b64decode(o["user"]["id"] + "==").decode("latin-1"), "appareil déjà connu signalé, biométrie exigée, identifiant interne anonyme")
c = new(); ok(login(mac, c) == 200 and c.get("/api/account").get_json()["passkeys"][0]["last_used_at"], "connexion par passkey, sans identifiant ni mot de passe")
ok(login(mac, origin="https://potarr.evil") == 401, "hameçonnage : signature faite sur un autre site refusée")
ok(login(mac, uv=False) == 401, "sans biométrie ni PIN : refusé")
ok(login(mac, signer=Key()) == 401, "signature d'une autre clé : refusée")
ok(login(Key(), user=mac.user) == 401, "passkey inconnue : refusée")
ok(login(mac, user=b64(b"x" * 32)) == 401, "autre compte annoncé : refusé")
c = new(); o = c.post("/api/login/passkey/start").get_json()["options"]; cred = mac.get(o); cookie = c.get_cookie("potarr_server").value
send = lambda cl: cl.post("/api/login/passkey/finish", json={"credential": cred}).status_code
other = new(); other.post("/api/login/passkey/start"); ok(send(other) == 401, "réponse interceptée, renvoyée depuis un autre navigateur : refusée")
ok(send(c) == 200, "réponse légitime acceptée")
r = new(); r.set_cookie("potarr_server", cookie); ok(send(r) == 400, "rejeu avec le même cookie et la même réponse : refusé")
mac.count = 0; ok(login(mac) == 401, "compteur qui recule (clé clonée) : refusé"); mac.count = 50
for k in app.challenges.open: app.challenges.open[k] = 0
c = new(); o = c.post("/api/login/passkey/start").get_json()["options"]; app.challenges.open[o["challenge"]] = time.time() - 1
ok(c.post("/api/login/passkey/finish", json={"credential": mac.get(o)}).status_code == 400, "demande de plus de 5 minutes : expirée")
bad = [None, {}, [], "x", {"id": 5}, {"id": b64(mac.id)}, {"id": b64(mac.id), "response": 3}, {"id": b64(mac.id), "rawId": "%%", "type": "public-key", "response": {"clientDataJSON": "é", "authenticatorData": "", "signature": ""}}]
got = []
for x in bad:
    reset(); c = new(); c.post("/api/login/passkey/start"); got.append(c.post("/api/login/passkey/finish", json={"credential": x}).status_code)
ok(got == [401] * len(bad), "réponses malformées : refusées sans erreur serveur")
for _ in range(5200): app.challenges.new()
ok(len(app.challenges.open) <= 5000, "demandes en rafale : mémoire bornée")
reset(); s = a.post("/api/account/2fa/start", json={"password": PW}).get_json()["secret"]; code = lambda d=0: totp.code_at(s, int(time.time()) // 30 + d)
a.post("/api/account/2fa/enable", json={"code": code()})
ok(login(mac) == 200, "avec la 2FA : la passkey suffit")
ok(a.post("/api/account/passkeys/start", json={"password": PW}).status_code == 401, "avec la 2FA : ajouter une passkey demande aussi le code")
sql("UPDATE users SET totp_last=0"); phone = Key(); ok(add(a, phone, name="  <b>iPhone</b>  " + "x" * 90, body={"code": code()}).status_code == 200, "2e passkey ajoutée avec le code")
keys = a.get("/api/account").get_json()["passkeys"]; ok(len(keys) == 2 and len(keys[1]["name"]) == 40, "deux passkeys listées, nom borné")
inv = lambda: a.post("/api/admin/invites", json={}).get_json()["code"]
new().post("/api/agent/register", json={"invite": inv(), "username": "bob", "password": "motdepasse-bob", "services": {"qbittorrent": True, "radarr": True}})
b = new(); b.post("/api/login", json={"username": "bob", "password": "motdepasse-bob"})
ok(b.delete(f"/api/account/passkeys/{keys[0]['id']}").status_code == 404 and login(mac) == 200, "un membre ne peut pas retirer la passkey d'un autre")
stolen = new(); login(phone, stolen); ok(stolen.get("/api/account").status_code == 200, "session ouverte sur le téléphone")
ok(a.delete(f"/api/account/passkeys/{keys[1]['id']}").status_code == 200 and stolen.get("/api/account").status_code == 401 and a.get("/api/account").status_code == 200, "passkey retirée : sa session est fermée, pas la mienne")
ok(login(phone) == 401 and login(mac) == 200, "passkey retirée : inutilisable, l'autre marche toujours")
bk = Key(); add(b, bk, pw="motdepasse-bob"); uid = sql("SELECT id FROM users WHERE username='bob'")[0][0]
a.post(f"/api/admin/users/{uid}/ban", json={"banned": True}); ok(login(bk) == 403, "membre suspendu : refusé même avec sa passkey")
a.delete(f"/api/admin/users/{uid}"); ok(login(bk) == 401 and sql("SELECT COUNT(*) FROM webauthn_keys")[0][0] == 1, "membre supprimé : ses passkeys aussi")
def url(u): sql("UPDATE settings SET value=? WHERE key='public_url'", u); return new().get("/api/me").get_json()["passkey_origin"]
ok([url(u) for u in ("http://potarr.example", "https://192.168.1.10:7676", "http://192.168.1.10", "", "https://[::1]")] == [None] * 5 and url("https://Potarr.example:443/x") == ORIGIN and url("https://p.example:8443") == "https://p.example:8443", "sans HTTPS ou par adresse IP : passkeys indisponibles")
ok(not a.get("/api/account").get_json()["passkeys"][0]["usable"] and login(mac, rp="p.example", origin="https://p.example:8443") == 401, "adresse du serveur changée : ancienne passkey signalée et refusée")
print(f"\n{n} vérifications passées")
