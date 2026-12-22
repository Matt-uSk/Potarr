"""API spoken by the agents. Agents only ever call the server: the server
never opens a connection to a member's machine."""
import base64
import json
import re
import time

from flask import Blueprint, current_app, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from . import core, db, history, ratelimit, security, torrentmeta

PRIORITY_TTL = 7 * 86400
bp = Blueprint("agent", __name__, url_prefix="/api/agent")

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{2,32}$")


def _invite_ok(conn, code):
    row = conn.execute("SELECT * FROM invites WHERE code=?", ((code or "").strip().upper(),)).fetchone()
    if not row:
        return None, "Code d'invitation inconnu"
    if row["used_by"]:
        return None, "Code d'invitation déjà utilisé"
    if row["expires_at"] and row["expires_at"] < time.time():
        return None, "Code d'invitation expiré"
    return row, None


@bp.get("/hello")
def hello():
    """Lets the onboarding check it is talking to a potarr server."""
    conn = db.get()
    return jsonify(app="potarr", version=current_app.version,
                   name=db.setting(conn, "server_name", "potarr"),
                   configured=security.configured())


@bp.post("/invite/check")
def invite_check():
    wait = current_app.guesses.take(request.remote_addr)
    if wait:
        return jsonify(ok=False, error=ratelimit.message(wait)), 429
    _, why = _invite_ok(db.get(), (request.get_json(silent=True) or {}).get("code"))
    if why is None:
        current_app.guesses.give_back(request.remote_addr)
    return jsonify(ok=why is None, error=why)


