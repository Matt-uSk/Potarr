"""API behind the web interface: first-run setup, login, catalogue, account, admin."""
import ipaddress
import json
import os
import re
import time
from urllib.parse import quote

from flask import Blueprint, current_app, jsonify, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

from . import core, db, notify, passkeys, ratelimit, security, tmdb, totp, updates

bp = Blueprint("web", __name__)

URL_RE = re.compile(r"^https?://[^\s/]+(:\d+)?(/[^\s]*)?$")


# ---------------------------------------------------------------- pages
@bp.get("/")
def index():
    # ?v= : après une mise à jour, ni le navigateur ni le cache du proxy ne servent l'ancienne interface
    with open(os.path.join(current_app.static_folder, "index.html"), encoding="utf-8") as fh:
        page = re.sub(r'(/static/[\w.-]+\.(?:js|css))"', rf'\1?v={current_app.version}"', fh.read())
    return page, 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache"}


@bp.get("/posters/<path:name>")
def poster(name):
    if not re.fullmatch(r"(movie|tv)-\d+\.jpg", name):
        return "", 404
    # nom stable par titre : le navigateur peut le garder longtemps
    return send_from_directory(tmdb.POSTER_DIR, name, max_age=30 * 86400)


@bp.get("/people/<int:pid>.jpg")
@security.login_required
def portrait(pid):
    row = db.get().execute("SELECT photo FROM people WHERE id=?", (pid,)).fetchone()
    path = tmdb.photo_file(pid, row["photo"]) if row and row["photo"] else None
    if not path:
        return "", 404
    return send_from_directory(tmdb.PEOPLE_DIR, f"{pid}.jpg", max_age=30 * 86400)


@bp.get("/api/update")
@security.login_required
def update():
    """The server's own state is for the admin; everyone gets their agent's."""
    server, agent = updates.check(current_app.version, request.user["agent_version"])
    return jsonify(server=server if request.user["is_admin"] else None, agent=agent)


# ---------------------------------------------------------------- setup
@bp.get("/api/me")
def me():
    user = security.current_user() if security.configured() else None
    return jsonify(
        configured=security.configured(), version=current_app.version,
        user=None if not user else {
            "username": user["username"], "is_admin": bool(user["is_admin"]),
            "agent_url": user["agent_url"], "has_agent": bool(user["agent_token_hash"]), "lang": user["lang"],
            "show_recent": user["show_recent"] != 0,
        },
        server_name=db.setting(db.get(), "server_name", "potarr"),
        # adresse où les passkeys marchent (la page masque le bouton ailleurs)
        passkey_origin=(passkeys.site() or (None, None))[1],
    )


@bp.post("/api/setup/tmdb-test")
def setup_tmdb_test():
    # utilisable pendant l'assistant, puis par l'admin seulement
    if security.configured():
        user = security.current_user()
        if not user or not user["is_admin"]:
            return jsonify(ok=False, error="Réservé à l'administrateur"), 403
    key = (request.get_json(silent=True) or {}).get("key") or ""
    if security.configured() and not key:
        key = security.decrypt(db.setting(db.get(), "tmdb_key", ""))
    try:
        tmdb.test_key(key)
    except tmdb.TmdbError as exc:
        return jsonify(ok=False, error=str(exc))
    return jsonify(ok=True)


@bp.post("/api/setup")
def setup():
    conn = db.get()
    if security.configured():
        return jsonify(error="Le serveur est déjà configuré"), 403
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    public_url = (data.get("public_url") or "").strip().rstrip("/")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{2,32}", username):
        return jsonify(error="Identifiant : 2 à 32 caractères, lettres, chiffres, . _ -"), 400
    if len(password) < 10:
        return jsonify(error="Mot de passe : 10 caractères minimum"), 400
    if not URL_RE.match(public_url):
        return jsonify(error="Adresse publique invalide (http:// ou https://)"), 400
    now = int(time.time())
    conn.execute("BEGIN")
    try:
        if security.configured():
            raise RuntimeError("déjà configuré")
        conn.execute(
            "INSERT INTO users(username, password_hash, is_admin, passkey, torznab_key, created_at) "
            "VALUES(?,?,1,?,?,?)",
            (username, generate_password_hash(password), security.new_hexkey(), security.new_hexkey(), now),
        )
        db.set_setting(conn, "public_url", public_url)
        db.set_setting(conn, "server_name", (data.get("server_name") or "potarr").strip()[:60] or "potarr")
        db.set_setting(conn, "tmdb_key", security.encrypt((data.get("tmdb_key") or "").strip()))
        db.set_setting(conn, "tmdb_language", (data.get("tmdb_language") or "fr-FR").strip()[:10])
        db.set_setting(conn, "configured", "1")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        return jsonify(error="Le serveur est déjà configuré"), 403
    security.start_session(conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone())
    return jsonify(ok=True)


