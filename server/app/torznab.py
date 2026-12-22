"""Torznab indexer: one feed for Radarr, Sonarr and Prowlarr covering every
member's catalogue. Each member authenticates with their own key."""
import json
import re
import time
from email.utils import format_datetime
from datetime import datetime, timezone
from urllib.parse import quote
from xml.sax.saxutils import escape, quoteattr

from flask import Blueprint, Response, current_app, request

from . import core, db, torrentmeta

SINGLE_EP = re.compile(r"S\d{1,3}E\d{1,4}", re.I)  # nom d'un torrent d'un seul épisode
bp = Blueprint("torznab", __name__, url_prefix="/torznab")

CAPS = """<?xml version="1.0" encoding="UTF-8"?>
<caps>
  <server title="potarr"/>
  <limits max="500" default="100"/>
  <searching>
    <search available="yes" supportedParams="q"/>
    <tv-search available="yes" supportedParams="q,season,ep,tvdbid,imdbid,tmdbid"/>
    <movie-search available="yes" supportedParams="q,imdbid,tmdbid"/>
  </searching>
  <categories>
    <category id="2000" name="Movies">
      <subcat id="2010" name="Movies/Foreign"/><subcat id="2030" name="Movies/SD"/>
      <subcat id="2040" name="Movies/HD"/><subcat id="2045" name="Movies/UHD"/>
      <subcat id="2050" name="Movies/BluRay"/><subcat id="2060" name="Movies/3D"/>
    </category>
    <category id="5000" name="TV">
      <subcat id="5030" name="TV/SD"/><subcat id="5040" name="TV/HD"/><subcat id="5045" name="TV/UHD"/>
    </category>
  </categories>
</caps>
"""


def _xml(body, status=200):
    return Response(body, status=status, mimetype="application/xml")


def _error(code, desc, status):
    return _xml(f'<?xml version="1.0" encoding="UTF-8"?><error code="{code}" description={quoteattr(desc)}/>',
                status)


def _user():
    key = request.args.get("apikey") or request.headers.get("X-Api-Key", "")
    if not key:
        return None, "Clé API absente"
    row = db.get().execute("SELECT * FROM users WHERE torznab_key=?", (key,)).fetchone()
    if not row:
        return None, "Clé API invalide"
    if row["banned"]:
        return None, "Compte suspendu"
    return row, None


def _category(kind, resolution):
    if kind == "episode":
        return ["5000", "5045" if (resolution or 0) >= 2160 else "5040" if (resolution or 0) >= 720 else "5030"]
    return ["2000", "2045" if (resolution or 0) >= 2160 else "2040" if (resolution or 0) >= 720 else "2030"]


