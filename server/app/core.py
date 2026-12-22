"""Catalogue ingest, torrent attachment and seed jobs."""
import json
import re
import time

from . import torrentmeta

MAX_ITEMS_PER_PUSH = 50000
JOB_SEEDERS = 3            # agents sollicités par demande
AGENT_FRESH = 7 * 86400    # un agent muet depuis plus longtemps n'est plus sollicité
JOB_DEDUP = 6 * 3600
ONLINE = 300                # l'agent appelle toutes les 20 s ; au-delà, il est considéré hors ligne


def group_key(release_name: str, size: int) -> str:
    return f"{(release_name or '').strip().lower()}|{int(size or 0)}"


CONTROL = re.compile(r"[\x00-\x1f\x7f\ufffe\uffff\ud800-\udfff]")
MAX_INT = 2 ** 53


def text(value, limit):
    """Control characters would break the Torznab XML for every member."""
    return CONTROL.sub("", str(value or "")).strip()[:limit]


def as_int(v):
    try:
        n = int(v) if v not in (None, "") else None
    except (TypeError, ValueError, OverflowError):
        return None
    return n if n is None or abs(n) <= MAX_INT else None


def _clean_item(raw: dict) -> dict:
    kind = raw.get("kind")
    if kind not in ("movie", "episode"):
        raise ValueError("kind doit valoir movie ou episode")
    local_id = str(raw.get("id") or "").strip()
    release = text(raw.get("release_name"), 400)
    size = as_int(raw.get("size")) or 0
    if not local_id or not release or size <= 0:
        raise ValueError("id, release_name et size sont obligatoires")

    q = raw.get("quality") or {}
    eps = raw.get("episodes") or []
    src = (raw.get("source_hash") or "").strip().lower() or None
    if src and (len(src) != 40 or any(c not in "0123456789abcdef" for c in src)):
        src = None
    return {
        "local_id": local_id[:120],
        "kind": kind,
        "title": text(raw.get("title"), 300),
        "year": as_int(raw.get("year")),
        "tmdb_id": as_int(raw.get("tmdb_id")),
        "tvdb_id": as_int(raw.get("tvdb_id")),
        "imdb_id": (text(raw.get("imdb_id"), 20) or None),
        "season": as_int(raw.get("season")),
        "episodes": json.dumps([e for e in (as_int(x) for x in eps) if e is not None]),
        "release_name": release,
        "size": size,
        "quality": text(q.get("name"), 60),
        "resolution": as_int(q.get("resolution")),
        "languages": json.dumps([text(l, 40) for l in (raw.get("languages") or [])][:12]),
        "source_hash": src,
        "group_key": group_key(release, size),
        "slug": text(raw.get("slug"), 200) or None,
        "rt": rt if (rt := as_int(raw.get("rt"))) and 0 < rt <= 100 else None,
        "added_at": str(raw.get("added") or "")[:40] or None,
    }


