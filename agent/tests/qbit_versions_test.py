"""Connexion et seed selon la version de qBittorrent. Le faux serveur suit WebAPI_Changelog.md :
connexion réussie = 200 « Ok. » avant la 5.2, 204 sans contenu ensuite ; mauvais mot de passe = « Fails. » puis 401 ;
setShareLimits exige shareLimitAction (API 2.12) et shareLimitsMode (API 2.15.3)."""
import http.server, os, sys, threading, urllib.parse
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app.qbit import Qbit, QbitError

n, seen = 0, {}
def ok(c, label):
    global n
    assert c, label
    n += 1; print("  ✓", label)

PASSWORD = "Motdepasse123"
class Fake(http.server.BaseHTTPRequestHandler):
    mode = "old"
    def log_message(self, *a): pass
    def reply(self, code, body="", cookie=None):
        self.send_response(code)
        if cookie: self.send_header("Set-Cookie", cookie)
        if code != 204: self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body.encode())
    def handle_all(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)); path = self.path.split("?")[0]
        if self.mode == "other": return self.reply(200, "<html>Radarr</html>")
        new = self.mode == "new"; name = "QBT_SID_8080" if new else "SID"
        form = {} if b"multipart" in self.headers.get("Content-Type", "").encode() else dict(urllib.parse.parse_qsl(raw.decode()))
        if path.endswith("/auth/login"):
            if self.mode == "banned": return self.reply(403, "banned")
            if form.get("password") != PASSWORD: return self.reply(401) if new else self.reply(200, "Fails.")
            return self.reply(204, cookie=f"{name}=abc; path=/") if new else self.reply(200, "Ok.", f"{name}=abc; path=/")
        if f"{name}=abc" not in self.headers.get("Cookie", ""): return self.reply(403, "Forbidden")
        if path.endswith("/app/version"): return self.reply(200, "v5.3.1" if new else "v4.6.3")
        if path.endswith("/app/webapiVersion"): return self.reply(200, "2.16.2" if new else "2.9.3")
        if path.endswith("/torrents/add"):
            seen["add"] = raw.decode("latin-1")
            return self.reply(200, '{"success_count":1,"failure_count":0}' if new else "Ok.")
        if path.endswith("/setShareLimits"):
            need = ["hashes", "ratioLimit", "seedingTimeLimit", "inactiveSeedingTimeLimit"] + (["shareLimitAction", "shareLimitsMode"] if new else [])
            miss = [k for k in need if k not in form]
            seen["limits"] = form
            return self.reply(400, "Missing required parameters: " + ",".join(miss)) if miss else self.reply(204 if new else 200)
        self.reply(404, "Endpoint does not exist")
    do_GET = do_POST = handle_all

srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_port}"
def error(pwd=PASSWORD):
    try: Qbit(URL, "admin", pwd).version()
    except QbitError as exc: return str(exc)

for mode, label in (("old", "avant 5.2"), ("new", "5.2 et plus")):
    Fake.mode = mode; q = Qbit(URL, "admin", PASSWORD)
    ok(q.version()[0].startswith("v"), f"{label} : connexion par mot de passe")
    ok(error("faux") == "identifiants qBittorrent refusés", f"{label} : mauvais mot de passe signalé")
    q.add(b"x", "/films", "potarr", "potarr", True, False); q.unlimited_sharing("a" * 40)
    ok('name="seedMode"\r\n\r\ntrue' in seen["add"] and 'name="skip_checking"\r\n\r\ntrue' in seen["add"], f"{label} : ajout sans revérification")
    ok(seen["limits"]["ratioLimit"] == "-1" and seen["limits"]["shareLimitAction"] == "Stop", f"{label} : partage illimité accepté, jamais de suppression")
Fake.mode = "banned"; ok("bloqué" in error(), "IP bloquée après trop d'essais : dit clairement")
Fake.mode = "other"; ok("réponse inattendue" in error(), "adresse d'une autre application : dit clairement")
print(f"\n{n} vérifications passées")
