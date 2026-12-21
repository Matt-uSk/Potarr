"""End-to-end test of the potarr server with simulated agents."""
import base64
import hashlib
import os
import sys
import urllib.parse

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import bencode  # noqa: E402

import os
BASE = os.environ.get("BASE", "http://127.0.0.1:7676")
MEDIA = "/tmp/pmedia"
ok_count = 0


def check(cond, label):
    global ok_count
    if not cond:
        print("ÉCHEC :", label)
        sys.exit(1)
    ok_count += 1
    print("  ✓", label)


def make_info(path, piece_len=256 * 1024, private=True, source=b"potarr"):
    h = []
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(piece_len)
            if not chunk:
                break
            h.append(hashlib.sha1(chunk).digest())
    info = {"name": os.path.basename(path), "length": os.path.getsize(path),
            "piece length": piece_len, "pieces": b"".join(h)}
    if private:
        info["private"] = 1
    if source:
        info["source"] = source
    return bencode.encode(info)


os.makedirs(MEDIA, exist_ok=True)
FILM = os.path.join(MEDIA, "Dune.2021.MULTi.2160p.WEB-DL.x265-GRP.mkv")
if not os.path.exists(FILM):
    with open(FILM, "wb") as fh:
        fh.write(os.urandom(3_000_000))
SIZE = os.path.getsize(FILM)

print("1. assistant administrateur")
s_admin = requests.Session()
r = s_admin.post(f"{BASE}/api/setup", json={"username": "matt", "password": "short", "public_url": "https://potarr.example"})
check(r.status_code == 400, "mot de passe trop court refusé")
r = s_admin.post(f"{BASE}/api/setup", json={"username": "matt", "password": "motdepasse-matt", "public_url": "https://potarr.example"})
check(r.ok, "serveur configuré")
r = requests.post(f"{BASE}/api/setup", json={"username": "evil", "password": "motdepasse-evil", "public_url": "https://x.example"})
check(r.status_code == 403, "assistant verrouillé après configuration")
check(s_admin.get(f"{BASE}/api/me").json()["user"]["is_admin"], "session admin ouverte")

print("2. invitations")
codes = [s_admin.post(f"{BASE}/api/admin/invites", json={"note": n, "days": 7}).json()["code"] for n in ("Bobby", "Carl")]
check(all(len(c) == 19 for c in codes), f"codes créés ({codes[0]})")
check(requests.post(f"{BASE}/api/agent/invite/check", json={"code": codes[0]}).json()["ok"], "code valide")
check(not requests.post(f"{BASE}/api/agent/invite/check", json={"code": "AAAA-BBBB-CCCC-DDDD"}).json()["ok"], "code bidon rejeté")

print("3. inscription des agents")
svc = {"radarr": True, "sonarr": True, "qbittorrent": True}
r = requests.post(f"{BASE}/api/agent/register", json={"invite": codes[0], "username": "bobby", "password": "motdepasse-bob", "services": {"radarr": True}})
check(r.status_code == 400, "inscription refusée sans qBittorrent validé")
bob = requests.post(f"{BASE}/api/agent/register", json={"invite": codes[0], "username": "bobby", "password": "motdepasse-bob", "services": svc, "agent_name": "NAS Bobby"}).json()
check(bob.get("ok") and bob["agent_token"], "bobby inscrit")
r = requests.post(f"{BASE}/api/agent/register", json={"invite": codes[0], "username": "bobby2", "password": "motdepasse-bob", "services": svc})
check(r.status_code == 403, "code déjà utilisé refusé")
carl = requests.post(f"{BASE}/api/agent/register", json={"invite": codes[1].lower(), "username": "carl", "password": "motdepasse-carl", "services": svc}).json()
check(carl.get("ok"), "carl inscrit (code saisi en minuscules)")
HB = {"Authorization": f"Bearer {bob['agent_token']}"}
HC = {"Authorization": f"Bearer {carl['agent_token']}"}
check(requests.get(f"{BASE}/api/agent/jobs", headers={"Authorization": "Bearer faux"}).status_code == 401, "jeton d'agent invalide refusé")