@bp.post("/register")
def register():
    if not security.configured():
        return jsonify(error="Serveur pas encore configuré"), 503
    data = request.get_json(silent=True) or {}
    conn = db.get()
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    services = data.get("services") or {}
    if not services.get("qbittorrent") or not (services.get("radarr") or services.get("sonarr")):
        return jsonify(error="qBittorrent et au moins Radarr ou Sonarr doivent être validés"), 400
    wait = current_app.guesses.take(request.remote_addr)
    if wait:
        return jsonify(error=ratelimit.message(wait)), 429
    existing = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if existing:
        return _attach_agent(conn, existing, password, data, services)
    invite, why = _invite_ok(conn, data.get("invite"))
    if why:
        if not (data.get("invite") or "").strip():
            why = "Code d'invitation requis pour créer un compte (ou identifiant existant mal saisi)"
        return jsonify(error=why), 403
    current_app.guesses.give_back(request.remote_addr)
    if not USERNAME_RE.match(username):
        return jsonify(error="Identifiant : 2 à 32 caractères, lettres, chiffres, . _ -"), 400
    if len(password) < 10:
        return jsonify(error="Mot de passe : 10 caractères minimum"), 400

    token = security.new_token(32)
    passkey = security.new_hexkey(16)
    tz_key = security.new_hexkey(16)
    now = int(time.time())
    conn.execute("BEGIN")
    try:
        cur = conn.execute(
            """INSERT INTO users(username, password_hash, passkey, torznab_key, agent_token_hash,
                                 agent_name, agent_version, agent_status, agent_seen_at, created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (username, generate_password_hash(password), passkey, tz_key, security.hash_token(token),
             (data.get("agent_name") or username)[:60], (data.get("agent_version") or "")[:20],
             json.dumps({"services": services}), now, now),
        )
        # usage unique, verrouillé même en cas de requêtes concurrentes
        used = conn.execute(
            "UPDATE invites SET used_by=?, used_at=? WHERE code=? AND used_by IS NULL",
            (cur.lastrowid, now, invite["code"]),
        )
        if used.rowcount != 1:
            raise RuntimeError("invitation consommée entre-temps")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        return jsonify(error="Le code d'invitation vient d'être utilisé"), 409

    return _registration_reply(conn, username, token, passkey, tz_key)


def _registration_reply(conn, username, token, passkey, tz_key):
    public = (db.setting(conn, "public_url") or request.host_url).rstrip("/")
    return jsonify(
        ok=True, username=username, agent_token=token, passkey=passkey,
        torznab={"url": f"{public}/torznab", "api_key": tz_key},
        announce=f"{public}/announce?passkey={passkey}",
    )


def _attach_agent(conn, user, password, data, services):
    """Existing account (admin, reinstall, new machine): no invite needed, the
    password proves ownership. The previous agent of this account stops working."""
    if not check_password_hash(user["password_hash"], password):
        return jsonify(error="Cet identifiant existe déjà et le mot de passe ne correspond pas"), 409
    current_app.guesses.give_back(request.remote_addr)
    if user["banned"]:
        return jsonify(error="Compte suspendu"), 403
    refused = security.second_factor(user, data.get("code"))
    if refused:
        return jsonify(error=refused[0], totp=True), refused[1]
    token = security.new_token(32)
    conn.execute(
        """UPDATE users SET agent_token_hash=?, agent_name=?, agent_version=?, agent_status=?, agent_seen_at=?
           WHERE id=?""",
        (security.hash_token(token), (data.get("agent_name") or user["username"])[:60],
         (data.get("agent_version") or "")[:20], json.dumps({"services": services}), int(time.time()), user["id"]),
    )
    conn.execute("UPDATE jobs SET state='failed', detail='agent remplacé' WHERE user_id=? AND state IN ('queued','taken')",
                 (user["id"],))
    return _registration_reply(conn, user["username"], token, user["passkey"], user["torznab_key"])


@bp.post("/heartbeat")
@security.agent_required
def heartbeat():
    data = request.get_json(silent=True) or {}
    # Affiché chez l'admin : on ne garde que ce qui est attendu, dans le bon type.
    services = data.get("services") if isinstance(data.get("services"), dict) else {}
    hashing = data.get("hashing") if isinstance(data.get("hashing"), dict) else {}
    errors = data.get("errors") if isinstance(data.get("errors"), list) else []
    status = {
        "services": {k: bool(services[k]) for k in ("radarr", "sonarr", "qbittorrent") if k in services},
        "hashing": {"pending": core.as_int(hashing.get("pending")) or 0},
        "seeding": core.as_int(data.get("seeding")) or 0,
        "errors": [str(e)[:200] for e in errors[:10]],
    }
    if core.as_int(data.get("bad_folders")) is not None:
        status["bad_folders"] = max(0, core.as_int(data["bad_folders"]))
    port = core.as_int(data.get("port"))
    if "port" in data:  # absent : agent plus ancien
        current_app.ports.heartbeat(
            request.user["id"], request.remote_addr, port if port and 0 < port < 65536 else None,
            status["services"].get("qbittorrent") is True, can_probe=True,
            proxied=bool(request.headers.get("X-Forwarded-For")) and not current_app.trusted_hops)
    url = str(data.get("agent_url") or "").strip().rstrip("/")[:200]
    if not re.match(r"^https?://[^\s/]+(/[^\s]*)?$", url):
        url = None
    for col in ("seerr_url", "radarr_url", "sonarr_url"):
        if col in data:  # vide = retiré des réglages de l'agent ; absent = agent plus ancien
            link = str(data.get(col) or "").strip().rstrip("/")[:200]
            if not re.match(r"^https?://[^\s/]+(/[^\s]*)?$", link):
                link = None
            db.get().execute(f"UPDATE users SET {col}=? WHERE id=?", (link, request.user["id"]))
    db.get().execute(
        "UPDATE users SET agent_seen_at=?, agent_status=?, agent_version=?, agent_url=COALESCE(?, agent_url) WHERE id=?",
        (int(time.time()), json.dumps(status), (data.get("version") or "")[:20], url, request.user["id"]),
    )
    history.purge(db.get())
    # L'agent n'a que cette occasion d'apprendre que la clé a été régénérée sur le site.
    public = (db.setting(db.get(), "public_url") or request.host_url).rstrip("/")
    return jsonify(ok=True, torznab={"url": f"{public}/torznab", "api_key": request.user["torznab_key"]},
                   totp=bool(request.user["totp_secret"]), port=current_app.ports.view(request.user["id"]))


@bp.post("/probe/<pid>")
@security.agent_required
def probe(pid):
    """Un agent rend compte du test de port demandé pour un autre membre."""
    ok = (request.get_json(silent=True) or {}).get("ok")
    current_app.ports.probe_result(request.user["id"], pid, ok if isinstance(ok, bool) else None)
    return jsonify(ok=True)


@bp.post("/catalog")
@security.agent_required
def catalog():
    data = request.get_json(silent=True) or {}
    items = data.get("items")
    if not isinstance(items, list):
        return jsonify(error="items doit être une liste"), 400
    conn = db.get()
    try:
        result = core.ingest_catalog(conn, request.user["id"], items, full=data.get("full", True))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    conn.execute("UPDATE users SET agent_seen_at=? WHERE id=?", (int(time.time()), request.user["id"]))
    current_app.enricher.queue_missing(conn)
    return jsonify(ok=True, **result)


@bp.get("/torrents/<path:local_id>")
@security.agent_required
def get_torrent(local_id):
    """The canonical info dict for an item, so the agent can seed it."""
    row = db.get().execute(
        """SELECT t.info_hash, t.info_raw, t.source_hash FROM items i JOIN torrents t ON t.id=i.torrent_id
           WHERE i.user_id=? AND i.local_id=?""", (request.user["id"], local_id),
    ).fetchone()
    if not row:
        return jsonify(error="Aucun torrent pour cet élément"), 404
    return jsonify(info_hash=row["info_hash"], source_hash=row["source_hash"],
                   info=base64.b64encode(row["info_raw"]).decode())


@bp.put("/torrents/<path:local_id>")
@security.agent_required
def put_torrent(local_id):
    data = request.get_json(silent=True) or {}
    try:
        info_raw = base64.b64decode(data.get("info") or "", validate=True)
    except (ValueError, TypeError):
        return jsonify(error="info doit être du base64"), 400
    if not info_raw or len(info_raw) > 8 * 1024 * 1024:
        return jsonify(error="info vide ou trop gros"), 400
    conn = db.get()
    try:
        result = core.attach_torrent(conn, request.user["id"], local_id, info_raw, data.get("source_hash"))
    except LookupError as exc:
        return jsonify(error=str(exc)), 404
    except torrentmeta.TorrentError as exc:
        return jsonify(error=str(exc)), 422
    if result["status"] == "adopt":
        return jsonify(ok=False, **result), 409
    return jsonify(ok=True, **result)


@bp.get("/jobs")
@security.agent_required
def jobs():
    conn = db.get()
    now = int(time.time())
    conn.execute("UPDATE users SET agent_seen_at=? WHERE id=?", (now, request.user["id"]))
    rows = conn.execute(
        """SELECT j.id, t.info_hash, t.source_hash, t.name, t.info_raw,
                  (SELECT local_id FROM items i WHERE i.torrent_id=t.id AND i.user_id=j.user_id LIMIT 1) AS local_id
           FROM jobs j JOIN torrents t ON t.id=j.torrent_id
           WHERE j.user_id=? AND j.state='queued' ORDER BY j.id LIMIT 20""",
        (request.user["id"],),
    ).fetchall()
    if rows:
        ids = [r["id"] for r in rows]
        conn.execute(
            f"UPDATE jobs SET state='taken', updated_at=? WHERE id IN ({','.join('?' * len(ids))})",
            (now, *ids),
        )
    public = (db.setting(conn, "public_url") or request.host_url).rstrip("/")
    announce = f"{public}/announce?passkey={request.user['passkey']}"

    # Demandes d'ajout à Radarr/Sonarr faites depuis le site par ce membre.
    reqs = conn.execute(
        "SELECT id, kind, tmdb_id, tvdb_id, seasons, title, year, info_hash FROM requests "
        "WHERE user_id=? AND state='queued' ORDER BY id LIMIT 20", (request.user["id"],)
    ).fetchall()
    if reqs:
        ids = [r["id"] for r in reqs]
        conn.execute(f"UPDATE requests SET state='taken', updated_at=? WHERE id IN ({','.join('?' * len(ids))})",
                     (now, *ids))
    def chosen(r):
        if not r["info_hash"]:
            return None
        # un pote peut n'avoir que l'un des deux identifiants
        rel = next((x for x in (core.release_of(conn, r["info_hash"], r["kind"], col, r[col])
                                for col in ("tmdb_id", "tvdb_id") if r[col]) if x), None)
        if not rel:
            return {"gone": True}
        # On réveille tout de suite un pote qui l'a : le seed sera prêt quand qBittorrent le demandera.
        core.request_seed(conn, current_app.swarms, rel["torrent_id"], r["info_hash"], request.user["id"])
        raw = conn.execute("SELECT info_raw FROM torrents WHERE id=?", (rel["torrent_id"],)).fetchone()[0]
        return {"info_hash": r["info_hash"], "name": rel["name"], "episodes": rel["episodes"],
                "torrent": base64.b64encode(torrentmeta.build_torrent(raw, announce)).decode()}

    # Fichiers qu'un pote attend : à préparer avant le reste.
    prio = [r["local_id"] for r in conn.execute(
        "SELECT local_id FROM items WHERE user_id=? AND torrent_id IS NULL AND priority_at > ? "
        "ORDER BY priority_at DESC LIMIT 500", (request.user["id"], now - PRIORITY_TTL))]
    return jsonify(jobs=[{
        "id": r["id"], "info_hash": r["info_hash"], "source_hash": r["source_hash"],
        "name": r["name"], "local_id": r["local_id"],
        "torrent": base64.b64encode(torrentmeta.build_torrent(r["info_raw"], announce)).decode(),
    } for r in rows], requests=[{
        "id": r["id"], "kind": r["kind"], "tmdb_id": r["tmdb_id"], "tvdb_id": r["tvdb_id"],
        "seasons": json.loads(r["seasons"]) if r["seasons"] else None, "title": r["title"], "year": r["year"],
        "release": chosen(r),
    } for r in reqs], priority=prio, probes=current_app.ports.for_tester(request.user["id"]))


@bp.post("/requests/<int:req_id>")
@security.agent_required
def request_result(req_id):
    data = request.get_json(silent=True) or {}
    state = data.get("state")
    if state not in ("done", "failed"):
        return jsonify(error="state doit valoir done ou failed"), 400
    cur = db.get().execute(
        "UPDATE requests SET state=?, detail=?, updated_at=? WHERE id=? AND user_id=?",
        (state, str(data.get("detail") or "")[:300], int(time.time()), req_id, request.user["id"]),
    )
    return jsonify(ok=bool(cur.rowcount))


@bp.post("/jobs/<int:job_id>")
@security.agent_required
def job_result(job_id):
    data = request.get_json(silent=True) or {}
    state = data.get("state")
    if state not in ("done", "failed"):
        return jsonify(error="state doit valoir done ou failed"), 400
    conn = db.get()
    job = conn.execute("SELECT * FROM jobs WHERE id=? AND user_id=?", (job_id, request.user["id"])).fetchone()
    if not job:
        return jsonify(error="Tâche inconnue"), 404
    conn.execute("UPDATE jobs SET state=?, detail=?, updated_at=? WHERE id=?",
                 (state, (data.get("detail") or "")[:300], int(time.time()), job_id))
    # Les données locales ne correspondent pas au torrent de référence :
    # l'élément n'est plus considéré comme détenteur, l'agent fera le sien.
    if state == "failed" and data.get("reason") == "mismatch":
        conn.execute("UPDATE items SET torrent_id=NULL, adopt_blocked=1 WHERE user_id=? AND torrent_id=?",
                     (request.user["id"], job["torrent_id"]))
    return jsonify(ok=True)
