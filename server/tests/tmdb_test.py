import os, sys, time, types
os.environ["DATA_DIR"] = "/tmp/pcfg-tmdb"
os.environ["SECRET_KEY"] = "test-secret-key-1234567890"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app, db, security, tmdb

calls = []
def fake_get(key, path, **params):
    calls.append(path)
    assert key == "cle-v3-de-test"
    if path.startswith("/find/"):
        return {"tv_results": [{"id": 95396}]}
    if path == "/movie/329865":
        assert params["language"] == "fr-FR"
        return {"title": "Premier Contact", "overview": "Des vaisseaux…", "release_date": "2016-11-10", "poster_path": "/x.jpg"}
    if path == "/tv/95396":
        return {"name": "Severance", "overview": "Une entreprise…", "first_air_date": "2022-02-18", "poster_path": "/y.jpg"}
    return None
tmdb._get = fake_get
tmdb._http = lambda: types.SimpleNamespace(get=lambda url, timeout=0, **kw: types.SimpleNamespace(ok=True, content=b"\xff\xd8 fake jpeg"))

app = create_app()
with app.app_context():
    conn = db.connect()
    db.set_setting(conn, "tmdb_key", security.encrypt("cle-v3-de-test"))
    conn.execute("DELETE FROM meta")
    n = app.enricher.queue_missing(conn)
    print("titres mis en file :", n)
deadline = time.time() + 10
while time.time() < deadline and (app.enricher.pending or not app.enricher.q.empty()):
    time.sleep(0.2)
time.sleep(0.5)
conn = db.connect()
for r in conn.execute("SELECT kind, ext_id, tmdb_id, title, year, poster FROM meta ORDER BY kind"):
    print(" ", dict(r))
print("appels TMDB :", sorted(set(calls)))
print("affiches sur disque :", sorted(os.listdir(tmdb.POSTER_DIR)))

app.enricher._fetch(("tv", "tvdb:371980"))
r = db.connect().execute("SELECT * FROM meta WHERE ext_id='tvdb:371980'").fetchone()
print("série par tvdb :", dict(r) if r else None)