print("4. catalogue")
film = {"id": "movie-11", "kind": "movie", "title": "Dune", "year": 2021, "tmdb_id": 438631, "imdb_id": "tt1160419",
        "release_name": "Dune.2021.MULTi.2160p.WEB-DL.x265-GRP", "size": SIZE,
        "quality": {"name": "WEBDL-2160p", "resolution": 2160}, "languages": ["French", "English"],
        "source_hash": "AB" * 20, "added": "2026-12-01T10:00:00Z"}
ep = {"id": "episode-7", "kind": "episode", "title": "Severance", "tvdb_id": 371980, "season": 1, "episodes": [3],
      "release_name": "Severance.S01E03.MULTi.1080p.WEB.x264-GRP", "size": 1_000_000,
      "quality": {"name": "WEBDL-1080p", "resolution": 1080}}
r = requests.post(f"{BASE}/api/agent/catalog", headers=HB, json={"items": [film, ep, {"kind": "movie"}]}).json()
check(r["accepted"] == 2 and r["rejected"] == 1, "2 acceptés, 1 rejeté")
check({n["id"] for n in r["needed"]} == {"movie-11", "episode-7"}, "les deux attendent un torrent")
check(r["needed"][0]["source_hash"] in ("ab" * 20, None), "source_hash normalisé en minuscules")

print("5. torrents")
bad = make_info(FILM, private=False)
r = requests.put(f"{BASE}/api/agent/torrents/movie-11", headers=HB, json={"info": base64.b64encode(bad).decode()})
check(r.status_code == 422 and "privé" in r.json()["error"], "torrent non privé refusé")
bad = make_info(FILM, source=b"YGG")
r = requests.put(f"{BASE}/api/agent/torrents/movie-11", headers=HB, json={"info": base64.b64encode(bad).decode()})
check(r.status_code == 422 and "source" in r.json()["error"], "torrent sans source=potarr refusé")
info = make_info(FILM)
IH = hashlib.sha1(info).hexdigest()
r = requests.put(f"{BASE}/api/agent/torrents/movie-11", headers=HB, json={"info": base64.b64encode(info).decode()})
check(r.ok and r.json()["info_hash"] == IH, "torrent stocké, info-hash identique")
r = requests.put(f"{BASE}/api/agent/torrents/inconnu", headers=HB, json={"info": base64.b64encode(info).decode()})
check(r.status_code == 404, "élément inconnu refusé")

print("6. adoption par un second détenteur")
r = requests.post(f"{BASE}/api/agent/catalog", headers=HC, json={"items": [dict(film, id="movie-99")]}).json()
check(r["needed"] == [], "carl n'a rien à hacher : il adopte le torrent existant")
r = requests.get(f"{BASE}/api/agent/torrents/movie-99", headers=HC).json()
check(r["info_hash"] == IH, "carl obtient le torrent de référence")
other = make_info(FILM, piece_len=512 * 1024)
r = requests.put(f"{BASE}/api/agent/torrents/movie-99", headers=HC, json={"info": base64.b64encode(other).decode()})
check(r.status_code == 409 and r.json()["info_hash"] == IH, "une 2e version de la même release est refusée (un seul essaim)")

