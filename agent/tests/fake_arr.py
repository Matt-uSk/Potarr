"""Fake Radarr or Sonarr with history, renamed library files and root folders.

usage: fake_arr.py radarr|sonarr PORT FIXTURE.json
"""
import json
import sys
import time

from flask import Flask, jsonify, request

kind, port, fixture = sys.argv[1], int(sys.argv[2]), sys.argv[3]
app = Flask(__name__)


def data():
    with open(fixture) as fh:
        return json.load(fh)


@app.before_request
def auth():
    if request.headers.get("X-Api-Key") != data()["api_key"]:
        return jsonify(error="Unauthorized"), 401


@app.get("/api/v3/system/status")
def status():
    return jsonify(appName=kind.title(), version="5.9.0-fake")


@app.get("/api/v3/rootfolder")
def roots():
    return jsonify([{"id": i, "path": p, "freeSpace": 10**12} for i, p in enumerate(data()["roots"])])


@app.get("/api/v3/history")
def history():
    recs = data()["history"]
    page, size = int(request.args.get("page", 1)), int(request.args.get("pageSize", 10))
    return jsonify(page=page, pageSize=size, totalRecords=len(recs), records=recs[(page - 1) * size: page * size])


@app.get("/api/v3/movie")
def movies():
    return jsonify(data()["movies"])


@app.get("/api/v3/series")
def series():
    return jsonify(data()["series"])


@app.get("/api/v3/episode")
def episodes():
    sid = int(request.args["seriesId"])
    if sid >= 200:  # série ajoutée pendant le test : 2 épisodes par saison, chargés après 3 s comme le vrai Sonarr
        if not settled(sid):
            return jsonify([])
        return jsonify([{"id": sid * 100 + n * 10 + e, "seriesId": sid, "seasonNumber": n, "episodeNumber": e}
                        for n in range(0, 6) for e in (1, 2)])
    return jsonify([e for e in data()["episodes"] if e["seriesId"] == sid])


@app.get("/api/v3/episodefile")
def episodefiles():
    sid = int(request.args["seriesId"])
    return jsonify([f for f in data()["episodefiles"] if f["seriesId"] == sid])


# ---- ajouts (Radarr / Sonarr) : on garde la trace des appels pour les tests
CALLS = []
ADDED = {}
BORN = {}
RELEASES = []


def settled(sid):
    return time.time() - BORN.get(sid, 0) > 3


@app.route("/api/v3/_releases", methods=["POST"])
def set_releases():
    RELEASES[:] = request.get_json()
    return jsonify(ok=True)


@app.get("/api/v3/release")
def releases():
    CALLS.append({"GET /release": request.args.to_dict()})
    return jsonify([r for r in RELEASES if all(str(r.get("_only", {}).get(k, v)) == v for k, v in request.args.items())])


@app.post("/api/v3/release")
def grab():
    CALLS.append({"POST /release": request.get_json()})
    return jsonify(request.get_json())


@app.get("/api/v3/downloadclient")
def downloadclient():
    field = "movieCategory" if kind == "radarr" else "tvCategory"
    return jsonify([
        {"implementation": "Deluge", "enable": True, "priority": 1, "fields": [{"name": field, "value": "deluge-cat"}]},
        {"implementation": "QBittorrent", "enable": True, "priority": 1, "fields": [{"name": "port", "value": 9999}, {"name": field, "value": "autre"}]},
        {"implementation": "QBittorrent", "enable": True, "priority": 2, "fields": [{"name": "port", "value": 8181}, {"name": field, "value": "radarr" if kind == "radarr" else "tv-sonarr"}]}])


@app.get("/_calls")
def calls():
    return jsonify(CALLS)


@app.get("/api/v3/qualityprofile")
def profiles():
    return jsonify(data()["profiles"])


@app.get("/api/v3/languageprofile")
def languageprofile():
    return jsonify(message="NotFound"), 404  # Sonarr v4 : plus de profil de langue


@app.get("/api/v3/movie/lookup/tmdb")
def movie_lookup():
    m = data()["lookup"]["movies"].get(request.args["tmdbId"])
    if not m:
        return jsonify(message="NotFound"), 404
    return jsonify(ADDED.get(("movie", m["tmdbId"]), m))


@app.post("/api/v3/movie")
def movie_add():
    body = request.get_json()
    CALLS.append({"POST /movie": body})
    if ("movie", body["tmdbId"]) in ADDED:
        return jsonify([{"errorMessage": "This movie has already been added"}]), 400
    body["id"] = 100 + len(ADDED)
    ADDED[("movie", body["tmdbId"])] = body
    return jsonify(body), 201


@app.get("/api/v3/series/lookup")
def series_lookup():
    tvdb = int(request.args["term"].split(":")[1])
    for s_ in data()["lookup"]["series"].values():
        if s_["tvdbId"] == tvdb:
            return jsonify([ADDED.get(("series", tvdb), s_)])
    return jsonify([])


@app.post("/api/v3/series")
def series_add():
    body = request.get_json()
    CALLS.append({"POST /series": json.loads(json.dumps(body))})
    body["id"] = 200 + len(ADDED)
    ADDED[("series", body["tvdbId"])] = body
    BORN[body["id"]] = time.time()
    return jsonify(body), 201


@app.get("/api/v3/series/<int:sid>")
def series_get(sid):
    for (k, _), v in ADDED.items():
        if k == "series" and v["id"] == sid:
            if settled(sid):
                v.pop("addOptions", None)
            return jsonify(v)
    return jsonify(message="NotFound"), 404


@app.put("/api/v3/series/<int:sid>")
def series_put(sid):
    body = request.get_json()
    CALLS.append({f"PUT /series/{sid}": body})
    return jsonify(body), 202


@app.put("/api/v3/episode/monitor")
def ep_monitor():
    ids = request.get_json()["episodeIds"]
    if any(i >= 20000 and not settled(i // 100) for i in ids):
        return jsonify(message="épisodes pas encore chargés"), 404
    CALLS.append({"PUT /episode/monitor": request.get_json()})
    return jsonify([]), 202


@app.post("/api/v3/command")
def command():
    CALLS.append({"POST /command": request.get_json()})
    return jsonify(id=1, status="queued"), 201


app.run(host="127.0.0.1", port=port)
