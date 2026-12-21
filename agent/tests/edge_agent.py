"""Edge cases, in-process against the real qBittorrent: data mismatch, cleanup scope."""
import base64, hashlib, logging, os, sys, time
os.environ["DATA_DIR"] = "/tmp/pa/edgecfg"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shutil; shutil.rmtree("/tmp/pa/edgecfg", ignore_errors=True)
from app.config import Settings, State
from app.worker import Agent
from app import torrents, bencode

n = 0
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)

s = Settings(); st = State()
s.update({"configured": True, "qbit": {"url": "http://127.0.0.1:8181", "username": "admin", "password": "qbit-pass-bob"}})
a = Agent(s, st, logging.getLogger("t"))
q = a.qbit()

print("fichier local différent du torrent")
d = "/tmp/pa/data/media/films/Autre (2020)"; os.makedirs(d, exist_ok=True)
mine = f"{d}/Autre (2020).mkv"
with open(mine, "wb") as fh: fh.write(os.urandom(4 * 1024 * 1024))
other = "/tmp/pa/other.mkv"
with open(other, "wb") as fh: fh.write(os.urandom(4 * 1024 * 1024))   # même taille, contenu différent
info = torrents.hash_file(other, "Autre.2020.1080p.WEB-GRP.mkv")
ih = torrents.info_hash(info)
tb = bencode.encode({"announce": "http://127.0.0.1:7676/announce?passkey=x", "info": bencode.decode(info)})
before = hashlib.md5(open(mine, "rb").read()).hexdigest()
a.catalog = {"radarr-99": {"id": "radarr-99", "size": os.path.getsize(mine), "_path": mine}}
job = {"id": 1, "info_hash": ih, "source_hash": None, "name": "Autre", "local_id": "radarr-99",
       "torrent": base64.b64encode(tb).decode()}
state, detail, reason = a.seed(job)
ok(state == "failed" and reason == "mismatch", f"vérification qBit échouée → échec « mismatch » ({detail})")
ok(q.get(ih) is None, "le torrent non conforme est retiré de qBit")
ok(os.path.exists(mine) and hashlib.md5(open(mine, "rb").read()).hexdigest() == before, "et le fichier local est intact")

job2 = dict(job, local_id="radarr-inconnu")
ok(a.seed(job2)[0] == "failed", "élément absent du catalogue local : échec propre, rien ajouté")
big = bencode.encode({"announce": "x", "info": {**bencode.decode(info), b"length": 123}})
ok(a.seed(dict(job, torrent=base64.b64encode(big).decode()))[2] == "mismatch", "taille différente : refus avant tout ajout")

print("nettoyage")
present = {t["hash"]: t for t in q.info(tag="potarr")}
# 1 torrent ajouté par l'agent (registre), 1 torrent étiqueté « potarr » par quelqu'un d'autre
mine_h, foreign_h = sorted(present)[:2]
st.mark_seeded(mine_h, {"name": "ajouté par l'agent"})
ok(a.cleanup() == 0, "rien n'est retiré avant le délai d'inactivité")
s.update({"seeding": {"idle_days": 1}})
real_time = time.time
time.time = lambda: real_time() + 2 * 86400           # deux jours plus tard
removed = a.cleanup()
time.time = real_time
after = {t["hash"] for t in q.info(tag="potarr")}
ok(removed == 1 and mine_h not in after, "torrent de l'agent inactif depuis 2 jours : retiré")
ok(foreign_h in after, "torrent étiqueté potarr mais absent du registre de l'agent : jamais touché")
for p in ("/tmp/pa/data/media/films/Arrival (2016)/Arrival (2016) - Bluray-1080p.mkv",
          "/tmp/pa/data/media/films/Dune (2021)/Dune (2021) - WEBDL-2160p.mkv"):
    ok(os.path.exists(p), f"fichier toujours présent : {os.path.basename(p)}")
print(f"\n{n} vérifications passées")
