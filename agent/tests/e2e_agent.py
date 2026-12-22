"""End-to-end: Bobby's agent (real qBittorrent, fake Radarr/Sonarr) and Matt
downloading through Torznab with libtorrent."""
import hashlib
import json
import os
import sys
import time

import libtorrent as lt
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import bencode  # noqa: E402

SRV, AG, QB = "http://127.0.0.1:7676", "http://127.0.0.1:7677", "http://127.0.0.1:8181"
bench = json.load(open("/tmp/pa/bench.json"))
n = 0


def ok(cond, label):
    global n
    if not cond:
        print("ÉCHEC :", label)
        sys.exit(1)
    n += 1
    print("  ✓", label)


def md5(p):
    return hashlib.md5(open(p, "rb").read()).hexdigest()


lib_before = {k: (md5(bench[k]), os.stat(bench[k]).st_ino) for k in ("lib_a", "lib_d", "lib_s")}

print("serveur")
adm = requests.Session()
adm.post(f"{SRV}/api/setup", json={"username": "matt", "password": "motdepasse-matt", "public_url": SRV})
code = adm.post(f"{SRV}/api/admin/invites", json={"note": "Bobby", "days": 7}).json()["code"]
ok(bool(code), f"invitation créée ({code})")

print("assistant de l'agent")
ag = requests.Session()
r = ag.post(f"{AG}/api/setup/arr", json={"url": "http://127.0.0.1:7878", "api_key": "faux"}).json()
ok(not r["ok"] and "clé" in r["error"], f"mauvaise clé Radarr détectée ({r['error']})")
r = ag.post(f"{AG}/api/setup/arr", json={"url": "http://127.0.0.1:7878", "api_key": "radarr-key"}).json()
ok(r["ok"] and len(r["root_folders"]) == 2, "Radarr validé, 2 dossiers racine")
r = ag.post(f"{AG}/api/setup/qbit", json={"url": QB, "username": "admin", "password": "faux"}).json()
ok(not r["ok"], f"mauvais mot de passe qBit détecté ({r['error']})")
r = ag.post(f"{AG}/api/setup/qbit", json={"url": QB, "username": "admin", "password": "qbit-pass-bob"}).json()
ok(r["ok"] and r["version"] == "v4.6.3", "qBittorrent 4.6.3 validé")
ok(r["warning"] and "supprimer" in r["warning"], "règle « supprimer torrent ET fichiers » signalée")
radarr = {"enabled": True, "url": "http://127.0.0.1:7878", "api_key": "radarr-key", "root_folders": ["/tmp/pa/data/media/films"]}
sonarr = {"enabled": True, "url": "http://127.0.0.1:8989", "api_key": "sonarr-key", "root_folders": ["/tmp/pa/data/media/series"]}
r = ag.post(f"{AG}/api/setup/paths", json={"radarr": radarr, "sonarr": sonarr}).json()
ok(r["ok"] and all(x["state"] == "ok" for x in r["results"]), "accès aux fichiers vérifié sur un vrai fichier par dossier")
r = ag.post(f"{AG}/api/setup/paths", json={"radarr": dict(radarr, root_folders=["/tmp/pa/data/media/films", "/n/existe/pas"])}).json()
ok(r["ok"], "un dossier sans fichier connu n'est qu'un avertissement")
r = ag.post(f"{AG}/api/setup/server", json={"url": SRV, "invite": "AAAA-BBBB-CCCC-DDDD"}).json()
ok(not r["ok"] and "inconnu" in r["error"], "code d'invitation bidon refusé")
r = ag.post(f"{AG}/api/setup/server", json={"url": "http://127.0.0.1:7878", "invite": code}).json()
ok(not r["ok"], f"une adresse qui n'est pas un serveur potarr est refusée ({r['error']})")
r = ag.post(f"{AG}/api/setup/server", json={"url": SRV, "invite": code.lower()}).json()
ok(r["ok"], "serveur et code validés")
body = {"radarr": radarr, "sonarr": sonarr, "qbit": {"url": QB, "username": "admin", "password": "qbit-pass-bob"},
        "server": {"url": SRV, "invite": code}, "account": {"username": "bobby", "password": "motdepasse-bob", "agent_name": "NAS Bobby"}}
r = ag.post(f"{AG}/api/setup/finish", json=dict(body, qbit={"url": QB, "username": "admin", "password": "faux"})).json()
ok(not r["ok"] and requests.post(f"{SRV}/api/agent/invite/check", json={"code": code}).json()["ok"],
   "échec qBit à la fin : aucun compte créé, le code reste valable")