# ---------------------------------------------------------------- session
# Vérifié quand l'identifiant n'existe pas, pour que la réponse prenne le même temps.
_DUMMY_HASH = generate_password_hash("identifiant inconnu")


@bp.post("/api/login")
def login():
    if not security.configured():
        return jsonify(error="Configuration initiale requise", setup=True), 401
    data = request.get_json(silent=True) or {}
    ip = request.remote_addr
    wait = current_app.guesses.take(ip)
    if wait:
        return jsonify(error=ratelimit.message(wait)), 429
    row = db.get().execute("SELECT * FROM users WHERE username=?",
                           ((data.get("username") or "").strip(),)).fetchone()
    good = check_password_hash(row["password_hash"] if row else _DUMMY_HASH, str(data.get("password") or ""))
    if not row or not good:
        return jsonify(error="Identifiants incorrects"), 401
    current_app.guesses.give_back(ip)
    if row["banned"]:
        return jsonify(error="Compte suspendu"), 403
    if row["totp_secret"] and not str(data.get("code") or "").strip():
        return jsonify(ok=False, totp=True)  # mot de passe bon : la page demande le code
    refused = security.second_factor(row, data.get("code"))
    if refused:
        return jsonify(error=refused[0], totp=True), refused[1]
    security.start_session(row)
    return jsonify(ok=True)


@bp.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


# ---------------------------------------------------------------- catalogue
def _meta_lookup(conn):
    return {(r["kind"], r["ext_id"]): dict(r) for r in conn.execute("SELECT * FROM meta")}


@bp.get("/api/catalog")
@security.login_required
def catalog():
    """One card per title (film, or series), across all members. Sorting and
    filtering happen in the browser, so every field they need is sent."""
    conn = db.get()
    me = security.current_user()
    kind = request.args.get("kind")
    q = (request.args.get("q") or "").strip().lower()
    where = ["u.banned=0"]
    p = {"me": me["id"]}
    if kind in ("movie", "episode"):
        where.append("i.kind=:kind")
        p["kind"] = kind
    rows = conn.execute(
        f"""SELECT i.kind, i.tmdb_id, i.tvdb_id, MAX(i.title) AS title, MAX(i.year) AS year,
                   COUNT(*) AS files, COUNT(DISTINCT i.user_id) AS holders,
                   GROUP_CONCAT(DISTINCT u.username) AS members,
                   MAX(CASE WHEN i.user_id=:me THEN 1 ELSE 0 END) AS mine,
                   SUM(CASE WHEN i.torrent_id IS NOT NULL THEN 1 ELSE 0 END) AS ready,
                   MAX(i.resolution) AS best, MAX(i.added_at) AS added, MAX(i.rt) AS rt
            FROM items i JOIN users u ON u.id=i.user_id
            WHERE {' AND '.join(where)}
            GROUP BY i.kind, COALESCE(i.tmdb_id, -1), COALESCE(i.tvdb_id, -1),
                     CASE WHEN i.tmdb_id IS NULL AND i.tvdb_id IS NULL THEN i.title END
            ORDER BY added DESC""",
        p,
    ).fetchall()
    # Taille d'un titre = la plus grosse collection d'un seul membre, pas la somme des copies de tous.
    sizes = {}
    for s in conn.execute(
            """SELECT i.kind, i.tmdb_id, i.tvdb_id, SUM(i.size) AS size,
                      CASE WHEN i.tmdb_id IS NULL AND i.tvdb_id IS NULL THEN i.title END AS t
               FROM items i JOIN users u ON u.id=i.user_id WHERE u.banned=0
               GROUP BY i.kind, i.tmdb_id, i.tvdb_id, t, i.user_id"""):
        key = (s["kind"], s["tmdb_id"], s["tvdb_id"], s["t"])
        sizes[key] = max(sizes.get(key, 0), s["size"] or 0)
    meta, better = _meta_lookup(conn), _better(conn, me["id"])
    out = []
    for r in rows:
        k = tmdb.meta_key(r["kind"], r["tmdb_id"], r["tvdb_id"])
        m = meta.get(k) or {}
        title = m.get("title") or r["title"]
        if q and q not in (title or "").lower() and q not in (r["title"] or "").lower():
            continue
        out.append({
            "kind": r["kind"], "tmdb_id": r["tmdb_id"], "tvdb_id": r["tvdb_id"],
            "title": title, "alt": r["title"] if r["title"] != title else None,
            "year": m.get("year") or r["year"],
            "poster": f"/posters/{m['poster']}" if m.get("poster") else None,
            "files": r["files"], "holders": r["holders"], "ready": r["ready"], "best": r["best"] or 0,
            "added": r["added"], "size": sizes.get((r["kind"], r["tmdb_id"], r["tvdb_id"],
                               None if r["tmdb_id"] or r["tvdb_id"] else r["title"]), 0),
            "mine": bool(r["mine"]), "better": (r["kind"], r["tmdb_id"], r["tvdb_id"]) in better, "rating": m.get("rating"), "votes": m.get("votes") or 0, "rt": r["rt"],
            "members": sorted((r["members"] or "").split(","), key=str.lower) if r["members"] else [],
        })
    return jsonify(items=out, total=len(out), posters_pending=current_app.enricher.pending_count)


