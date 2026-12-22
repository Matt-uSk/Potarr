"""« Télécharger cette release » du site jusqu'à Radarr/Sonarr ou qBittorrent (banc neuf de run_bench.sh, après e2e_agent.py)."""
import base64, os, sqlite3, sys, time, requests
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app import bencode, torrents
SRV, AG, QB = "http://127.0.0.1:7676", "http://127.0.0.1:7677", "http://127.0.0.1:8181/api/v2"
KEYS = {7878: {"X-Api-Key": "radarr-key"}, 8989: {"X-Api-Key": "sonarr-key"}}
n = 0
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)
calls = lambda port, name: [c[name] for c in requests.get(f"http://127.0.0.1:{port}/_calls", headers=KEYS[port]).json() if name in c]
shown = lambda port, rel: requests.post(f"http://127.0.0.1:{port}/api/v3/_releases", headers=KEYS[port], json=rel)
matt = requests.Session(); matt.post(f"{SRV}/api/login", json={"username": "matt", "password": "motdepasse-matt"})
bob = requests.Session(); bob.post(f"{SRV}/api/login", json={"username": "bobby", "password": "motdepasse-bob"})
qb = requests.Session(); qb.headers["Referer"] = "http://127.0.0.1:8181"; qb.post(f"{QB}/auth/login", data={"username": "admin", "password": "qbit-pass-bob"})
inv = matt.post(f"{SRV}/api/admin/invites", json={}).json()["code"]
dora = requests.post(f"{SRV}/api/agent/register", json={"invite": inv, "username": "dora", "password": "motdepasse-dora", "agent_version": "0.6.0", "services": {"qbittorrent": True, "radarr": True, "sonarr": True}}).json()
H = {"Authorization": f"Bearer {dora['agent_token']}"}
def info(name, files=None):
    d = {"name": name, "piece length": 16384, "pieces": os.urandom(20 * (3 if files else 4)), "private": 1, "source": "potarr"}
    d.update({"files": [{"length": 20000, "path": [f]} for f in files]} if files else {"length": 60000})
    return bencode.encode(d)
matrix, matrix2, dune, one, pack = info("The.Matrix.1999.2160p-DORA.mkv"), info("The.Matrix.1999.720p-DORA.mkv"), info("Inception.2010-DORA.mkv"), info("Breaking.Bad.S01E02-DORA.mkv"), info("Breaking.Bad.S02-DORA", ["a.mkv", "b.mkv"])
heat = info("Heat.1995-DORA.mkv")
film = lambda i, tmdb, name: {"id": i, "kind": "movie", "title": name, "tmdb_id": tmdb, "release_name": name, "size": 60000}
ep = lambda i, s, e, name, size: {"id": i, "kind": "episode", "title": "Breaking Bad", "tvdb_id": 81189, "season": s, "episodes": [e], "release_name": name, "size": size}
requests.post(f"{SRV}/api/agent/catalog", headers=H, json={"items": [film("m1", 603, "The.Matrix.1999.2160p-DORA"), film("m2", 603, "The.Matrix.1999.720p-DORA"), film("m3", 27205, "Inception.2010-DORA"), film("m4", 949, "Heat.1995-DORA"),
    ep("e1", 1, 2, "Breaking.Bad.S01E02-DORA", 60000), ep("e2", 2, 1, "Breaking.Bad.S02E01-DORA", 20000), ep("e3", 2, 2, "Breaking.Bad.S02E02-DORA", 20000)]})
for i, raw in (("m1", matrix), ("m2", matrix2), ("m3", dune), ("m4", heat), ("e1", one), ("e2", pack), ("e3", pack)):
    r = requests.put(f"{SRV}/api/agent/torrents/{i}", headers=H, json={"info": base64.b64encode(raw).decode()}); assert r.status_code < 300 or r.status_code == 409, (i, r.text)