def ingest_catalog(conn, user_id: int, raw_items: list, full: bool = True) -> dict:
    if len(raw_items) > MAX_ITEMS_PER_PUSH:
        raise ValueError(f"trop d'éléments ({len(raw_items)} > {MAX_ITEMS_PER_PUSH})")
    now = int(time.time())
    cleaned, rejected = [], 0
    for raw in raw_items:
        try:
            cleaned.append(_clean_item(raw))
        except (ValueError, TypeError, AttributeError):
            rejected += 1

    conn.execute("BEGIN")
    try:
        seen = set()
        for it in cleaned:
            seen.add(it["local_id"])
            conn.execute(
                """INSERT INTO items(user_id, local_id, kind, title, year, tmdb_id, tvdb_id, imdb_id,
                     season, episodes, release_name, size, quality, resolution, languages,
                     source_hash, group_key, slug, rt, added_at, updated_at)
                   VALUES(:uid,:local_id,:kind,:title,:year,:tmdb_id,:tvdb_id,:imdb_id,:season,
                     :episodes,:release_name,:size,:quality,:resolution,:languages,:source_hash,
                     :group_key,:slug,:rt,:added_at,:now)
                   ON CONFLICT(user_id, local_id) DO UPDATE SET
                     kind=excluded.kind, title=excluded.title, year=excluded.year,
                     tmdb_id=excluded.tmdb_id, tvdb_id=excluded.tvdb_id, imdb_id=excluded.imdb_id,
                     season=excluded.season, episodes=excluded.episodes,
                     torrent_id=CASE WHEN items.group_key=excluded.group_key THEN items.torrent_id ELSE NULL END,
                     adopt_blocked=CASE WHEN items.group_key=excluded.group_key THEN items.adopt_blocked ELSE 0 END,
                     release_name=excluded.release_name, size=excluded.size,
                     quality=excluded.quality, resolution=excluded.resolution,
                     languages=excluded.languages, source_hash=excluded.source_hash,
                     group_key=excluded.group_key, slug=excluded.slug, rt=excluded.rt, added_at=excluded.added_at,
                     updated_at=excluded.updated_at""",
                {**it, "uid": user_id, "now": now},
            )
        removed = 0
        if full:
            existing = [r["local_id"] for r in conn.execute(
                "SELECT local_id FROM items WHERE user_id=?", (user_id,))]
            gone = [lid for lid in existing if lid not in seen]
            for i in range(0, len(gone), 500):
                chunk = gone[i:i + 500]
                conn.execute(
                    f"DELETE FROM items WHERE user_id=? AND local_id IN ({','.join('?' * len(chunk))})",
                    (user_id, *chunk),
                )
            removed = len(gone)

        # Adoption : un torrent existe déjà pour la même release (même nom, même taille)
        conn.execute(
            """UPDATE items SET torrent_id = (
                 SELECT t.id FROM torrents t WHERE t.group_key = items.group_key
                 ORDER BY t.id LIMIT 1)
               WHERE user_id=? AND torrent_id IS NULL AND adopt_blocked=0
                 AND EXISTS (SELECT 1 FROM torrents t WHERE t.group_key = items.group_key)""",
            (user_id,),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    needed = [
        {"id": r["local_id"], "source_hash": r["source_hash"]}
        for r in conn.execute(
            "SELECT local_id, source_hash FROM items WHERE user_id=? AND torrent_id IS NULL",
            (user_id,),
        )
    ]
    total = conn.execute("SELECT COUNT(*) c FROM items WHERE user_id=?", (user_id,)).fetchone()["c"]
    return {"accepted": len(cleaned), "rejected": rejected, "removed": removed,
            "total": total, "needed": needed}


def attach_torrent(conn, user_id: int, local_id: str, info_raw: bytes, source_hash: str = None) -> dict:
    item = conn.execute(
        "SELECT * FROM items WHERE user_id=? AND local_id=?", (user_id, local_id)
    ).fetchone()
    if not item:
        raise LookupError("élément inconnu — pousse d'abord le catalogue")
    summary = torrentmeta.validate_info(info_raw)
    if summary["size"] < item["size"]:
        raise torrentmeta.TorrentError("le torrent est plus petit que le fichier catalogué")
    whole = summary["size"] <= item["size"] * 1.2 + 200 * 1024 * 1024
    # Un pack (saison complète…) est accepté s'il contient exactement ce fichier.
    pack = item["kind"] == "episode" and item["size"] in summary["lengths"]
    if not (whole or pack):
        raise torrentmeta.TorrentError("le torrent est bien plus gros que le fichier catalogué")

    existing = conn.execute(
        "SELECT id, info_hash FROM torrents WHERE info_hash=?", (summary["info_hash"],)
    ).fetchone()
    if existing:
        tid = existing["id"]
    else:
        other = conn.execute(
            "SELECT info_hash FROM torrents WHERE group_key=? ORDER BY id LIMIT 1",
            (item["group_key"],),
        ).fetchone()
        if other and not item["adopt_blocked"]:
            # Une autre version existe déjà pour cette release : on la garde comme
            # référence, pour ne pas couper l'essaim en deux.
            return {"status": "adopt", "info_hash": other["info_hash"]}
        cur = conn.execute(
            """INSERT INTO torrents(info_hash, info_raw, name, size, files, group_key,
                                    source_hash, created_by, created_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (summary["info_hash"], info_raw, summary["name"], summary["size"], summary["files"],
             item["group_key"], (source_hash or item["source_hash"] or None), user_id, int(time.time())),
        )
        tid = cur.lastrowid
    conn.execute("UPDATE items SET torrent_id=? WHERE id=?", (tid, item["id"]))
    conn.execute(
        "UPDATE items SET torrent_id=? WHERE torrent_id IS NULL AND adopt_blocked=0 AND group_key=?",
        (tid, item["group_key"]),
    )
    return {"status": "stored", "info_hash": summary["info_hash"]}


def agent_online(row) -> bool:
    return bool(row["agent_seen_at"] and time.time() - row["agent_seen_at"] < ONLINE)


def can_seed(row) -> bool:
    """Agent online, and its last report did not say qBittorrent was down."""
    if not agent_online(row):
        return False
    try:
        return json.loads(row["agent_status"] or "{}").get("services", {}).get("qbittorrent") is not False
    except (ValueError, AttributeError):
        return True


def online_ids(conn) -> set:
    """Members able to send a file right now. Anyone else must not count as a source: the
    tracker keeps a machine that lost power listed for an hour, so it is not enough on its own."""
    return {r["id"] for r in conn.execute(
        "SELECT id, agent_seen_at, agent_status FROM users WHERE banned=0 AND agent_token_hash IS NOT NULL") if can_seed(r)}


def release_of(conn, info_hash: str, kind: str, col: str, val: int):
    """A prepared release of this very title: what it covers and who can send it."""
    rows = conn.execute(
        f"SELECT i.user_id, i.season, i.episodes, i.release_name, t.id AS tid, t.name, t.files FROM items i "
        f"JOIN torrents t ON t.id=i.torrent_id JOIN users u ON u.id=i.user_id "
        f"WHERE u.banned=0 AND t.info_hash=? AND i.kind=? AND i.{col}=?", (info_hash, kind, val)).fetchall()
    if not rows:
        return None
    seasons = {}
    for r in rows:
        if r["season"] is not None:
            seasons.setdefault(r["season"], set()).update(json.loads(r["episodes"] or "[]"))
    return {"torrent_id": rows[0]["tid"], "name": rows[0]["name"] if (rows[0]["files"] or 1) > 1 else rows[0]["release_name"],
            "holders": {r["user_id"] for r in rows}, "episodes": {s: sorted(e) for s, e in seasons.items()}}


def holders(conn, torrent_id: int, exclude_user: int = None):
    now = int(time.time())
    rows = conn.execute(
        """SELECT DISTINCT u.id, u.username, u.agent_seen_at FROM items i
           JOIN users u ON u.id = i.user_id
           WHERE i.torrent_id=? AND u.banned=0 AND u.agent_token_hash IS NOT NULL""",
        (torrent_id,),
    ).fetchall()
    return [
        dict(r) for r in rows
        if r["id"] != exclude_user and r["agent_seen_at"] and now - r["agent_seen_at"] < AGENT_FRESH
    ]


def request_seed(conn, tracker, torrent_id: int, info_hash: str, requester_id: int) -> int:
    """Ask up to JOB_SEEDERS holders to start seeding. Returns jobs created."""
    now = int(time.time())
    seeding = tracker.seeding_users(info_hash) if tracker else set()
    online = online_ids(conn)
    seeding &= online
    created = 0
    candidates = sorted(holders(conn, torrent_id, exclude_user=requester_id),
                        key=lambda h: (h["id"] not in online, -(h["agent_seen_at"] or 0)))
    for h in candidates:
        if created >= JOB_SEEDERS:
            break
        if h["id"] in seeding:
            created += 1  # déjà en seed : compte comme une source
            continue
        recent = conn.execute(
            "SELECT 1 FROM jobs WHERE torrent_id=? AND user_id=? AND state IN ('queued','taken') "
            "AND created_at > ?", (torrent_id, h["id"], now - JOB_DEDUP),
        ).fetchone()
        if recent:
            created += 1
            continue
        conn.execute(
            "INSERT INTO jobs(torrent_id, user_id, requested_by, state, created_at, updated_at) "
            "VALUES(?,?,?,'queued',?,?)",
            (torrent_id, h["id"], requester_id, now, now),
        )
        created += 1
    return created
