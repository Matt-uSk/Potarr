"""Test du port, filtre « Mieux que ma version » et notifications (sans Internet)."""
import http.server, json, os, shutil, sqlite3, sys, threading, time, urllib.parse
D = "/tmp/potarr-ports"; shutil.rmtree(D, ignore_errors=True); os.environ.update(DATA_DIR=D, WAN_AUTODETECT="0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app, notify, ports
n = 0
def ok(c, l, i=""):
    global n
    if not c: print("ÉCHEC :", l, i); sys.exit(1)
    n += 1; print("  ✓", l)

# ---------------------------------------------------------------- port
WAN, BOB, VPN = "85.1.1.1", "81.2.2.2", "45.3.3.3"
opened, tried = set(), []
ports.reach = lambda ip, port, timeout=5: (tried.append((ip, port)), (ip, port) in opened)[1]
P = ports.Ports(lambda: WAN, background=False); st = lambda u: P.view(u)["state"]
def later(u, s): P.info[u]["at"] -= s
opened.add((BOB, 6881)); P.heartbeat(2, BOB, 6881, True, True)
ok(st(2) == "open" and tried == [(BOB, 6881)], "membre extérieur : testé par le serveur, port ouvert")
P.heartbeat(2, BOB, 6881, True, True); ok(len(tried) == 1, "pas de nouveau test à chaque contact")
opened.clear(); later(2, 7 * 3600); P.heartbeat(2, BOB, 6881, True, True)
ok(st(2) == "open", "un seul échec ne suffit pas"); later(2, 60); P.heartbeat(2, BOB, 6881, True, True)
ok(st(2) == "closed", "confirmé une minute plus tard : fermé")
P.heartbeat(2, BOB, 6881, False, True); ok(st(2) == "closed", "qBittorrent arrêté : pas de nouveau verdict")
P.announce(2, VPN, 7000); opened.add((VPN, 7000)); P.heartbeat(2, BOB, 6881, True, True)
ok(st(2) == "open", "VPN : l'adresse vue par le tracker est testée aussi")
P.announce(2, "2a02::1", 7000); ok(P.announced[2][0] == VPN, "annonce IPv6 : la cible ne change pas")
P.heartbeat(1, "192.168.1.5", 5555, True, True)
ok(st(1) == "unknown" and not any(ip == WAN for ip, _ in tried), "réseau du serveur : jamais testé d'ici")
pr = P.for_tester(2); ok(len(pr) == 1 and (pr[0]["ip"], pr[0]["port"]) == (WAN, 5555), "l'agent d'un pote reçoit le test", pr)
ok(not P.for_tester(2) and not P.probe_result(3, pr[0]["id"], True), "donné une fois, et seul cet agent peut répondre")
P.probe_result(2, pr[0]["id"], True); ok(st(1) == "open", "réponse du pote : ouvert")
Q = ports.Ports(lambda: WAN, background=False); Q.heartbeat(1, "172.18.0.1", 5555, True, True)
ok(Q.view(1)["reason"] == "no_friend", "aucun pote disponible : expliqué"); Q.heartbeat(1, WAN, 5555, True, True)
ok(Q.view(1)["reason"] == "no_friend" and 1 not in Q.testers, "qui revient par l'IP publique du serveur est du même réseau")
Q.heartbeat(3, "9.9.9.9", 1, True, True, proxied=True); ok(Q.view(3)["reason"] == "proxy" and 3 not in Q.testers, "proxy mal réglé : pas de faux « fermé »")
Q.heartbeat(4, "9.9.9.9", None, True); ok(Q.view(4)["reason"] == "no_port", "port inconnu")
Q.heartbeat(5, "2606:4700::1", 80, True); ok(st(1) and Q.view(5)["state"] == "unknown", "échec en IPv6 seule : pas de verdict")

# ---------------------------------------------------------------- app
got, code = [], [204]
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        got.append((self.path, self.rfile.read(int(self.headers["Content-Length"])).decode())); self.send_response(code[0])
        if code[0] == 302: self.send_header("Location", "/ailleurs")
        self.end_headers()
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
HOOK = f"http://127.0.0.1:{srv.server_port}/hook"
app = create_app(); web = app.test_client(); PW = "motdepasse-matt"
web.post("/api/setup", json={"username": "matt", "password": PW, "public_url": "http://p.test"})
def sql(q, *a):
    c = sqlite3.connect(D + "/potarr.db"); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r
def member(name):
    inv = web.post("/api/admin/invites", json={}).get_json()["code"]
    r = web.post("/api/agent/register", json={"invite": inv, "username": name, "password": "motdepasse-" + name, "services": {"qbittorrent": True, "radarr": True}}).get_json()
    c = app.test_client(); assert c.post("/api/login", json={"username": name, "password": "motdepasse-" + name}).get_json()["ok"]
    return {"Authorization": "Bearer " + r["agent_token"]}, c
bob, bobw = member("bob"); carl, _ = member("carl")
mov = lambda i, t, tm, res: {"id": i, "kind": "movie", "title": t, "tmdb_id": tm, "release_name": f"{t}.{res}", "size": 1000 + res, "quality": {"name": "x", "resolution": res}}
ep = lambda i, e, res: {"id": i, "kind": "episode", "title": "Serie", "tvdb_id": 9, "season": 1, "episodes": [e], "release_name": f"S.S01E{e}.{res}", "size": 500 + res + e, "quality": {"name": "x", "resolution": res}}
web.post("/api/agent/catalog", headers=bob, json={"items": [mov("a", "A", 1, 1080), mov("b", "B", 2, 1080), mov("d", "D", 4, 0), ep("e1", 1, 1080)]})
web.post("/api/agent/catalog", headers=carl, json={"items": [mov("a", "A", 1, 2160), mov("b", "B", 2, 720), mov("c", "C", 3, 2160), mov("d", "D", 4, 2160), ep("e2", 2, 2160)]})
better = lambda: {i["title"] for i in bobw.get("/api/catalog").get_json()["items"] if i["better"]}
ok(better() == {"A"}, "mieux ailleurs : A seulement (B moins bien, C pas chez moi, D inconnu, autre épisode)", better())
rel = bobw.get("/api/title?kind=movie&tmdb_id=1").get_json()["releases"]; ok({r["resolution"]: r["better"] for r in rel} == {2160: True, 1080: False}, "fiche : la bonne release est marquée")
web.post("/api/agent/catalog", headers=carl, json={"items": [ep("e1", 1, 2160)]}); ok(better() == {"Serie"}, "même épisode en 4K chez un pote : la série apparaît")
ok(web.get("/api/catalog").get_json()["items"] and not [i for i in web.get("/api/catalog").get_json()["items"] if i["better"]], "rien chez moi : rien de « mieux »")

beat = lambda h, **k: web.post("/api/agent/heartbeat", headers=h, json={"services": {"qbittorrent": True}, "bad_folders": 0, "port": 6881, **k}).get_json()
ok(beat(bob)["port"]["state"] == "unknown" and "qbit" not in str(bobw.get("/api/account").get_json()["agent"]["port"]), "l'agent reçoit l'état de son port")
r = web.post("/api/agent/heartbeat", headers=bob, json={"services": {}}); ok(r.status_code == 200, "agent plus ancien : toujours accepté")
ok(bobw.post("/api/agent/probe/xx", headers=bob, json={"ok": "oui"}).status_code == 200 and web.post("/api/agent/probe/xx", json={}).status_code == 401, "compte rendu de test : jeton d'agent exigé")

# ---------------------------------------------------------------- notifications
save = lambda c, **k: c.post("/api/account/notify", json={"events": ["offline", "folder", "port", "done"], **k})
ok(save(bobw, url=HOOK).status_code == 400 and not got, "membre : adresse locale refusée, rien n'est envoyé", got)
ok("réseau local" in save(bobw, url=HOOK.replace("127.0.0.1", "localhost")).get_json()["error"], "même par un nom qui mène au réseau local")
for u in ("ftp://x/y", "http://", "http://a b", "http://u:p@h/", "javascript:1"): assert save(web, url=u).status_code == 400, u
ok(not got, "adresses douteuses refusées")
code[0] = 500; ok("HTTP 500" in save(web, url=HOOK).get_json()["error"] and not web.get("/api/account").get_json()["notify"]["on"], "essai raté : rien n'est enregistré")
code[0] = 302; got.clear(); save(web, url=HOOK); ok(len(got) == 1, "redirection non suivie"); code[0] = 204
r = save(web, url=HOOK); ok(r.get_json()["tested"] and json.loads(got[-1][1])["event"] == "test", "administrateur : adresse locale acceptée, essai envoyé")
v = web.get("/api/account"); ok(v.get_json()["notify"]["host"] == "127.0.0.1" and "/hook" not in v.get_data(as_text=True) and "/hook" not in str(sql("SELECT notify_url FROM users")), "adresse chiffrée, jamais réaffichée en entier")
got.clear(); ok(save(web, events=["offline"]).get_json()["tested"] is False and not got, "changer les cases seules : pas d'essai")
sent = []; notify.send = lambda *a: sent.append(a)
notify.send("discord", "u", "e", "T", "m", "w", "s", True); sent.clear()
N = notify.Notifier(app, background=False); app.notifier = N
sql("UPDATE users SET notify_url=(SELECT notify_url FROM users WHERE is_admin=1), notify_kind='json', notify_events='[\"offline\",\"folder\",\"port\",\"done\"]' WHERE username='bob'")
sql("UPDATE users SET notify_url=NULL WHERE is_admin=1")
from app import db
def tick(now=None):
    c = db.connect(); N.tick(c, now); c.close(); out = []
    while not N.jobs.empty(): out.append(N.jobs.get()["title"])
    return out
bid = sql("SELECT id FROM users WHERE username='bob'")[0][0]
beat(bob); ok(tick() == [], "tout va bien : silence")
beat(bob, bad_folders=1); ok(tick() == ["Dossier invisible"] and tick() == [], "dossier disparu : un seul message")
web.post("/api/agent/heartbeat", headers=bob, json={"services": {"qbittorrent": True}}); ok(tick() == [], "état inconnu : rien")
beat(bob); ok(tick() == ["Dossiers de retour"], "dossier revenu")
beat(bob); app.ports.info[bid] = {"state": "closed", "reason": "", "port": 6881, "at": time.time(), "fails": 2}; ok(tick() == ["Port de qBittorrent fermé"], "port fermé")
app.ports.info[bid].update(state="unknown"); ok(tick() == [], "test en cours : rien"); app.ports.info[bid].update(state="open"); ok(tick() == ["Port de qBittorrent ouvert"], "port rouvert")
T = time.time(); ok(tick(T + 1800) == [], "30 minutes de silence : rien")
ok(tick(T + 4000) == ["Agent potarr hors ligne"] and tick(T + 9000) == [], "plus d'une heure : prévenu une fois")
sql("UPDATE users SET lang='en' WHERE username='bob'"); beat(bob); ok(tick() == ["potarr agent back online"], "de retour, dans la langue du membre")
sql("UPDATE users SET agent_seen_at=1 WHERE username='bob'"); ok(tick() == [], "serveur tout juste redémarré : pas de fausse alerte")
import base64, hashlib
from app import bencode
info = bencode.encode({"length": 2080, "name": "A.mkv", "piece length": 16384, "pieces": hashlib.sha1(b"x").digest(), "private": 1, "source": "potarr"}); ih = hashlib.sha1(info).hexdigest()
sql("INSERT INTO torrents(info_hash, info_raw, name, size, files, group_key, created_at) VALUES(?,?,?,?,1,'g',1)", ih, info, "A.mkv", 2080)
pk = sql("SELECT passkey FROM users WHERE username='bob'")[0][0]
def ann(left, ev): return web.get(f"/announce?passkey={pk}&info_hash=" + "".join("%" + ih[i:i+2] for i in range(0, 40, 2)) + f"&peer_id={'M' * 20}&port=6000&left={left}&event={ev}")
ann(2080, "started"); ok(N.jobs.empty(), "téléchargement en cours : rien"); ann(0, "completed"); j = N.jobs.get_nowait()
ok(j["title"] == "Download finished" and j["message"] == "A.mkv", "téléchargement terminé, avec son nom"); ann(0, "completed"); ok(N.jobs.empty(), "annoncé une seule fois")
def boom(*a): raise notify.SendError("cette adresse ne répond pas")
notify.send = boom; N.deliver(j, (0, 0)); ok(bobw.get("/api/account").get_json()["notify"]["error"] == "cette adresse ne répond pas", "échec d'envoi visible dans Mon compte")
ok(bobw.post("/api/account/notify", json={"off": True}).get_json()["ok"] and not bobw.get("/api/account").get_json()["notify"]["on"], "désactivation")
ok([bobw.post("/api/account/notify", json={"url": "https://a.test/x"}).status_code for _ in range(12)][-1] == 429, "essais limités")
ok(notify.guess("https://discord.com/api/webhooks/1/x") == "discord" and notify.guess("https://ntfy.sh/t") == "ntfy", "service reconnu")
from app import tracker
S = tracker.Swarms()
for t in "abc":
    for u in (1, 2): S.update(t, f"{t}{u}", "1.1.1.1", 1, 0, u, "started")
ok(S.stats() == {"swarms": 3, "users": 2, "downloads": 0}, "3 torrents chez les 2 mêmes membres : 2 membres, pas 6", S.stats())
S.update("a", "a1-relance", "1.1.1.1", 1, 0, 1, "started"); S.update("d", "d1", "1.1.1.1", 1, 5, 1, "started"); S.update("d", "d1bis", "1.1.1.1", 1, 5, 1, "started")
ok(S.stats() == {"swarms": 4, "users": 2, "downloads": 1}, "client relancé : compté une fois", S.stats())
for sw in S.swarms.values():
    for v in sw.values():
        if v["user_id"] == 1: v["seen"] -= tracker.PEER_TTL + 1
ok(S.stats() == {"swarms": 3, "users": 1, "downloads": 0} and "d" not in S.swarms, "parti sans prévenir : plus compté", S.stats())
ok(set(web.get("/api/admin/overview").get_json()["tracker"]) == {"swarms", "users", "downloads", "torrents"}, "envoyé à l'administration")
print(f"\n{n} vérifications passées")
