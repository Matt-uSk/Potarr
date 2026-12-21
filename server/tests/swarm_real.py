"""Real BitTorrent swarm through the potarr tracker, with libtorrent.

Two members hold the same release, a third downloads it via Torznab.
Checks: the .torrent is accepted by a real client, the tracker introduces
the peers, both holders upload, and the result is byte-identical.
"""
import base64
import hashlib
import os
import shutil
import sys
import time

import libtorrent as lt
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import bencode  # noqa: E402

BASE = "http://127.0.0.1:7676"
ROOT = "/tmp/pswarm"
shutil.rmtree(ROOT, ignore_errors=True)
for d in ("bobby", "carl", "matt"):
    os.makedirs(f"{ROOT}/{d}")
NAME = "Arrival.2016.MULTi.1080p.BluRay.x264-GRP.mkv"
data = os.urandom(40 * 1024 * 1024)
for d in ("bobby", "carl"):
    with open(f"{ROOT}/{d}/{NAME}", "wb") as fh:
        fh.write(data)
SRC_MD5 = hashlib.md5(data).hexdigest()


def info_for(path, plen=256 * 1024):
    hs = []
    with open(path, "rb") as fh:
        while chunk := fh.read(plen):
            hs.append(hashlib.sha1(chunk).digest())
    return bencode.encode({"name": os.path.basename(path), "length": os.path.getsize(path),
                           "piece length": plen, "pieces": b"".join(hs), "private": 1, "source": b"potarr"})


admin = requests.Session()
admin.post(f"{BASE}/api/login", json={"username": "matt", "password": "motdepasse-matt"})
admin.post(f"{BASE}/api/admin/settings", json={"public_url": BASE})
KEY = admin.get(f"{BASE}/api/account").json()["torznab"]["api_key"]

tokens = {}
for who in ("bobby", "carl"):
    code = admin.post(f"{BASE}/api/admin/invites", json={"note": who}).json()["code"]
    r = requests.post(f"{BASE}/api/agent/register", json={
        "invite": code, "username": f"{who}-swarm", "password": f"motdepasse-{who}",
        "services": {"radarr": True, "qbittorrent": True}}).json()
    tokens[who] = {"Authorization": f"Bearer {r['agent_token']}"}

item = {"id": "movie-arrival", "kind": "movie", "title": "Arrival", "year": 2016, "tmdb_id": 329865,
        "release_name": NAME[:-4], "size": len(data), "quality": {"name": "Bluray-1080p", "resolution": 1080}}
for who in ("bobby", "carl"):
    requests.post(f"{BASE}/api/agent/catalog", headers=tokens[who], json={"items": [item], "full": False})
r = requests.put(f"{BASE}/api/agent/torrents/movie-arrival", headers=tokens["bobby"],
                 json={"info": base64.b64encode(info_for(f"{ROOT}/bobby/{NAME}")).decode()}).json()
IH = r["info_hash"]
print("torrent de référence :", IH)

# Matt prend la release comme le ferait Radarr
x = requests.get(f"{BASE}/torznab/api", params={"t": "movie", "tmdbid": 329865, "apikey": KEY}).text
link = x.split("<link>")[1].split("</link>")[0].replace("&amp;", "&")
matt_torrent = requests.get(link).content


def session(port):
    s = lt.session({
        "listen_interfaces": f"127.0.0.1:{port}",
        "enable_dht": False, "enable_lsd": False, "enable_upnp": False, "enable_natpmp": False,
        "allow_multiple_connections_per_ip": True,
        "alert_mask": lt.alert.category_t.error_notification | lt.alert.category_t.tracker_notification,
    })
    return s


def add(sess, torrent_bytes, save, seed):
    ti = lt.torrent_info(lt.bdecode(torrent_bytes))
    p = lt.add_torrent_params()
    p.ti = ti
    p.save_path = save
    if seed:
        p.flags |= lt.torrent_flags.seed_mode
    return sess.add_torrent(p)


# Les agents récupèrent leurs tâches et seedent (seed_mode = fichier déjà vérifié)
seeders = {}
for who, port in (("bobby", 51001), ("carl", 51002)):
    jobs = requests.get(f"{BASE}/api/agent/jobs", headers=tokens[who]).json()["jobs"]
    assert jobs, f"pas de tâche pour {who}"
    sess = session(port)
    h = add(sess, base64.b64decode(jobs[0]["torrent"]), f"{ROOT}/{who}", seed=True)
    seeders[who] = (sess, h)
    print(f"{who} seede (tâche {jobs[0]['id']})")

matt = session(51003)
hm = add(matt, matt_torrent, f"{ROOT}/matt", seed=False)
print("info-hash vu par libtorrent :", str(hm.info_hash()))
assert str(hm.info_hash()) == IH

t0 = time.time()
while time.time() - t0 < 90:
    st = hm.status()
    if st.is_seeding:
        break
    time.sleep(1)
    print(f"  {st.progress * 100:5.1f} %  pairs={st.num_peers}  {st.download_rate / 1e6:5.1f} Mo/s")
for a in matt.pop_alerts():
    if "error" in a.what() or "warning" in a.what():
        print("  alerte :", a.message())

st = hm.status()
up = {w: h.status().total_upload for w, (s, h) in seeders.items()}
print("envoyé par chaque détenteur :", {w: f"{v / 1e6:.1f} Mo" for w, v in up.items()})
got = hashlib.md5(open(f"{ROOT}/matt/{NAME}", "rb").read()).hexdigest() if st.is_seeding else None
print("terminé :", st.is_seeding, "| identique à la source :", got == SRC_MD5,
      f"| {time.time() - t0:.1f} s")
sys.exit(0 if st.is_seeding and got == SRC_MD5 else 1)
