"""Rattacher un agent à un compte existant (admin, réinstallation) sans invitation."""
import requests, sys
import os
B = os.environ.get("BASE", "http://127.0.0.1:7676"); svc = {"qbittorrent": True, "radarr": True}; n = 0
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)
adm = requests.Session(); adm.post(f"{B}/api/login", json={"username": "matt", "password": "motdepasse-matt"})
before = adm.get(f"{B}/api/account").json()["torznab"]["api_key"]
r = requests.post(f"{B}/api/agent/register", json={"username": "matt", "password": "mauvais-mdp-xx", "services": svc})
ok(r.status_code == 409 and "mot de passe" in r.json()["error"], "compte existant + mauvais mot de passe : refusé")
r = requests.post(f"{B}/api/agent/register", json={"username": "nouveau", "password": "motdepasse-nouv", "services": svc})
ok(r.status_code == 403 and "requis" in r.json()["error"], "nouveau compte sans code : refusé")
r = requests.post(f"{B}/api/agent/register", json={"username": "matt", "password": "motdepasse-matt", "services": {"radarr": True}})
ok(r.status_code == 400, "qBittorrent toujours exigé")
r = requests.post(f"{B}/api/agent/register", json={"username": "matt", "password": "motdepasse-matt", "services": svc, "agent_name": "Syno"})
d = r.json(); ok(r.ok and d["torznab"]["api_key"] == before, "admin : agent rattaché sans code, clé Torznab inchangée")
h = {"Authorization": f"Bearer {d['agent_token']}"}
ok(requests.post(f"{B}/api/agent/heartbeat", json={}, headers=h).ok, "le nouveau jeton d'agent fonctionne")
r2 = requests.post(f"{B}/api/agent/register", json={"username": "matt", "password": "motdepasse-matt", "services": svc}).json()
ok(requests.post(f"{B}/api/agent/heartbeat", json={}, headers=h).status_code == 401, "réinstallation : l'ancien jeton est révoqué")
ok(adm.get(f"{B}/api/me").json()["user"]["is_admin"], "le compte reste admin")
print(f"\n{n} vérifications passées")