def _better(conn, uid):
    """Titles a member has in a higher resolution than mine: a film, or at least one same episode."""
    mine, out = {}, set()
    for r in conn.execute("SELECT kind, tmdb_id, tvdb_id, season, episodes, resolution FROM items "
                          "WHERE user_id=? AND resolution>0 AND COALESCE(tmdb_id, tvdb_id) IS NOT NULL", (uid,)):
        for e in json.loads(r["episodes"] or "[]") if r["kind"] == "episode" else [None]:
            k = (r["kind"], r["tmdb_id"], r["tvdb_id"], r["season"], e)
            mine[k] = max(mine.get(k, 0), r["resolution"])
    for r in conn.execute("SELECT i.kind, i.tmdb_id, i.tvdb_id, i.season, i.episodes, i.resolution FROM items i "
                          "JOIN users u ON u.id=i.user_id WHERE u.banned=0 AND i.user_id<>? AND i.resolution>0", (uid,)):
        title = (r["kind"], r["tmdb_id"], r["tvdb_id"])
        if title in out:
            continue
        for e in json.loads(r["episodes"] or "[]") if r["kind"] == "episode" else [None]:
            if r["resolution"] > mine.get((*title, r["season"], e), 1 << 30):
                out.add(title)
                break
    return out


def _title_args():
    kind = request.args.get("kind") if request.method == "GET" else (request.get_json(silent=True) or {}).get("kind")
    src = request.args if request.method == "GET" else (request.get_json(silent=True) or {})
    try:
        tmdb_id = int(src["tmdb_id"]) if src.get("tmdb_id") else None
        tvdb_id = int(src["tvdb_id"]) if src.get("tvdb_id") else None
    except (TypeError, ValueError):
        return None
    if kind not in ("movie", "episode") or not (tmdb_id or tvdb_id):
        return None
    return kind, tmdb_id, tvdb_id


