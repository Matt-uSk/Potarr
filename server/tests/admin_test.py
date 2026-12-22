"""Un membre ordinaire, un agent ou un visiteur n'atteint aucune route d'administration (sans réseau)."""
import os, re, shutil, sys
D = "/tmp/potarr-admin"; shutil.rmtree(D, ignore_errors=True); os.environ.update(DATA_DIR=D, WAN_AUTODETECT="0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app
app = create_app(); adm, bob, anon = (app.test_client() for _ in range(3)); n = 0
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)
adm.post("/api/setup", json={"username": "matt", "password": "motdepasse-matt", "public_url": "http://p.test"})
code = adm.post("/api/admin/invites", json={}).get_json()["code"]
r = anon.post("/api/agent/register", json={"invite": code, "username": "bob", "password": "motdepasse-bob", "is_admin": True, "services": {"qbittorrent": True, "radarr": True}}).get_json()
H = {"Authorization": "Bearer " + r["agent_token"]}
assert bob.post("/api/login", json={"username": "bob", "password": "motdepasse-bob"}).status_code == 200
routes = [(m, re.sub(r"<[^>]+>", "1", x.rule)) for x in app.url_map.iter_rules() if "admin" in x.rule for m in x.methods - {"HEAD", "OPTIONS"}]
for m, p in sorted(routes, key=lambda x: x[1]):
    codes = [bob.open(p, method=m, json={}).status_code, anon.open(p, method=m, json={}).status_code, anon.open(p, method=m, json={}, headers=H).status_code]
    ok(all(c in (401, 403) for c in codes), f"{m} {p} : membre {codes[0]}, visiteur {codes[1]}, agent {codes[2]}")
ok(len(routes) >= 6, f"{len(routes)} routes d'administration essayées")
ok(adm.get("/api/admin/users").status_code == 200 or any(adm.open(p, method=m).status_code == 200 for m, p in routes if m == "GET"), "l'admin, lui, y accède")
ok(bob.get("/api/me").get_json().get("is_admin") in (False, 0, None) and not bob.get("/api/account").get_json()["is_admin"], "« is_admin » envoyé à l'inscription est ignoré")
ok(bob.post("/api/setup", json={"username": "x", "password": "motdepasse-x", "public_url": "http://x"}).status_code in (403, 409), "l'installation ne peut pas être refaite")
print(f"\n{n} vérifications passées")