print("7. Torznab")
acct = s_admin.get(f"{BASE}/api/account").json()
KEY = acct["torznab"]["api_key"]
check(acct["torznab"]["url"] == "https://potarr.example/torznab", "URL Torznab basée sur l'adresse publique")
check("<caps>" in requests.get(f"{BASE}/torznab/api?t=caps").text, "caps sans clé")
check(requests.get(f"{BASE}/torznab/api?t=movie&tmdbid=438631").status_code == 401, "recherche sans clé refusée")
x = requests.get(f"{BASE}/torznab/api", params={"t": "movie", "tmdbid": 438631, "apikey": KEY, "cat": "2000,2045"}).text
check(x.count("<item>") == 1 and IH in x, "film trouvé par tmdbid, une seule ligne malgré 2 détenteurs")
check('name="seeders" value="2"' in x, "2 sources annoncées (bobby et carl)")
check("https://potarr.example/torznab/download/" in x, "lien de téléchargement sur l'adresse publique")
x = requests.get(f"{BASE}/torznab/api", params={"t": "movie", "imdbid": "1160419", "apikey": KEY}).text
check(x.count("<item>") == 1, "film trouvé par imdbid")
x = requests.get(f"{BASE}/torznab/api", params={"t": "tvsearch", "tvdbid": 371980, "season": 1, "ep": 3, "apikey": KEY}).text
check(x.count("<item>") == 0, "épisode sans torrent pas encore proposé")
s_c = requests.Session()
s_c.post(f"{BASE}/api/login", json={"username": "carl", "password": "motdepasse-carl"})
ckey = s_c.get(f"{BASE}/api/account").json()["torznab"]["api_key"]
x = requests.get(f"{BASE}/torznab/api", params={"t": "movie", "tmdbid": 438631, "apikey": ckey}).text
check(x.count("<item>") == 0, "carl ne se voit pas proposer ce qu'il a déjà")

print("8. .torrent personnalisé")
r = requests.get(f"{BASE}/torznab/download/{IH}", params={"apikey": KEY})
check(r.ok and r.headers["Content-Type"].startswith("application/x-bittorrent"), ".torrent servi")
t = bencode.decode(r.content)
check(hashlib.sha1(t[b"__info_raw__"]).hexdigest() == IH, "info-hash du .torrent inchangé")
ann = t[b"announce"].decode()
check(ann.startswith("https://potarr.example/announce?passkey="), "announce personnalisé (/announce?passkey=…)")
admin_pk = ann.split("passkey=", 1)[1]

print("9. tâches de seed")
jb = requests.get(f"{BASE}/api/agent/jobs", headers=HB).json()["jobs"]
jc = requests.get(f"{BASE}/api/agent/jobs", headers=HC).json()["jobs"]
check(len(jb) == 1 and len(jc) == 1, "une tâche pour bobby et une pour carl")
tb = bencode.decode(base64.b64decode(jb[0]["torrent"]))
check(tb[b"announce"].decode().endswith(f"passkey={bob['passkey']}"), "le torrent de la tâche porte la passkey de bobby")
check(jb[0]["local_id"] == "movie-11" and jb[0]["source_hash"] == "ab" * 20, "tâche avec l'id local et le hash d'origine")
check(requests.get(f"{BASE}/api/agent/jobs", headers=HB).json()["jobs"] == [], "une tâche n'est distribuée qu'une fois")
requests.get(f"{BASE}/torznab/download/{IH}", params={"apikey": KEY})
check(requests.get(f"{BASE}/api/agent/jobs", headers=HB).json()["jobs"] == [], "pas de doublon de tâche en cours")
check(requests.post(f"{BASE}/api/agent/jobs/{jb[0]['id']}", headers=HB, json={"state": "done"}).ok, "tâche terminée")

print("10. tracker")


def announce(passkey, peer, port, left, event="", ip_note=""):
    q = urllib.parse.urlencode({"passkey": passkey, "info_hash": bytes.fromhex(IH), "peer_id": peer, "port": port,
                                "uploaded": 0, "downloaded": 0, "left": left, "compact": 1, "event": event})
    return bencode.decode(requests.get(f"{BASE}/announce?{q}").content)