ih = torrents.info_hash
def ask(kind, ident, raw, sess=bob): return sess.post(f"{SRV}/api/requests", json={"kind": kind, ("tmdb_id" if kind == "movie" else "tvdb_id"): ident, "info_hash": ih(raw)})
def wait(kind, ident, raw, timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        for r in bob.get(f"{SRV}/api/title", params={"kind": kind, ("tmdb_id" if kind == "movie" else "tvdb_id"): ident}).json()["requests"]:
            if r["info_hash"] == ih(raw) and r["state"] in ("done", "failed"): return r
        time.sleep(1.5)
result = lambda raw, **k: {"guid": "g-" + ih(raw)[:6], "indexerId": 5, "infoHash": ih(raw).upper(), "rejected": True, **k}

print("Radarr")
t = bob.get(f"{SRV}/api/title", params={"kind": "movie", "tmdb_id": 603}).json()
ok(t["can_grab"] and {r["info_hash"] for r in t["releases"]} == {ih(matrix), ih(matrix2)}, "fiche : les deux versions de Dora, à choisir")
shown(7878, [{"guid": "autre", "indexerId": 1, "infoHash": "F" * 40}, result(matrix2), result(matrix)])
ok(ask("movie", 603, matrix).ok and ask("movie", 603, matrix).ok, "demande de la version 2160p (deux clics)")
r = wait("movie", 603, matrix); ok(r and r["detail"] == "téléchargement lancé par Radarr", f"agent : {r and r['detail']}")
add = calls(7878, "POST /movie"); ok(len(add) == 1 and add[0]["addOptions"] == {"searchForMovie": False}, "film ajouté sans recherche automatique, une seule fois")
g = calls(7878, "POST /release"); ok(len(g) == 1 and g[0]["guid"] == result(matrix)["guid"] and g[0]["movieId"] >= 100, "Radarr télécharge exactement cette version, malgré le refus du profil")
ok(not calls(7878, "POST /command"), "aucune autre recherche lancée")
ok(requests.get(f"{SRV}/api/agent/jobs", headers=H).json()["jobs"], "l'agent de Dora est réveillé pour seeder")

print("secours qBittorrent")
shown(7878, []); ask("movie", 949, heat); r = wait("movie", 949, heat)
ok(r and r["state"] == "done" and "catégorie radarr" in r["detail"] and "absente de ses indexeurs" in r["detail"], f"{r and r['detail']}")
ok(calls(7878, "POST /movie")[-1]["tmdbId"] == 949, "le film est bien dans Radarr, qui pourra donc l'importer")
q = qb.get(f"{QB}/torrents/info", params={"hashes": ih(heat)}).json()
ok(len(q) == 1 and q[0]["category"] == "radarr" and "potarr" not in q[0]["tags"], "dans la catégorie de Radarr, sans l'étiquette potarr (l'agent ne le retirera donc pas)")
ask("movie", 27205, dune); r = wait("movie", 27205, dune)
ok(r and r["state"] == "failed" and not qb.get(f"{QB}/torrents/info", params={"hashes": ih(dune)}).json(), f"film inconnu de Radarr : échec annoncé, rien dans qBittorrent ({r and r['detail']})")

print("Sonarr")
shown(8989, [result(one), result(pack, _only={"seasonNumber": 2})])
ask("episode", 81189, one); r = wait("episode", 81189, one)
ok(r and r["detail"] == "téléchargement lancé par Sonarr", f"épisode seul d'une série absente : {r and r['detail']}")
s = calls(8989, "POST /series")[0]; ok(s["addOptions"]["monitor"] == "none" and not any(x["monitored"] for x in s["seasons"]), "série ajoutée sans rien suivre")
m = calls(8989, "PUT /episode/monitor"); ok(len(m) == 1 and len(m[0]["episodeIds"]) == 1 and str(m[0]["episodeIds"][0]).endswith("12"), "seul S01E02 est suivi, après le chargement des épisodes")
g = calls(8989, "POST /release")[-1]; ok(g["episodeId"] == m[0]["episodeIds"][0], "Sonarr sait à quel épisode il correspond")
ask("episode", 81189, pack); r = wait("episode", 81189, pack)
ok(r and r["detail"] == "téléchargement lancé par Sonarr", "pack de saison")
g = calls(8989, "POST /release")[-1]; ok("episodeId" not in g and len(calls(8989, "PUT /episode/monitor")[-1]["episodeIds"]) == 2 and calls(8989, "GET /release")[-1].get("seasonNumber") == "2", "pack : recherche de la saison 2, ses 2 épisodes suivis")

print("refus")
ok(ask("movie", 27205, matrix).status_code == 404, "release d'un autre film : refusée")
ok(bob.post(f"{SRV}/api/requests", json={"kind": "movie", "tmdb_id": 603, "info_hash": "' OR 1=1"}).status_code == 404, "empreinte invalide : refusée")
def sql(q, *a):
    c = sqlite3.connect("/tmp/pcfg-bench/potarr.db", timeout=20); c.execute(q, a); c.commit(); c.close()
sql("UPDATE users SET agent_seen_at=? WHERE username='dora'", int(time.time()) - 900)
r = ask("movie", 603, matrix2); ok(r.status_code == 409 and "hors ligne" in r.json()["error"], "Dora hors ligne : refus expliqué, rien n'est envoyé")
sql("UPDATE users SET agent_seen_at=?, agent_version='0.5.0' WHERE username IN ('dora','bobby')", int(time.time()))
r = ask("movie", 603, matrix2); ok(r.status_code == 409 and "0.6.0" in r.json()["error"], "agent trop ancien : refus, sinon il ajouterait tout le titre")
print(f"\n{n} vérifications passées")