def _pubdate(added):
    try:
        dt = datetime.fromisoformat((added or "").replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    except ValueError:
        dt = datetime.now(timezone.utc)
    return format_datetime(dt)


@bp.route("", methods=["GET"], strict_slashes=False)
@bp.route("/api", methods=["GET"], strict_slashes=False)
def api():
    mode = request.args.get("t", "caps")
    if mode == "caps":
        return _xml(CAPS)
    user, why = _user()
    if not user:
        return _error(100, why, 401)
    if mode not in ("search", "tvsearch", "movie"):
        return _error(202, "Mode non supporté", 400)

    conn = db.get()
    where = ["i.torrent_id IS NOT NULL", "u.banned=0", "i.user_id != :me"]
    p = {"me": user["id"]}
    if mode == "movie":
        where.append("i.kind='movie'")
    elif mode == "tvsearch":
        where.append("i.kind='episode'")

    cats = {c.strip() for c in (request.args.get("cat") or "").split(",") if c.strip()}
    if cats:
        want_movie = any(c.startswith("2") for c in cats)
        want_tv = any(c.startswith("5") for c in cats)
        if want_movie and not want_tv:
            where.append("i.kind='movie'")
        elif want_tv and not want_movie:
            where.append("i.kind='episode'")

    for arg, col in (("tmdbid", "tmdb_id"), ("tvdbid", "tvdb_id")):
        v = request.args.get(arg)
        if v:
            try:
                p[arg] = int(v)
            except ValueError:
                return _xml(_rss([]))
            where.append(f"i.{col}=:{arg}")
    if request.args.get("imdbid"):
        p["imdb"] = "tt" + request.args["imdbid"].lower().lstrip("t")
        where.append("lower(i.imdb_id)=:imdb")
    if request.args.get("season") not in (None, ""):
        try:
            p["season"] = int(request.args["season"])
        except ValueError:
            return _xml(_rss([]))
        where.append("i.season=:season")

    q = (request.args.get("q") or "").strip().lower()
    for n, word in enumerate(q.split()[:8]):
        p[f"w{n}"] = f"%{word}%"
        where.append(f"(lower(i.title) LIKE :w{n} OR lower(i.release_name) LIKE :w{n})")

    try:
        limit = min(500, max(1, int(request.args.get("limit") or 100)))
        offset = max(0, int(request.args.get("offset") or 0))
    except ValueError:
        limit, offset = 100, 0
    rows = conn.execute(
        f"""SELECT t.id AS tid, t.info_hash, t.size AS tsize, t.name AS tname, t.files AS tfiles,
                   MIN(i.release_name) AS release_name, GROUP_CONCAT(i.episodes, '|') AS all_eps,
                   i.kind, MAX(i.title) AS title, MAX(i.year) AS year, MAX(i.tmdb_id) AS tmdb_id,
                   MAX(i.tvdb_id) AS tvdb_id, MAX(i.imdb_id) AS imdb_id, MAX(i.season) AS season,
                   MAX(i.episodes) AS episodes, MAX(i.resolution) AS resolution,
                   MAX(i.languages) AS languages, MIN(i.added_at) AS added_at,
                   GROUP_CONCAT(DISTINCT i.user_id) AS holders
            FROM items i JOIN users u ON u.id=i.user_id JOIN torrents t ON t.id=i.torrent_id
            WHERE {' AND '.join(where)}
            GROUP BY t.id ORDER BY MIN(i.added_at) DESC LIMIT :limit OFFSET :offset""",
        {**p, "limit": limit, "offset": offset},
    ).fetchall()

    rows = [dict(r) for r in rows]
    # Les numéros d'épisode sont des listes JSON : on les réunit par torrent (un pack en couvre plusieurs).
    for r in rows:
        eps = set()
        for part in (r.get("all_eps") or "").split("|"):
            try:
                eps.update(json.loads(part or "[]"))
            except ValueError:
                pass
        r["eps"] = sorted(eps)
        # Pack de saison : on publie le nom du pack d'origine, c'est ce que Sonarr et cross-seed attendent.
        r["pack"] = r["kind"] == "episode" and (len(eps) > 1 or ((r["tfiles"] or 1) > 1 and not SINGLE_EP.search(r["tname"] or "")))
        r["display"] = r["tname"] if r["pack"] else r["release_name"]
    if request.args.get("ep") not in (None, ""):
        try:
            ep = int(request.args["ep"])
            rows = [r for r in rows if ep in r["eps"]]
        except ValueError:
            rows = []

    # Recherche par identifiant (Radarr/Sonarr cherchent un titre précis) : les potes qui l'ont
    # mais ne l'ont pas encore préparé le passent en tête de leur file.
    for col, arg in (("tmdb_id", "tmdbid"), ("tvdb_id", "tvdbid")):
        if request.args.get(arg, "").isdigit():
            sql = f"UPDATE items SET priority_at=? WHERE {col}=? AND torrent_id IS NULL AND user_id<>?"
            params = [int(time.time()), int(request.args[arg]), user["id"]]
            if "season" in p:
                sql += " AND season=?"
                params.append(p["season"])
            conn.execute(sql, params)

    # Un membre qui a déjà la release n'a pas à la voir proposée.
    mine = {r["torrent_id"] for r in conn.execute(
        "SELECT DISTINCT torrent_id FROM items WHERE user_id=? AND torrent_id IS NOT NULL", (user["id"],))}
    rows = [r for r in rows if r["tid"] not in mine]
    return _xml(_rss(rows, user))


def _rss(rows, user=None):
    swarms = current_app.swarms
    public = (db.setting(db.get(), "public_url") or request.host_url).rstrip("/")
    out = []
    online = core.online_ids(db.get()) - {user["id"]} if rows else set()
    for r in rows:
        # Seulement les membres joignables : avec 0 source, Radarr/Sonarr prennent une autre release
        # au lieu de rester bloqués à 0 % sur un agent éteint.
        _, leechers = swarms.counts(r["info_hash"])
        seeders = len(online & ({int(x) for x in r["holders"].split(",")} | swarms.seeding_users(r["info_hash"])))
        link = f"{public}/torznab/download/{r['info_hash']}?apikey={quote(user['torznab_key'])}"
        attrs = [("category", c) for c in _category(r["kind"], r["resolution"])]
        attrs += [("seeders", seeders), ("peers", seeders + leechers), ("leechers", leechers),
                  ("infohash", r["info_hash"]), ("size", r["tsize"]),
                  ("downloadvolumefactor", 0), ("uploadvolumefactor", 1)]
        if r["tmdb_id"]:
            attrs.append(("tmdbid", r["tmdb_id"]))
        if r["tvdb_id"]:
            attrs.append(("tvdbid", r["tvdb_id"]))
        if r["imdb_id"]:
            attrs.append(("imdbid", str(r["imdb_id"]).lower().lstrip("t")))
        if r["kind"] == "episode" and r["season"] is not None:
            attrs.append(("season", r["season"]))
            eps = r.get("eps") if "eps" in r else json.loads(r["episodes"] or "[]")
            if len(eps) == 1 and not r.get("pack"):
                attrs.append(("episode", eps[0]))
        out.append(
            "    <item>\n"
            f"      <title>{escape(r.get('display') or r['release_name'])}</title>\n"
            f"      <guid isPermaLink=\"false\">{r['info_hash']}</guid>\n"
            f"      <pubDate>{_pubdate(r['added_at'])}</pubDate>\n"
            f"      <size>{r['tsize']}</size>\n"
            f"      <link>{escape(link)}</link>\n"
            f"      <enclosure url={quoteattr(link)} length=\"{r['tsize']}\" type=\"application/x-bittorrent\"/>\n"
            + "".join(f"      <torznab:attr name=\"{k}\" value={quoteattr(str(v))}/>\n" for k, v in attrs)
            + "    </item>"
        )
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<rss version="2.0" xmlns:torznab="http://torznab.com/schemas/2015/feed">\n'
            "  <channel>\n    <title>potarr</title>\n"
            + "\n".join(out) + "\n  </channel>\n</rss>\n")


@bp.get("/download/<info_hash>")
def download(info_hash):
    user, why = _user()
    if not user:
        return _error(100, why, 401)
    conn = db.get()
    t = conn.execute("SELECT * FROM torrents WHERE info_hash=?", ((info_hash or "").lower(),)).fetchone()
    if not t:
        return _error(300, "Torrent inconnu", 404)
    public = (db.setting(conn, "public_url") or request.host_url).rstrip("/")
    announce = f"{public}/announce?passkey={user['passkey']}"
    data = torrentmeta.build_torrent(t["info_raw"], announce, comment="potarr")
    core.request_seed(conn, current_app.swarms, t["id"], t["info_hash"], user["id"])
    resp = Response(data, mimetype="application/x-bittorrent")
    safe = "".join(c if c.isascii() and (c.isalnum() or c in "._-") else "_" for c in t["name"])[:150] or t["info_hash"]
    resp.headers["Content-Disposition"] = f'attachment; filename="{safe}.torrent"'
    return resp
