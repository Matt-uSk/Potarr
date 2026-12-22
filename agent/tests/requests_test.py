"""« Ajouter à mon Radarr/Sonarr » depuis le serveur, via l'agent de Bobby (banc de run_bench.sh après e2e_agent.py)."""
import sys, time, requests
SRV, AG = "http://127.0.0.1:7676", "http://127.0.0.1:7677"
n = 0
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)
def wait_req(sess, kind, ident, key="tmdb_id", timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        r = sess.get(f"{SRV}/api/title", params={"kind": kind, key: ident}).json()
        if r["requests"] and r["requests"][0]["state"] in ("done", "failed"):
            return r["requests"][0]
        time.sleep(2)
    return None
calls = lambda port: requests.get(f"http://127.0.0.1:{port}/_calls", headers={"X-Api-Key": "radarr-key" if port == 7878 else "sonarr-key"}).json()

print("droits")
matt = requests.Session(); matt.post(f"{SRV}/api/login", json={"username": "matt", "password": "motdepasse-matt"})
r = matt.post(f"{SRV}/api/requests", json={"kind": "movie", "tmdb_id": 438631})
ok(r.status_code == 409 and "agent" in r.json()["error"], "sans agent : refus expliqué")
ok(matt.get(f"{SRV}/api/title", params={"kind": "movie", "tmdb_id": 438631}).json()["can_request"] is False, "fiche : bouton masqué sans agent")

ag = requests.Session(); ag.post(f"{AG}/api/login", json={"username": "bobby", "password": "motdepasse-bob"})
o = ag.get(f"{AG}/api/arr-options").json()
ok([p["name"] for p in o["radarr"]["profiles"]] == ["HD-1080p", "Ultra-HD"] and len(o["sonarr"]["roots"]) == 1, "profils et dossiers lus dans Radarr et Sonarr")
ag.post(f"{AG}/api/settings", json={"adding": {"radarr_profile": 7, "radarr_root": "/tmp/pa/data/media/films", "via_seerr": False}})

bob = requests.Session(); bob.post(f"{SRV}/api/login", json={"username": "bobby", "password": "motdepasse-bob"})
print("Radarr")
ok(bob.post(f"{SRV}/api/requests", json={"kind": "movie", "tmdb_id": 603}).ok, "demande : The Matrix")
bob.post(f"{SRV}/api/requests", json={"kind": "movie", "tmdb_id": 603})
res = wait_req(bob, "movie", 603)
ok(res and res["state"] == "done" and "ajouté à Radarr" in res["detail"], f"agent : {res and res['detail']}")
adds = [c["POST /movie"] for c in calls(7878) if "POST /movie" in c]
ok(len(adds) == 1, "un seul ajout malgré la demande envoyée deux fois")
m = adds[0]
ok(m["qualityProfileId"] == 7 and m["rootFolderPath"] == "/tmp/pa/data/media/films" and m["addOptions"]["searchForMovie"], "profil et dossier choisis dans l'agent, recherche lancée")
bob.post(f"{SRV}/api/requests", json={"kind": "movie", "tmdb_id": 438631})
res = wait_req(bob, "movie", 438631)
ok(res and "recherche lancée" in res["detail"] and {"name": "MoviesSearch", "movieIds": [2]} in [c.get("POST /command") for c in calls(7878)],
   "film déjà dans Radarr sans fichier : simple recherche")
bob.post(f"{SRV}/api/requests", json={"kind": "movie", "tmdb_id": 329865})
res = wait_req(bob, "movie", 329865)
ok(res and "fichier présent" in res["detail"], "film déjà présent : rien n'est relancé")

print("Sonarr")
bob.post(f"{SRV}/api/requests", json={"kind": "episode", "tvdb_id": 81189, "seasons": [2]})
res = wait_req(bob, "episode", 81189, "tvdb_id")
ok(res and "saison 2 suivie" in res["detail"], f"série, saison 2 seule : {res and res['detail']}")
sc = calls(8989)
add = next(c["POST /series"] for c in sc if "POST /series" in c)
ok(add["addOptions"] == {"monitor": "none", "searchForMissingEpisodes": False}
   and not any(s["monitored"] for s in add["seasons"])
   and [s["seasonNumber"] for s in next(c[k] for c in sc for k in c if k.startswith("PUT /series/"))["seasons"] if s["monitored"]] == [2], "ajoutée sans tout suivre, seule la saison 2 suivie")
mon = next(c["PUT /episode/monitor"] for c in sc if "PUT /episode/monitor" in c)
ok(len(mon["episodeIds"]) == 2 and all(str(i)[-2] == "2" for i in mon["episodeIds"]), "épisodes de la saison 2 suivis")
ok(any(c.get("POST /command") == {"name": "SeasonSearch", "seriesId": next(int(k.split("/")[2]) for c in sc for k in c if k.startswith("PUT /series/")), "seasonNumber": 2} for c in sc), "recherche de la saison 2")
bob.post(f"{SRV}/api/requests", json={"kind": "episode", "tvdb_id": 371980})
res = wait_req(bob, "episode", 371980, "tvdb_id")
sev = [c["POST /series"] for c in calls(8989) if "POST /series" in c][-1]
ok(res and res["state"] == "done" and sev["addOptions"] == {"monitor": "all", "searchForMissingEpisodes": True}, "série entière : tout suivi, recherche lancée")

print("Seerr")
r = ag.post(f"{AG}/api/services/seerr", json={"url": "http://127.0.0.1:5055", "api_key": "mauvaise"}).json()
ok(not r["ok"] and "refusée" in r["error"], "Seerr : mauvaise clé détectée")
r = ag.post(f"{AG}/api/services/seerr", json={"url": "http://127.0.0.1:5055", "api_key": "seerr-key"}).json()
ok(r["ok"], "Seerr : connexion OK")
ok(ag.post(f"{AG}/api/settings", json={"adding": {"via_seerr": True}}).status_code == 400, "passer par Seerr sans l'avoir configuré : refusé")
SE = f"{AG}/api/services/seerr"; seerr = lambda: ag.get(f"{AG}/api/settings").json()["settings"]
r = ag.post(SE, json={"url": "http://127.0.0.1:5055", "api_key": "", "save": True}).json()
ok(r["ok"] and "Sans clé" in r["warning"] and seerr()["seerr"]["url"], "adresse seule : enregistrée, avec un avertissement")
ok(ag.post(f"{AG}/api/settings", json={"adding": {"via_seerr": True}}).status_code == 400, "adresse seule : ajouts par Seerr refusés")
r = ag.post(SE, json={"url": "http://127.0.0.1:5999", "api_key": "k", "save": True}).json()
ok(not r["ok"] and seerr()["seerr"]["url"].endswith(":5055"), "Seerr injoignable avec une clé : rien d'enregistré")
ok(ag.post(SE, json={"url": "http://127.0.0.1:5055", "api_key": "seerr-key", "save": True}).json()["saved"], "Seerr enregistré depuis Connexions")
ag.post(f"{AG}/api/settings", json={"adding": {"via_seerr": True, "radarr_profile": 7}})
ok("seerr-key" not in open("/tmp/pa/config/settings.json").read(), "clé Seerr chiffrée sur disque")
ag.post(SE, json={"url": "http://127.0.0.1:5055", "api_key": "••••••••", "save": True})
ok(ag.get(f"{AG}/api/settings").json()["settings"]["adding"]["radarr_profile"] == 7, "enregistrer une partie des réglages ne remet pas le reste à zéro")
ok(ag.get(f"{AG}/api/settings").json()["settings"]["seerr"]["api_key"] == "••••••••", "clé Seerr masquée dans l'interface")
ag.post(SE, json={"url": "http://127.0.0.1:5055", "api_key": "••••••••", "save": True})
time.sleep(1)
bob.post(f"{SRV}/api/requests", json={"kind": "movie", "tmdb_id": 27205})
res = wait_req(bob, "movie", 27205)
reqs = requests.get("http://127.0.0.1:5055/_reqs").json()
ok(res and "Seerr" in res["detail"] and reqs == [{"mediaType": "movie", "mediaId": 27205}], f"film demandé à Seerr ({res and res['detail']}), clé masquée conservée")
bob.post(f"{SRV}/api/requests", json={"kind": "episode", "tvdb_id": 371980, "seasons": [1]})
time.sleep(25)
reqs = requests.get("http://127.0.0.1:5055/_reqs").json()
ok({"mediaType": "tv", "mediaId": 95396, "seasons": [1]} in reqs, "série : Seerr reçoit l'identifiant TMDB (retrouvé depuis TVDB) et la saison")

print("priorités")
inv = matt.post(f"{SRV}/api/admin/invites", json={}).json()["code"]
carl = requests.post(f"{SRV}/api/agent/register", json={"invite": inv, "username": "carl", "password": "motdepasse-carl",
                     "services": {"qbittorrent": True, "radarr": True}}).json()
H = {"Authorization": f"Bearer {carl['agent_token']}"}
requests.post(f"{SRV}/api/agent/catalog", headers=H, json={"items": [
    {"id": "radarr-1", "kind": "movie", "title": "Heat", "year": 1995, "tmdb_id": 949, "release_name": "Heat.1995.1080p-GRP", "size": 10**9},
    {"id": "radarr-2", "kind": "movie", "title": "Alien", "year": 1979, "tmdb_id": 348, "release_name": "Alien.1979.1080p-GRP", "size": 10**9}]})
ok(requests.get(f"{SRV}/api/agent/jobs", headers=H).json()["priority"] == [], "aucune priorité au départ")
KEY = matt.get(f"{SRV}/api/account").json()["torznab"]["api_key"]
requests.get(f"{SRV}/torznab/api", params={"t": "movie", "tmdbid": 949, "apikey": KEY})
ok(requests.get(f"{SRV}/api/agent/jobs", headers=H).json()["priority"] == ["radarr-1"], "recherche Radarr d'un pote sur Heat : Heat passe en priorité chez carl")
bob.post(f"{SRV}/api/requests", json={"kind": "movie", "tmdb_id": 348})
ok(set(requests.get(f"{SRV}/api/agent/jobs", headers=H).json()["priority"]) == {"radarr-1", "radarr-2"}, "« Ajouter » d'un pote sur Alien : Alien aussi")

print("liens")
ag.post(f"{AG}/api/settings", json={"agent_url": "http://192.168.0.50:7677/"})
end = time.time() + 75
while time.time() < end and not bob.get(f"{SRV}/api/me").json()["user"]["agent_url"]:
    time.sleep(3)
ok(bob.get(f"{SRV}/api/me").json()["user"]["agent_url"] == "http://192.168.0.50:7677", "adresse de l'agent transmise au serveur (lien « Mon agent »)")
ok(ag.get(f"{AG}/api/status").json()["server"]["url"] == SRV, "adresse du serveur dans le tableau de bord de l'agent")
ag.post(f"{AG}/api/settings", json={"links": {"radarr": "http://192.168.0.50:7878/", "sonarr": "javascript:alert(1)"}})
ok(ag.get(f"{AG}/api/settings").json()["settings"]["links"] == {"radarr": "http://192.168.0.50:7878", "sonarr": ""}, "adresses « Ouvrir dans… » enregistrées et relues, adresse invalide refusée")
ok(ag.post(SE, json={"url": "", "api_key": "••••••••", "save": True}).json().get("disabled") and seerr()["seerr"] == {"url": "", "api_key": ""} and not seerr()["adding"]["via_seerr"], "adresse vidée : Seerr et le passage par Seerr désactivés")
print(f"\n{n} vérifications passées")