@bp.get("/api/title")
@security.login_required
def title():
    conn = db.get()
    args = _title_args()
    if not args:
        return jsonify(error="kind et tmdb_id ou tvdb_id requis"), 400
    kind, tmdb_id, tvdb_id = args
    col, val = ("tmdb_id", tmdb_id) if tmdb_id else ("tvdb_id", tvdb_id)
    rows = conn.execute(
        f"""SELECT i.title, i.year, i.release_name, i.size, i.quality, i.resolution, i.languages, i.season, i.episodes,
                   i.torrent_id, i.tvdb_id, i.tmdb_id, i.slug, i.rt, t.info_hash, t.name AS tname, t.files AS tfiles, t.size AS tsize,
                   u.username, u.agent_seen_at, i.user_id
            FROM items i JOIN users u ON u.id=i.user_id LEFT JOIN torrents t ON t.id=i.torrent_id
            WHERE u.banned=0 AND i.kind=? AND i.{col}=?
            ORDER BY i.season, i.episodes, i.resolution DESC""",
        (kind, val),
    ).fetchall()
    releases, my_episodes, arr_url = {}, {}, None
    my_best = {}  # résolution que j'ai : par épisode, ou pour le film
    for r in rows:
        if r["user_id"] == request.user["id"] and r["resolution"]:
            for e in json.loads(r["episodes"] or "[]") if kind == "episode" else [None]:
                my_best[(r["season"], e)] = max(my_best.get((r["season"], e), 0), r["resolution"])
    me, online = request.user, core.online_ids(conn)
    for r in rows:
        key = r["info_hash"] or f"pending:{r['user_id']}:{r['release_name']}|{r['size']}"
        eps = json.loads(r["episodes"] or "[]")
        rel = releases.get(key)
        if not rel:
            rel = releases[key] = {
                "release_name": r["release_name"], "size": r["size"], "quality": r["quality"],
                "resolution": r["resolution"], "languages": json.loads(r["languages"] or "[]"),
                "season": r["season"], "episodes": [], "pack": False,
                "ready": bool(r["info_hash"]), "info_hash": r["info_hash"], "holders": [],
                "seeders": len(current_app.swarms.seeding_users(r["info_hash"]) & online) if r["info_hash"] else 0,
                "mine": False, "online": False, "seen_at": None, "better": False,
            }
        rel["episodes"] = sorted(set(rel["episodes"]) | set(eps))
        if any((r["resolution"] or 0) > my_best.get((r["season"], e), 1 << 30) for e in (eps if kind == "episode" else [None])):
            rel["better"] = True
        if r["info_hash"] and kind == "episode" and (len(rel["episodes"]) > 1 or (
                (r["tfiles"] or 1) > 1 and not re.search(r"S\d{1,3}E\d{1,4}", r["tname"] or "", re.I))):
            rel.update(pack=True, release_name=r["tname"], size=r["tsize"])
        if r["username"] not in rel["holders"]:
            rel["holders"].append(r["username"])
        rel["online"] = rel["online"] or r["user_id"] in online
        rel["seen_at"] = max(rel["seen_at"] or 0, r["agent_seen_at"] or 0) or None
        if r["user_id"] == request.user["id"]:
            rel["mine"] = True
            if kind == "movie" and me["radarr_url"] and r["tmdb_id"]:
                arr_url = f"{me['radarr_url']}/movie/{r['tmdb_id']}"
            elif kind == "episode" and me["sonarr_url"] and r["slug"]:
                arr_url = f"{me['sonarr_url']}/series/{quote(r['slug'], safe='')}"
            if kind == "episode":  # un pack peut n'être détenu qu'en partie : on compte par épisode
                my_episodes.setdefault(str(-1 if r["season"] is None else r["season"]), set()).update(eps)
    m = _meta_lookup(conn).get(tmdb.meta_key(kind, tmdb_id, tvdb_id)) or {}
    first = rows[0] if rows else {}
    mine_req = conn.execute(
        f"SELECT id, seasons, info_hash, state, detail, updated_at FROM requests WHERE user_id=? AND kind=? AND {col}=? "
        "ORDER BY id DESC LIMIT 30", (request.user["id"], kind, val)).fetchall()
    return jsonify(
        title=m.get("title") or (first["title"] if rows and first["title"] else first["release_name"] if rows else ""),
        year=m.get("year") or (first["year"] if rows else None), overview=m.get("overview"),
        poster=f"/posters/{m['poster']}" if m.get("poster") else None,
        kind=kind, tmdb_id=tmdb_id or m.get("tmdb_id"), tvdb_id=tvdb_id or (first["tvdb_id"] if rows else None),
        releases=list(releases.values()), my_episodes={k: sorted(v) for k, v in my_episodes.items()},
        can_request=bool(request.user["agent_token_hash"]), can_grab=_can_grab(request.user),
        seerr_url=request.user["seerr_url"] or None, arr_url=arr_url,
        rating=m.get("rating"), votes=m.get("votes") or 0, rt=max((r["rt"] or 0 for r in rows), default=0) or None,
        requests=[{"id": r["id"], "seasons": json.loads(r["seasons"]) if r["seasons"] else None,
                   "info_hash": r["info_hash"], "state": r["state"], "detail": r["detail"], "at": r["updated_at"]} for r in mine_req],
    )


def _available(conn):
    """{meta key: how the catalogue identifies it} for every title someone shares."""
    me, out = request.user["id"], {}
    for r in conn.execute("SELECT i.kind, i.tmdb_id, i.tvdb_id, MAX(i.title) AS title, MAX(i.year) AS year, "
                          "MAX(i.user_id=?) AS mine, MAX(i.rt) AS rt FROM items i JOIN users u ON u.id=i.user_id "
                          "WHERE u.banned=0 GROUP BY i.kind, i.tmdb_id, i.tvdb_id", (me,)):
        k = tmdb.meta_key(r["kind"], r["tmdb_id"], r["tvdb_id"])
        if k:
            out[k] = dict(r)
    return out


@bp.get("/api/cast")
@security.login_required
def cast():
    args = _title_args()
    key = tmdb.meta_key(*args) if args else None
    if not key:
        return jsonify(error="titre invalide"), 400
    conn = db.get()
    rows = conn.execute("SELECT p.id, p.name, p.photo, c.role FROM credits c JOIN people p ON p.id=c.person_id "
                        "WHERE c.kind=? AND c.ext_id=? ORDER BY c.position", key).fetchall()
    shared, others = _available(conn), {}
    ids = [r["id"] for r in rows]
    for c in conn.execute(f"SELECT person_id, kind, ext_id FROM credits WHERE person_id IN ({','.join('?' * len(ids))})", ids):
        k = (c["kind"], c["ext_id"])
        if k != key and k in shared:
            others[c["person_id"]] = others.get(c["person_id"], 0) + 1
    return jsonify(cast=[{"id": r["id"], "name": r["name"], "role": r["role"], "others": others.get(r["id"], 0),
                          "photo": f"/people/{r['id']}.jpg" if r["photo"] else None} for r in rows])