r = ag.post(f"{AG}/api/setup/finish", json=body).json()
ok(r["ok"] and r["torznab"]["url"] == f"{SRV}/torznab", "agent inscrit, Torznab renvoyé")
ok(requests.post(f"{AG}/api/setup/arr", json={}).status_code == 403, "assistant verrouillé ensuite")
raw = open("/tmp/pa/config/settings.json").read()
ok("radarr-key" not in raw and "qbit-pass-bob" not in raw, "clés et mots de passe chiffrés sur disque")

print("catalogue et préparation")
deadline = time.time() + 90
while time.time() < deadline:
    s = ag.get(f"{AG}/api/status").json()
    if s["last_sync"] and s["counts"]["needed"] == 0 and not s["prepare"]["current"] and s["prepare"]["queue"] == 0 \
            and s["prepare"]["exported"] + s["prepare"]["hashed"] >= 3:
        break
    if s["last_sync"] and s["prepare"]["queue"] == 0 and not s["prepare"]["current"]:
        ag.post(f"{AG}/api/sync")
    time.sleep(2)
print("    état :", {k: s["prepare"][k] for k in ("exported", "hashed", "queue")}, s["counts"], [e["msg"] for e in s["errors"]])
ok(s["counts"]["movies"] == 2 and s["counts"]["episodes"] == 1, "2 films et 1 épisode : le dossier non partagé est exclu")
ok(s["prepare"]["exported"] == 2 and s["prepare"]["hashed"] == 1 and s["prepare"]["packs"] == 1,
   "Arrival et l'épisode repris de qBit (l'épisode dans son pack de saison), seul Dune est haché")
ok(sum(s["prepare"]["reasons"].values()) == 1 and "retiré" in next(iter(s["prepare"]["reasons"])),
   f"raison affichée pour Dune : {s['prepare']['reasons']}")
ok(s["index"]["torrents"] == 2, "les 2 torrents terminés de qBit examinés")

conn_items = adm.get(f"{SRV}/api/catalog").json()
ok(conn_items["total"] == 3, "le serveur voit 3 titres")
import sqlite3  # noqa: E402
db = sqlite3.connect("/tmp/pcfg-bench/potarr.db")
rows = {r[0]: r[1:] for r in db.execute("SELECT i.local_id, i.release_name, t.name, t.files, i.source_hash FROM items i JOIN torrents t ON t.id=i.torrent_id")}
ok(rows["radarr-11"][0] == "Arrival.2016.MULTi.1080p.BluRay.x264-GRP" and rows["radarr-11"][2] >= 2,
   "Arrival publié sous son nom de release, torrent d'origine (mkv + nfo) réutilisé")
ok(rows["radarr-12"][1] == "Dune.2021.MULTi.2160p.WEB-DL.x265-GRP.mkv", "Dune : torrent nommé d'après la release, pas d'après le fichier renommé")
ok(rows["sonarr-700"][0] == "Severance.S01E03.1080p.WEB.x264-PACK",
   f"épisode catalogué sous son nom d'origine ({rows['sonarr-700'][0]})")
ok(rows["sonarr-700"][1] == bench["pack_name"] and rows["sonarr-700"][2] == 2,
   "épisode rattaché au pack de saison d'origine (2 fichiers), retrouvé par inode malgré un historique faux")
ok(all(r[3] is None or len(r[3]) == 40 for r in rows.values()), "hash d'origine normalisé")

print("téléchargement par Matt via Torznab")
KEY = adm.get(f"{SRV}/api/account").json()["torznab"]["api_key"]
sess = lt.session({"listen_interfaces": "127.0.0.1:51010", "enable_dht": False, "enable_lsd": False,
                   "enable_upnp": False, "enable_natpmp": False, "allow_multiple_connections_per_ip": True})
os.makedirs("/tmp/pa/matt", exist_ok=True)
handles = {}
for tmdb in (329865, 438631):
    x = requests.get(f"{SRV}/torznab/api", params={"t": "movie", "tmdbid": tmdb, "apikey": KEY}).text
    link = x.split("<link>")[1].split("</link>")[0].replace("&amp;", "&")
    tb = requests.get(link).content
    p = lt.add_torrent_params()
    p.ti = lt.torrent_info(lt.bdecode(tb))
    p.save_path = "/tmp/pa/matt"
    handles[tmdb] = sess.add_torrent(p)
