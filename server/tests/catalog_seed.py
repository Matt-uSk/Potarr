"""Remplit un serveur neuf (7676) : 3 membres, ~300 films et quelques séries, quelques affiches."""
import os, random, sqlite3, sys, requests
B = os.environ.get("BASE", "http://127.0.0.1:7676"); CFG = sys.argv[1]
random.seed(4)
adm = requests.Session()
adm.post(f"{B}/api/setup", json={"username": "matt", "password": "motdepasse-matt", "public_url": B})
adm.post(f"{B}/api/login", json={"username": "matt", "password": "motdepasse-matt"})
svc = {"qbittorrent": True, "radarr": True, "sonarr": True}
tok = {}
for u in ("matt", "bobby", "carl"):
    body = {"username": u, "password": f"motdepasse-{u}", "services": svc}
    if u != "matt":
        body["invite"] = adm.post(f"{B}/api/admin/invites", json={}).json()["code"]
    tok[u] = requests.post(f"{B}/api/agent/register", json=body).json()["agent_token"]
names = ["Amélie", "Zodiac", "Arrival", "Blade Runner", "Le Fabuleux Destin", "Dune", "Heat", "Alien", "Inception", "Oppenheimer"]
films = []
for i in range(300):
    base = names[i % len(names)]
    res = random.choice([2160, 1080, 1080, 720, 576])
    films.append({"id": f"movie-{i}", "kind": "movie", "title": f"{base} {i}" if i >= len(names) else base,
                  "year": 1970 + (i * 7) % 55, "tmdb_id": 1000 + i, "release_name": f"Film.{i}.{res}p-GRP",
                  "size": random.randint(1, 60) * 10**9, "quality": {"name": f"X-{res}p", "resolution": res},
                  "added": f"2026-{1 + i % 12:02d}-{1 + i % 27:02d}T10:00:00Z"})
eps = [{"id": f"episode-{s}-{e}", "kind": "episode", "title": t, "tvdb_id": tv, "season": s, "episodes": [e],
        "release_name": f"{t}.S{s:02d}E{e:02d}.1080p-GRP", "size": 10**9, "quality": {"name": "W-1080p", "resolution": 1080}}
       for t, tv in (("Severance", 371980), ("The Office", 73244)) for s in (1, 2) for e in range(1, 6)]
own = {"matt": films[:120] + eps[:10], "bobby": films[100:250], "carl": films[200:] + eps}
for u, items in own.items():
    r = requests.post(f"{B}/api/agent/catalog", headers={"Authorization": f"Bearer {tok[u]}"}, json={"items": items}).json()
    assert r["accepted"] == len(items), r
# quelques affiches déjà en cache
db = sqlite3.connect(os.path.join(CFG, "potarr.db"))
os.makedirs(os.path.join(CFG, "posters"), exist_ok=True)
try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None
for i in range(0, 300, 3):
    path = os.path.join(CFG, "posters", f"movie-{1000 + i}.jpg")
    if Image:  # fausses affiches lisibles pour les captures
        hue = (i * 37) % 255
        im = Image.new("RGB", (342, 513), (40 + hue // 3, 60 + (hue * 2) % 120, 90 + hue // 2))
        d = ImageDraw.Draw(im); d.rectangle([20, 380, 322, 493], fill=(0, 0, 0))
        d.text((34, 420), films[i]["title"].upper(), fill=(255, 255, 255))
        im.save(path, quality=80)
    else:
        open(path, "wb").write(bytes.fromhex("ffd8ffd9"))
    db.execute("INSERT OR REPLACE INTO meta(kind, ext_id, tmdb_id, title, year, overview, poster, fetched_at) VALUES('movie',?,?,?,?,?,?,strftime('%s','now'))",
               (f"tmdb:{1000 + i}", 1000 + i, None, None, "", f"movie-{1000 + i}.jpg"))
db.commit(); print("ok")
# un pack de saison chez matt pour Severance S01 (5 épisodes d'1 Go)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import bencode  # noqa: E402
import base64  # noqa: E402
plen = 16 * 1024 * 1024; total = 5 * 10**9
info = {b"name": b"Severance.S01.1080p.WEB.x264-PACK", b"piece length": plen, b"private": 1, b"source": b"potarr",
        b"files": [{b"length": 10**9, b"path": [f"Severance.S01E0{e}.1080p.WEB.x264-PACK.mkv".encode()]} for e in range(1, 6)],
        b"pieces": os.urandom(20 * (-(-total // plen)))}
raw = bencode.encode(info)
for e in range(1, 6):
    r = requests.put(f"{B}/api/agent/torrents/episode-1-{e}", headers={"Authorization": f"Bearer {tok['matt']}"},
                     json={"info": base64.b64encode(raw).decode()})
    assert r.ok, r.text
print("pack ok")
