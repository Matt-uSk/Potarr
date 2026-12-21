"""Remplit les affiches de 300 titres via un faux TMDB (150 ms de latence par requête)."""
import json, os, sys, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
os.environ["DATA_DIR"] = sys.argv[1]; os.environ["WAN_AUTODETECT"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        time.sleep(0.15)
        if self.path.startswith("/img/"):
            body, ct = b"\xff\xd8" + b"x" * 30000, "image/jpeg"
        else:
            i = self.path.split("?")[0].rsplit("/", 1)[1]
            body, ct = json.dumps({"title": f"Titre {i}", "release_date": "2001-01-01", "poster_path": f"/{i}.jpg"}).encode(), "application/json"
        self.send_response(200); self.send_header("Content-Type", ct); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
srv = ThreadingHTTPServer(("127.0.0.1", 7999), H); threading.Thread(target=srv.serve_forever, daemon=True).start()

from app import tmdb, db, security, create_app
tmdb.API = "http://127.0.0.1:7999/3"; tmdb.IMG = "http://127.0.0.1:7999/img"
app = create_app()
conn = db.connect()
with app.app_context():
    db.set_setting(conn, "tmdb_key", security.encrypt("cle-de-test-v3"))
conn.execute("DELETE FROM meta")
for f in os.listdir(tmdb.POSTER_DIR): os.remove(os.path.join(tmdb.POSTER_DIR, f))
t0 = time.time(); n = app.enricher.queue_missing(conn)
while app.enricher.pending_count: time.sleep(0.2)
dt = time.time() - t0
got = conn.execute("SELECT COUNT(*) FROM meta WHERE poster IS NOT NULL").fetchone()[0]
print(f"{n} titres, {got} affiches en {dt:.1f} s ({tmdb.WORKERS} fils)")