a = announce(bob["passkey"], b"-qB5230-bobbybobbybo", 51413, 0, "started")
check(a[b"complete"] == 1 and a[b"peers"] == b"", "bobby annonce en seed, seul pour l'instant")
a = announce(admin_pk, b"-qB5230-mattmattmatt", 6881, SIZE, "started")
check(a[b"complete"] == 1 and len(a[b"peers"]) == 6, "matt reçoit bobby comme pair")
check(a[b"peers"][4:6] == (51413).to_bytes(2, "big"), "le port de bobby est le bon")
check(b"failure reason" in announce("passkeyinconnue", b"-qB5230-xxxxxxxxxxxx", 1, 0), "passkey inconnue refusée")
q = urllib.parse.urlencode({"info_hash": b"\x00" * 20, "peer_id": b"-qB5230-mattmattmatt", "port": 6881, "left": 1})
check(b"non enregistr" in requests.get(f"{BASE}/{admin_pk}/announce?{q}").content, "torrent inconnu refusé")
a = announce(bob["passkey"], b"-qB5230-bobbybobbybo", 51413, 0, "stopped")
a = announce(admin_pk, b"-qB5230-mattmattmatt", 6881, SIZE)
check(a[b"complete"] == 0, "bobby parti : plus de seeder")
jb = requests.get(f"{BASE}/api/agent/jobs", headers=HB).json()["jobs"]
check(len(jb) == 1, "le tracker relance une tâche chez bobby faute de seeder")

print("11. suspension")
users = s_admin.get(f"{BASE}/api/admin/overview").json()["users"]
cid = next(u["id"] for u in users if u["username"] == "carl")
announce(carl["passkey"], b"-qB5230-carlcarlcarl", 40000, 0, "started")
check(s_admin.post(f"{BASE}/api/admin/users/{cid}/ban", json={"banned": True}).ok, "carl suspendu")
check(b"suspendu" in announce(carl["passkey"], b"-qB5230-carlcarlcarl", 40000, 0)[b"failure reason"], "tracker : carl refusé")
check(requests.get(f"{BASE}/api/agent/jobs", headers=HC).status_code == 403, "agent de carl refusé")
a = announce(admin_pk, b"-qB5230-mattmattmatt", 6881, SIZE)
check(a[b"peers"] == b"", "carl retiré de l'essaim des autres")
x = requests.get(f"{BASE}/torznab/api", params={"t": "movie", "tmdbid": 438631, "apikey": KEY}).text
check('name="seeders" value="1"' in x, "carl ne compte plus comme source")
s_carl = requests.Session()
check(s_carl.post(f"{BASE}/api/login", json={"username": "carl", "password": "motdepasse-carl"}).status_code == 403, "connexion web de carl refusée")
check(s_admin.post(f"{BASE}/api/admin/users/{cid}/ban", json={"banned": False}).ok, "carl réactivé")

print("12. interface web")
s_bob = requests.Session()
check(s_bob.post(f"{BASE}/api/login", json={"username": "bobby", "password": "motdepasse-bob"}).ok, "bobby se connecte avec le compte créé par l'agent")
cat = s_bob.get(f"{BASE}/api/catalog").json()
check(cat["total"] == 2, "catalogue : 2 titres (film + série)")
d = s_bob.get(f"{BASE}/api/title", params={"kind": "movie", "tmdb_id": 438631}).json()
check(len(d["releases"]) == 1 and set(d["releases"][0]["holders"]) == {"bobby", "carl"} and d["releases"][0]["mine"], "fiche : une release, deux détenteurs, marquée « tu l'as »")
check(s_bob.get(f"{BASE}/api/admin/overview").status_code == 403, "bobby n'a pas accès à l'administration")
check(s_bob.get(f"{BASE}/posters/../potarr.db").status_code == 404, "pas de traversée de répertoire sur les affiches")

print("13. retrait d'un élément du catalogue")
r = requests.post(f"{BASE}/api/agent/catalog", headers=HB, json={"items": [film]}).json()
check(r["removed"] == 1 and r["total"] == 1, "l'épisode retiré du catalogue de bobby disparaît")

print(f"\n{ok_count} vérifications passées")