@bp.get("/api/person/<int:pid>")
@security.login_required
def person(pid):
    """What members share with this actor, newest first."""
    conn = db.get()
    p = conn.execute("SELECT * FROM people WHERE id=?", (pid,)).fetchone()
    if not p:
        return jsonify(error="Personne inconnue"), 404
    shared, titles = _available(conn), []
    for c in conn.execute("SELECT c.kind, c.ext_id, c.role, m.title, m.year, m.poster, m.rating, m.votes FROM credits c "
                          "JOIN meta m ON m.kind=c.kind AND m.ext_id=c.ext_id WHERE c.person_id=?", (pid,)):
        it = shared.get((c["kind"], c["ext_id"]))
        if it:
            titles.append({"kind": it["kind"], "tmdb_id": it["tmdb_id"], "tvdb_id": it["tvdb_id"], "mine": bool(it["mine"]),
                           "title": c["title"] or it["title"], "year": c["year"] or it["year"], "role": c["role"],
                           "poster": f"/posters/{c['poster']}" if c["poster"] else None,
                           "rating": c["rating"], "votes": c["votes"] or 0, "rt": it["rt"]})
    titles.sort(key=lambda x: -(x["year"] or 0))
    return jsonify(id=pid, name=p["name"], photo=f"/people/{pid}.jpg" if p["photo"] else None, titles=titles)


@bp.get("/api/trailer")
@security.login_required
def trailer():
    """Looked up the first time someone opens the page, then kept with the title's details."""
    args = _title_args()
    if not args:
        return jsonify(error="titre invalide"), 400
    conn = db.get()
    key = tmdb.meta_key(*args)
    row = conn.execute("SELECT tmdb_id, trailer FROM meta WHERE kind=? AND ext_id=?", key).fetchone() if key else None
    if not row or not row["tmdb_id"]:
        return jsonify(youtube=None)
    yt = row["trailer"]
    if yt is None:
        api_key = security.decrypt(db.setting(conn, "tmdb_key", ""))
        if not api_key:
            return jsonify(youtube=None)
        try:
            yt = tmdb.trailer(api_key, args[0], row["tmdb_id"], db.setting(conn, "tmdb_language", "fr-FR"))
        except tmdb.TmdbError:
            return jsonify(youtube=None)  # pas mémorisé : nouvel essai à la prochaine ouverture
        conn.execute("UPDATE meta SET trailer=? WHERE kind=? AND ext_id=?", (yt, *key))
    return jsonify(youtube=yt or None)


def _can_grab(user):
    """An older agent would ignore the chosen release and add the whole title."""
    v = updates.parse(user["agent_version"])
    return bool(user["agent_token_hash"] and v and v >= (0, 6, 0))


@bp.post("/api/requests")
@security.login_required
def create_request():
    """« Ajouter à mon Radarr / Sonarr » : l'agent du membre s'en charge."""
    conn = db.get()
    args = _title_args()
    if not args:
        return jsonify(error="titre invalide"), 400
    kind, tmdb_id, tvdb_id = args
    user = request.user
    if not user["agent_token_hash"]:
        return jsonify(error="Aucun agent rattaché à ton compte : installe l'agent pour pouvoir ajouter des titres."), 409
    data = request.get_json(silent=True) or {}
    seasons = None
    if kind == "episode" and data.get("seasons"):
        try:
            seasons = sorted({int(x) for x in data["seasons"]})
        except (TypeError, ValueError):
            return jsonify(error="saisons invalides"), 400
    col, val = ("tmdb_id", tmdb_id) if tmdb_id else ("tvdb_id", tvdb_id)
    m = _meta_lookup(conn).get(tmdb.meta_key(kind, tmdb_id, tvdb_id)) or {}
    row = conn.execute(f"SELECT MAX(title) AS title, MAX(year) AS year, MAX(tvdb_id) AS tvdb, MAX(tmdb_id) AS tmdb "
                       f"FROM items WHERE kind=? AND {col}=?", (kind, val)).fetchone()
    info_hash = str(data.get("info_hash") or "").lower() or None
    if info_hash:  # « Télécharger cette release »
        if not _can_grab(user):
            return jsonify(error="Mets ton agent à jour (0.6.0 ou plus) pour choisir une release"), 409
        rel = core.release_of(conn, info_hash, kind, col, val)
        if not rel:
            return jsonify(error="Cette release n'existe plus : recharge la page"), 404
        if not (rel["holders"] & core.online_ids(conn)) - {user["id"]}:
            return jsonify(error="Celui qui a cette release est hors ligne : réessaie plus tard"), 409
        seasons = None
    now = int(time.time())
    dup = conn.execute(
        f"SELECT id FROM requests WHERE user_id=? AND kind=? AND {col}=? AND COALESCE(seasons,'')=? "
        "AND COALESCE(info_hash,'')=? "
        "AND state IN ('queued','taken') AND created_at > ?",
        (user["id"], kind, val, json.dumps(seasons) if seasons else "", info_hash or "", now - 600)).fetchone()
    if not dup:
        conn.execute(
            "INSERT INTO requests(user_id, kind, tmdb_id, tvdb_id, seasons, title, year, created_at, updated_at, info_hash) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (user["id"], kind, tmdb_id or m.get("tmdb_id") or row["tmdb"], tvdb_id or row["tvdb"],
             json.dumps(seasons) if seasons else None, m.get("title") or row["title"], m.get("year") or row["year"],
             now, now, info_hash))
    if info_hash:
        return jsonify(ok=True)
    # Les potes qui ont ce titre sans l'avoir encore préparé le passent en premier.
    where = f"kind=? AND {col}=? AND torrent_id IS NULL AND user_id<>?"
    params = [kind, val, user["id"]]
    if seasons:
        where += f" AND season IN ({','.join('?' * len(seasons))})"
        params += seasons
    conn.execute(f"UPDATE items SET priority_at=? WHERE {where}", (now, *params))
    return jsonify(ok=True)


