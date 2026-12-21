"""Faux Seerr : /status, /settings/main, /request (409 si déjà demandé)."""
import sys
from flask import Flask, jsonify, request
app = Flask(__name__); KEY = "seerr-key"; REQS = []
@app.before_request
def auth():
    if request.path not in ("/api/v1/status", "/_reqs") and request.headers.get("X-Api-Key") != KEY:
        return jsonify(message="Unauthorized"), 403
@app.get("/api/v1/status")
def status(): return jsonify(version="2.7.0-fake")
@app.get("/api/v1/settings/main")
def main(): return jsonify(applicationTitle="Seerr")
@app.get("/_reqs")
def reqs(): return jsonify(REQS)
@app.post("/api/v1/request")
def req():
    b = request.get_json()
    if any(r["mediaId"] == b["mediaId"] and r["mediaType"] == b["mediaType"] for r in REQS):
        return jsonify(message="Request for this media already exists"), 409
    REQS.append(b); return jsonify(id=len(REQS), status=1), 201
app.run(host="127.0.0.1", port=int(sys.argv[1]))