deadline = time.time() + 240
while time.time() < deadline and not all(h.status().is_seeding for h in handles.values()):
    time.sleep(3)
    st = {t: f"{h.status().progress * 100:.0f}%/{h.status().num_peers}p" for t, h in handles.items()}
    jobs = [(j["name"], j["state"], j["detail"]) for j in ag.get(f"{AG}/api/status").json()["recent"]]
    print("   ", st, jobs)
x = requests.get(f"{SRV}/torznab/api", params={"t": "tvsearch", "tvdbid": 371980, "season": 1, "apikey": KEY}).text
ok(f"<title>{bench['pack_name']}</title>" in x, "Torznab : la saison est proposée sous le nom du pack d'origine")
ok('name="episode"' not in x, "Torznab : pas de numéro d'épisode sur un pack")
x3 = requests.get(f"{SRV}/torznab/api", params={"t": "tvsearch", "tvdbid": 371980, "season": 1, "ep": 3, "apikey": KEY}).text
ok(bench["pack_name"] in x3, "recherche de l'épisode 3 : le pack qui le contient est trouvé")
link = x.split("<link>")[1].split("</link>")[0].replace("&amp;", "&")
p = lt.add_torrent_params(); p.ti = lt.torrent_info(lt.bdecode(requests.get(link).content)); p.save_path = "/tmp/pa/matt"
handles["pack"] = sess.add_torrent(p)
deadline = time.time() + 120
while time.time() < deadline and not all(h.status().is_seeding for h in handles.values()):
    time.sleep(3)
ok(all(h.status().is_seeding for h in handles.values()), "les deux films et le pack téléchargés depuis le qBittorrent de Bobby")
ok(md5(f"/tmp/pa/matt/{bench['pack_name']}/Severance.S01E03.1080p.WEB.x264-PACK.mkv") == lib_before["lib_s"][0],
   "pack reçu complet, l'épisode identique à celui de la bibliothèque de Bobby")
ok(md5("/tmp/pa/matt/Arrival.2016.MULTi.1080p.BluRay.x264-GRP/Arrival.2016.MULTi.1080p.BluRay.x264-GRP.mkv") == lib_before["lib_a"][0],
   "Arrival identique, reçu dans son dossier de release d'origine (avec le nfo)")
ok(md5("/tmp/pa/matt/Dune.2021.MULTi.2160p.WEB-DL.x265-GRP.mkv") == lib_before["lib_d"][0],
   "Dune identique, reçu sous le nom de release (pas « Dune (2021) - WEBDL-2160p »)")

print("sécurité côté Bobby")
time.sleep(8)  # laisse qBit appliquer ses règles de partage (ratio ≥ 1 atteint)
qs = requests.Session()
qs.post(f"{QB}/api/v2/auth/login", data={"username": "admin", "password": "qbit-pass-bob"}, headers={"Referer": QB})
tors = qs.get(f"{QB}/api/v2/torrents/info").json()
potarr = [t for t in tors if "potarr" in (t.get("tags") or "")]
ok(len(potarr) == 3 and all(t["ratio_limit"] == -1 for t in potarr), "les 3 torrents potarr ont des limites de partage illimitées")
ok(any(t["ratio"] >= 1 for t in potarr), "ratio ≥ 1 atteint malgré la règle globale « supprimer avec les fichiers »")
for k, (h, ino) in lib_before.items():
    ok(os.path.exists(bench[k]) and md5(bench[k]) == h and os.stat(bench[k]).st_ino == ino, f"{k} intact (même contenu, même inode)")
ok(sum(1 for t in tors if t["category"] in ("radarr", "tv-sonarr")) == 2, "torrents d'origine (film et pack) toujours là, intacts")
pk = next(t for t in potarr if t["name"] == bench["pack_name"])
ok(pk["save_path"].rstrip("/") == os.path.dirname(bench["pack_dir"]), "pack seedé depuis le dossier du torrent d'origine, sans vérification ni copie")
ok(all(t["category"] == "potarr" for t in potarr), "torrents potarr dans leur propre catégorie (Radarr ne les importera pas)")
dune = next(t for t in potarr if t["name"].startswith("Dune"))
ok(dune["save_path"].rstrip("/") == os.path.dirname(bench["lib_d"]), "Dune seedé directement depuis la bibliothèque, sans copie")
print(f"\n{n} vérifications passées")