# ---------------------------------------------------------------- account
def _status(row):
    try:
        return json.loads(row["agent_status"] or "{}")
    except ValueError:
        return {}


@bp.get("/api/account")
@security.login_required
def account():
    conn = db.get()
    u = request.user
    public = (db.setting(conn, "public_url") or request.host_url).rstrip("/")
    counts = conn.execute(
        "SELECT COUNT(*) total, SUM(CASE WHEN torrent_id IS NOT NULL THEN 1 ELSE 0 END) ready "
        "FROM items WHERE user_id=?", (u["id"],),
    ).fetchone()
    return jsonify(
        username=u["username"], is_admin=bool(u["is_admin"]),
        totp=bool(u["totp_secret"]), recovery_left=len(json.loads(u["totp_recovery"] or "[]")),
        passkeys=passkeys.listing(u["id"]),
        torznab={"url": f"{public}/torznab", "api_key": u["torznab_key"]},
        tracker={"announce": f"{public}/announce", "passkey": u["passkey"]},
        agent={"name": u["agent_name"], "version": u["agent_version"], "seen_at": u["agent_seen_at"], "online": core.agent_online(u),
               "status": _status(u), "registered": bool(u["agent_token_hash"]),
               "url": u["agent_url"], "port": current_app.ports.view(u["id"])},
        notify=notify.view(u),
        shared={"total": counts["total"] or 0, "ready": counts["ready"] or 0},
    )


@bp.post("/api/account/lang")
@security.login_required
def set_lang():
    code = str((request.get_json(silent=True) or {}).get("lang") or "")
    if not LOCALE_RE.match(code):
        return jsonify(error="langue inconnue"), 400
    db.get().execute("UPDATE users SET lang=? WHERE id=?", (code, request.user["id"]))
    return jsonify(ok=True)


@bp.post("/api/account/port-check")
@security.login_required
def port_check():
    """Nouveau test au prochain contact de l'agent (moins d'une minute)."""
    current_app.ports.again(request.user["id"])
    return jsonify(ok=True)


@bp.post("/api/account/prefs")
@security.login_required
def set_prefs():
    data = request.get_json(silent=True) or {}
    if not isinstance(data.get("show_recent"), bool):
        return jsonify(error="réglage invalide"), 400
    db.get().execute("UPDATE users SET show_recent=? WHERE id=?", (int(data["show_recent"]), request.user["id"]))
    return jsonify(ok=True)


@bp.post("/api/account/password")
@security.login_required
def change_password():
    data = request.get_json(silent=True) or {}
    refused = security.reauth({"password": data.get("current")}, False)
    if refused:
        return jsonify(error=refused[0]), refused[1]
    if len(data.get("new") or "") < 10:
        return jsonify(error="Nouveau mot de passe : 10 caractères minimum"), 400
    db.get().execute("UPDATE users SET password_hash=? WHERE id=?",
                     (generate_password_hash(data["new"]), request.user["id"]))
    security.start_session(db.get().execute("SELECT * FROM users WHERE id=?", (request.user["id"],)).fetchone())
    return jsonify(ok=True)


@bp.post("/api/account/2fa/start")
@security.login_required
def totp_start():
    if request.user["totp_secret"]:
        return jsonify(error="La double authentification est déjà active"), 400
    refused = security.reauth(request.get_json(silent=True) or {}, False)
    if refused:
        return jsonify(error=refused[0]), refused[1]
    # Recommencer sans avoir validé garde la même clé : un QR code déjà scanné reste bon.
    secret = security.decrypt(request.user["totp_pending"] or "") or totp.new_secret()
    db.get().execute("UPDATE users SET totp_pending=? WHERE id=?", (security.encrypt(secret), request.user["id"]))
    return jsonify(ok=True, **totp.enrolment(secret, request.user["username"], db.setting(db.get(), "server_name") or "potarr"))


