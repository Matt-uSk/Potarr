"""Activity log: who took what, from whom, when. Built from what qBittorrent tells the tracker.

Figures come from the members' own clients, about every 30 minutes, plus exactly at the
start and at the end of a download. Rows older than KEEP_DAYS are deleted.
"""
import json
import time

from flask import Blueprint, current_app, jsonify, request

from . import core, db, security

bp = Blueprint("history", __name__)
KEEP_DAYS = 90
RESUME = 7 * 86400     # un téléchargement mis en pause puis repris reste la même ligne
SILENT = 2 * 3600      # sans annonce depuis deux heures : interrompu
PAGE = 50


def number(raw) -> int:
    try:
        return min(max(0, int(raw)), 1 << 50)
    except (TypeError, ValueError):
        return 0


def record(conn, ih, name, size, uid, left, event, uploaded, before, seeding):
    """One announce. before: this peer's previous one (or None); seeding: members sending it now."""
    now = int(time.time())
    if left > 0 and event != "stopped":
        # Reprend la ligne en pause s'il y en a une ; l'index unique évite les doublons en parallèle.
        cur = conn.execute("UPDATE transfers SET left_bytes=?, updated_at=? WHERE info_hash=? AND user_id=? AND state='active'",
                           (left, now, ih, uid))
        if not cur.rowcount:
            cur = conn.execute(
                "UPDATE OR IGNORE transfers SET state='active', left_bytes=?, updated_at=? WHERE id=(SELECT id FROM transfers "
                "WHERE info_hash=? AND user_id=? AND state='stopped' AND updated_at>? ORDER BY id DESC LIMIT 1)",
                (left, now, ih, uid, now - RESUME))
        if not cur.rowcount:
            conn.execute("INSERT OR IGNORE INTO transfers(info_hash, name, size, user_id, state, first_left, left_bytes, "
                         "started_at, updated_at) VALUES(?,?,?,?,'active',?,?,?,?)",
                         (ih, name, size, uid, min(left, size), left, now, now))
    elif left > 0:
        conn.execute("UPDATE transfers SET state='stopped', left_bytes=?, updated_at=? "
                     "WHERE info_hash=? AND user_id=? AND state='active'", (left, now, ih, uid))
    else:
        # La vitesse n'est juste que si le client signale la fin au moment où elle arrive.
        cur = conn.execute("UPDATE transfers SET state='done', left_bytes=0, finished_at=?, updated_at=?, "
                     "speed=CASE WHEN ? THEN first_left / MAX(1, ? - started_at) END "
                     "WHERE info_hash=? AND user_id=? AND state='active'",
                     (now, now, event == "completed", now, ih, uid))
        if cur.rowcount and event == "completed":
            current_app.notifier.downloaded(conn, uid, name)
    # Sources possibles, en attendant qu'elles disent combien elles ont envoyé.
    if left > 0 or event == "completed":
        for src in seeding - {uid}:
            conn.execute("INSERT OR IGNORE INTO transfer_sources(transfer_id, user_id) SELECT id, ? FROM transfers "
                         "WHERE info_hash=? AND user_id=? AND updated_at=?", (src, ih, uid, now))
    # Compteur remis à zéro par le client à chaque « started » ; inconnu (serveur redémarré) : on repart d'ici.
    if event == "started" or before is None:
        return
    sent = uploaded - before["uploaded"]
    if sent <= 0:
        return
    takers = [r["id"] for r in conn.execute(
        "SELECT id FROM transfers WHERE info_hash=? AND user_id<>? AND (state='active' OR updated_at>=?)",
        (ih, uid, int(before["seen"]) - 60))]
    for tid in takers:  # plusieurs en même temps : part égale, signalée comme approximative
        conn.execute(
            "INSERT INTO transfer_sources(transfer_id, user_id, sent, shared) VALUES(?,?,MIN(?,?),?) "
            "ON CONFLICT(transfer_id, user_id) DO UPDATE SET sent=MIN(sent+excluded.sent, ?), shared=MAX(shared, excluded.shared)",
            (tid, uid, sent // len(takers), size, int(len(takers) > 1), size))


_last_purge = 0.0


def purge(conn, force=False):
    """Once a day, called when an agent reports in."""
    global _last_purge  # noqa: PLW0603
    now = time.time()
    if not force and now - _last_purge < 86400:
        return
    _last_purge = now
    old = int(now) - KEEP_DAYS * 86400
    conn.execute("DELETE FROM transfers WHERE updated_at<?", (old,))
    for table in ("jobs", "requests"):  # une demande en attente du retour d'un pote est gardée
        conn.execute(f"DELETE FROM {table} WHERE state IN ('done','failed') AND updated_at<?", (old,))


def _state(r, now):
    if r["state"] == "active" and now - r["updated_at"] > SILENT:
        return "silent"
    return r["state"]


@bp.get("/api/activity/<view>")
@security.login_required
def activity(view):
    """A member sees only their own exchanges; the admin sees everything, or theirs with ?mine=1."""
    conn, me, now = db.get(), request.user, int(time.time())
    everyone = bool(me["is_admin"]) and request.args.get("mine") != "1"
    page = min(max(1, number(request.args.get("page")) or 1), 10000)
    state = request.args.get("state") or ""
    where, args = [], []
    if view == "transfers":
        table = "transfers x JOIN users u ON u.id=x.user_id"
        cols, order = "x.*, u.username", "x.started_at DESC, x.id DESC"
        if not everyone:
            # Source sans envoi déclaré : seulement tant que personne n'a dit avoir envoyé le fichier.
            where.append("(x.user_id=? OR EXISTS(SELECT 1 FROM transfer_sources s WHERE s.transfer_id=x.id AND s.user_id=? "
                         "AND (s.sent>0 OR NOT EXISTS(SELECT 1 FROM transfer_sources o WHERE o.transfer_id=x.id AND o.sent>0))))")
            args += [me["id"], me["id"]]
        if state == "done":
            where.append("x.state='done'")
        elif state == "active":
            where.append("x.state='active' AND x.updated_at>=?")
            args.append(now - SILENT)
        elif state == "failed":
            where.append("(x.state='stopped' OR (x.state='active' AND x.updated_at<?))")
            args.append(now - SILENT)
    elif view in ("requests", "seeds"):
        if view == "requests":
            table, cols = "requests x JOIN users u ON u.id=x.user_id", "x.*, u.username"
            mine = "x.user_id=?"
        else:
            table = ("jobs x JOIN users u ON u.id=x.user_id JOIN torrents t ON t.id=x.torrent_id "
                     "LEFT JOIN users b ON b.id=x.requested_by")
            cols, mine = "x.*, u.username, t.name, b.username AS asker", "(x.user_id=? OR x.requested_by=?)"
        order = "x.created_at DESC, x.id DESC"
        if not everyone:
            where.append(mine)
            args += [me["id"]] * mine.count("?")
        if state in ("done", "failed"):
            where.append("x.state=?")
            args.append(state)
        elif state == "active":
            where.append("x.state IN ('queued','taken')")
    else:
        return jsonify(error="Inconnu"), 404
    cond = f" WHERE {' AND '.join(where)}" if where else ""
    total = conn.execute(f"SELECT COUNT(*) FROM {table}{cond}", args).fetchone()[0]
    rows = conn.execute(f"SELECT {cols} FROM {table}{cond} ORDER BY {order} LIMIT {PAGE} OFFSET ?",
                        (*args, (page - 1) * PAGE)).fetchall()
    out = []
    for r in rows:
        if view == "transfers":
            src = conn.execute("SELECT s.user_id, s.sent, s.shared, u.username FROM transfer_sources s "
                               "JOIN users u ON u.id=s.user_id WHERE s.transfer_id=? ORDER BY s.sent DESC", (r["id"],)).fetchall()
            if not everyone and r["user_id"] != me["id"]:
                src = [s for s in src if s["user_id"] == me["id"]]
            told = [s for s in src if s["sent"]] or src
            out.append({"name": r["name"], "size": r["size"], "who": r["username"], "mine": r["user_id"] == me["id"],
                        "from": [{"who": s["username"], "sent": s["sent"], "shared": bool(s["shared"])} for s in told],
                        "state": _state(r, now), "progress": round(1 - min(r["left_bytes"], r["size"]) / max(1, r["size"]), 4),
                        "started_at": r["started_at"], "finished_at": r["finished_at"], "updated_at": r["updated_at"],
                        "speed": r["speed"]})
        elif view == "requests":
            out.append({"name": r["title"] or "?", "year": r["year"], "seasons": json.loads(r["seasons"] or "null"),
                        "release": bool(r["info_hash"]), "who": r["username"], "state": r["state"], "detail": r["detail"],
                        "at": r["created_at"]})
        else:
            out.append({"name": r["name"], "who": r["username"], "asker": r["asker"], "state": r["state"],
                        "detail": r["detail"], "at": r["created_at"]})
    return jsonify(items=out, total=total, page=page, pages=max(1, -(-total // PAGE)), keep_days=KEEP_DAYS,
                   everyone=everyone)


def _library(conn, uid=None):
    """What is shared: distinct films, series and episodes; the same release at two members' counts once."""
    # Suspendus exclus, comme dans le catalogue.
    src = "items i JOIN users u ON u.id=i.user_id WHERE u.banned=0" + (" AND i.user_id=?" if uid else "")
    args = (uid,) if uid else ()
    title = "COALESCE(i.tmdb_id, i.tvdb_id, i.title)"
    films, series = (conn.execute(f"SELECT COUNT(DISTINCT {title}) FROM {src} AND i.kind=?", (*args, k)).fetchone()[0]
                     for k in ("movie", "episode"))
    episodes = conn.execute(f"SELECT COUNT(DISTINCT {title} || '|' || i.season || '|' || e.value) FROM items i "
                            "JOIN users u ON u.id=i.user_id, json_each(COALESCE(i.episodes, '[]')) e "
                            f"WHERE u.banned=0 AND i.kind='episode'{' AND i.user_id=?' if uid else ''}", args).fetchone()[0]
    files, size = conn.execute(f"SELECT COUNT(*), COALESCE(SUM(size), 0) FROM (SELECT MAX(i.size) size FROM {src} GROUP BY i.group_key)",
                               args).fetchone()
    return {"films": films, "series": series, "episodes": episodes, "files": files, "size": size}


@bp.get("/api/stats")
@security.login_required
def stats():
    """The group's figures, for every member. Never says who took what, nor how much anyone sent."""
    conn = db.get()
    members = [{"who": u["username"], "me": u["id"] == request.user["id"], "online": core.agent_online(u), **_library(conn, u["id"])}
               for u in conn.execute("SELECT * FROM users WHERE banned=0 AND agent_token_hash IS NOT NULL ORDER BY username")]
    done, moved = conn.execute("SELECT COALESCE(SUM(state='done'), 0), COALESCE(SUM(MAX(0, first_left-left_bytes)), 0) FROM transfers").fetchone()
    return jsonify(library=_library(conn), members=members, keep_days=KEEP_DAYS, exchanged={"done": done, "size": moved},
                   tracker=current_app.swarms.stats() | {"torrents": conn.execute("SELECT COUNT(*) FROM torrents").fetchone()[0]})