@bp.post("/api/account/2fa/enable")
@security.login_required
def totp_enable():
    pending = security.decrypt(request.user["totp_pending"] or "")
    if request.user["totp_secret"] or not pending:
        return jsonify(error="Recommence depuis le début"), 400
    step = totp.match(pending, (request.get_json(silent=True) or {}).get("code"))
    if not step:
        return jsonify(error="Code incorrect : vérifie aussi que l'heure du téléphone et du serveur est juste"), 400
    codes, hashes = totp.new_recovery()
    db.get().execute("UPDATE users SET totp_secret=?, totp_pending=NULL, totp_last=?, totp_recovery=? WHERE id=?",
                     (security.encrypt(pending), step, json.dumps(hashes), request.user["id"]))
    security.refresh_session(request.user["id"])
    return jsonify(ok=True, recovery=codes)


@bp.post("/api/account/2fa/disable")
@security.login_required
def totp_disable():
    refused = security.reauth(request.get_json(silent=True) or {}, True)
    if refused:
        return jsonify(error=refused[0]), refused[1]
    _clear_totp(request.user["id"])
    security.refresh_session(request.user["id"])
    return jsonify(ok=True)


def _clear_totp(uid):
    return db.get().execute("UPDATE users SET totp_secret=NULL, totp_recovery=NULL, totp_pending=NULL, totp_last=0 "
                            "WHERE id=?", (uid,)).rowcount


@bp.post("/api/account/rotate-torznab")
@security.login_required
def rotate_torznab():
    key = security.new_hexkey()
    db.get().execute("UPDATE users SET torznab_key=? WHERE id=?", (key, request.user["id"]))
    return jsonify(ok=True, api_key=key)


# ---------------------------------------------------------------- admin
@bp.get("/api/admin/overview")
@security.admin_required
def admin_overview():
    conn = db.get()
    users = []
    now = time.time()
    for u in conn.execute("SELECT * FROM users ORDER BY created_at"):
        c = conn.execute(
            "SELECT COUNT(*) total, SUM(CASE WHEN torrent_id IS NOT NULL THEN 1 ELSE 0 END) ready "
            "FROM items WHERE user_id=?", (u["id"],)).fetchone()
        st = _status(u)
        users.append({
            "id": u["id"], "username": u["username"], "is_admin": bool(u["is_admin"]),
            "banned": bool(u["banned"]), "totp": bool(u["totp_secret"]), "agent_name": u["agent_name"], "agent_version": u["agent_version"],
            "agent_seen_at": u["agent_seen_at"],
            "online": core.agent_online(u),
            "services": st.get("services") or {}, "errors": st.get("errors") or [],
            "hashing": st.get("hashing") or {}, "port": current_app.ports.view(u["id"]),
            "items": c["total"] or 0, "ready": c["ready"] or 0,
        })
    invites = [dict(r) for r in conn.execute(
        """SELECT i.*, u.username AS used_by_name FROM invites i
           LEFT JOIN users u ON u.id=i.used_by ORDER BY i.created_at DESC LIMIT 100""")]
    settings = {
        "public_url": db.setting(conn, "public_url", ""),
        "server_name": db.setting(conn, "server_name", "potarr"),
        "tmdb_language": db.setting(conn, "tmdb_language", "fr-FR"),
        "tmdb_key_set": bool(security.decrypt(db.setting(conn, "tmdb_key", ""))),
        "wan_ip": db.setting(conn, "wan_ip", ""),
        "wan_auto": current_app.wan_auto.get("ip"),
        "wan_effective": current_app.wan_ip(),
        # derrière un proxy mais TRUSTED_PROXIES=0 : tous les pairs auraient l'IP du proxy
        "proxy_untrusted": bool(request.headers.get("X-Forwarded-For")) and not current_app.trusted_hops,
    }
    torrents = conn.execute("SELECT COUNT(*) c FROM torrents").fetchone()["c"]
    return jsonify(users=users, invites=invites, settings=settings,
                   tracker=current_app.swarms.stats() | {"torrents": torrents})


@bp.post("/api/admin/invites")
@security.admin_required
def create_invite():
    data = request.get_json(silent=True) or {}
    days = int(data.get("days") or 0)
    code = security.new_invite_code()
    now = int(time.time())
    db.get().execute(
        "INSERT INTO invites(code, note, created_at, expires_at) VALUES(?,?,?,?)",
        (code, (data.get("note") or "")[:120], now, now + days * 86400 if days > 0 else None),
    )
    return jsonify(ok=True, code=code)


@bp.delete("/api/admin/invites/<code>")
@security.admin_required
def delete_invite(code):
    db.get().execute("DELETE FROM invites WHERE code=? AND used_by IS NULL", (code,))
    return jsonify(ok=True)


@bp.post("/api/admin/users/<int:uid>/ban")
@security.admin_required
def ban(uid):
    banned = bool((request.get_json(silent=True) or {}).get("banned", True))
    conn = db.get()
    target = conn.execute("SELECT is_admin FROM users WHERE id=?", (uid,)).fetchone()
    if not target:
        return jsonify(error="Utilisateur inconnu"), 404
    if target["is_admin"]:
        return jsonify(error="On ne suspend pas l'administrateur"), 400
    conn.execute("UPDATE users SET banned=? WHERE id=?", (int(banned), uid))
    if banned:
        current_app.swarms.drop_user(uid)
        conn.execute("UPDATE jobs SET state='failed', detail='membre suspendu' "
                     "WHERE user_id=? AND state IN ('queued','taken')", (uid,))
    return jsonify(ok=True)


@bp.post("/api/admin/users/<int:uid>/reset-2fa")
@security.admin_required
def reset_2fa(uid):
    """A member lost their phone and their recovery codes."""
    if uid == request.user["id"]:
        return jsonify(error="Pour ton propre compte, passe par Mon compte"), 400
    if not _clear_totp(uid):
        return jsonify(error="Utilisateur inconnu"), 404
    return jsonify(ok=True)


@bp.delete("/api/admin/users/<int:uid>")
@security.admin_required
def delete_user(uid):
    conn = db.get()
    target = conn.execute("SELECT is_admin FROM users WHERE id=?", (uid,)).fetchone()
    if not target:
        return jsonify(error="Utilisateur inconnu"), 404
    if target["is_admin"]:
        return jsonify(error="On ne supprime pas l'administrateur"), 400
    current_app.swarms.drop_user(uid)
    current_app.ports.forget(uid)
    conn.execute("DELETE FROM users WHERE id=?", (uid,))
    # les torrents qu'il a créés restent tant qu'un autre membre les détient
    conn.execute("DELETE FROM torrents WHERE id NOT IN "
                 "(SELECT DISTINCT torrent_id FROM items WHERE torrent_id IS NOT NULL)")
    return jsonify(ok=True)


@bp.post("/api/admin/settings")
@security.admin_required
def admin_settings():
    data = request.get_json(silent=True) or {}
    conn = db.get()
    if "public_url" in data:
        url = (data["public_url"] or "").strip().rstrip("/")
        if not URL_RE.match(url):
            return jsonify(error="Adresse publique invalide"), 400
        db.set_setting(conn, "public_url", url)
    if "server_name" in data:
        db.set_setting(conn, "server_name", (data["server_name"] or "potarr").strip()[:60] or "potarr")
    if "tmdb_language" in data:
        db.set_setting(conn, "tmdb_language", (data["tmdb_language"] or "fr-FR").strip()[:10])
    if "wan_ip" in data:
        wan = (data["wan_ip"] or "").strip()
        if wan:
            try:
                ipaddress.ip_address(wan)
            except ValueError:
                return jsonify(error="IP publique invalide"), 400
        db.set_setting(conn, "wan_ip", wan)
    if data.get("tmdb_key"):
        db.set_setting(conn, "tmdb_key", security.encrypt(data["tmdb_key"].strip()))
        current_app.enricher.queue_missing(conn)
    return jsonify(ok=True)


@bp.post("/api/admin/tmdb-refresh")
@security.admin_required
def tmdb_refresh():
    conn = db.get()
    conn.execute("DELETE FROM meta")
    n = current_app.enricher.queue_missing(conn)
    return jsonify(ok=True, queued=n)


# ---------------------------------------------------------------- langues
# Fichiers de langue : locales/<code>.json à côté du code. Un fichier du même nom
# dans <config>/locales/ le remplace ou en ajoute un (pour tester une traduction
# sans reconstruire l'image).
LOCALE_DIRS = [os.path.join(os.environ.get("DATA_DIR", "/config"), "locales"),
               os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "locales")]
LOCALE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")


@bp.get("/locales/index.json")
def locales_index():
    seen = {}
    for d in reversed(LOCALE_DIRS):
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            code = name[:-5] if name.endswith(".json") else ""
            if not LOCALE_RE.match(code):
                continue
            try:
                with open(os.path.join(d, name), encoding="utf-8") as fh:
                    meta = json.load(fh).get("_meta", {})
            except (OSError, ValueError):
                continue
            seen[code] = {"code": code, "label": str(meta.get("label") or code)}
    seen.setdefault("fr", {"code": "fr", "label": "Français"})
    return jsonify(sorted(seen.values(), key=lambda x: x["label"].lower()))


@bp.get("/locales/<code>.json")
def locale_file(code):
    if not LOCALE_RE.match(code):
        return jsonify(error="langue inconnue"), 404
    for d in LOCALE_DIRS:
        path = os.path.join(d, f"{code}.json")
        if os.path.isfile(path):
            resp = send_from_directory(d, f"{code}.json", max_age=300)
            resp.headers["Content-Type"] = "application/json; charset=utf-8"
            return resp
    return jsonify(error="langue inconnue"), 404
