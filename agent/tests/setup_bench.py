"""Builds the test bench for Bobby's machine:

/tmp/pa/data/torrents/films/Arrival.2016...-GRP/   original tracker torrent (mkv + nfo), seeding in qBit
/tmp/pa/data/media/films/Arrival (2016)/Arrival (2016) - Bluray-1080p.mkv   hardlink, renamed by Radarr
/tmp/pa/data/media/films/Dune (2021)/Dune (2021) - WEBDL-2160p.mkv          torrent long gone from qBit
/tmp/pa/data/media/series/Severance/Season 01/Severance - S01E03.mkv        not in qBit
/tmp/pa/data/media/films-perso/...                                           root folder NOT shared
"""
import base64
import hashlib
import json
import os
import shutil
import sys

import libtorrent as lt

ROOT = "/tmp/pa"
D = f"{ROOT}/data"
shutil.rmtree(ROOT, ignore_errors=True)


def mk(path, mb):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(os.urandom(mb * 1024 * 1024))


# --- Arrival : téléchargé via un tracker privé, encore en seed
rel_a = "Arrival.2016.MULTi.1080p.BluRay.x264-GRP"
tdir = f"{D}/torrents/films/{rel_a}"
mk(f"{tdir}/{rel_a}.mkv", 24)
with open(f"{tdir}/{rel_a}.nfo", "w") as fh:
    fh.write("nfo du groupe\n")
lib_a = f"{D}/media/films/Arrival (2016)/Arrival (2016) - Bluray-1080p.mkv"
os.makedirs(os.path.dirname(lib_a))
os.link(f"{tdir}/{rel_a}.mkv", lib_a)  # import par lien physique, comme Radarr

fs = lt.file_storage()
lt.add_files(fs, tdir)
ct = lt.create_torrent(fs, 0)
ct.set_priv(True)
ct.add_tracker("http://127.0.0.1:9/announce")  # le « tracker privé » d'origine, mort ici
lt.set_piece_hashes(ct, os.path.dirname(tdir))
e = ct.generate()
e[b"info"][b"source"] = b"YGG"
orig = lt.bencode(e)
orig_hash = hashlib.sha1(lt.bencode(e[b"info"])).hexdigest()
with open(f"{ROOT}/arrival-origine.torrent", "wb") as fh:
    fh.write(orig)

# --- Dune : torrent d'origine supprimé de qBit depuis longtemps
rel_d = "Dune.2021.MULTi.2160p.WEB-DL.x265-GRP"
lib_d = f"{D}/media/films/Dune (2021)/Dune (2021) - WEBDL-2160p.mkv"
mk(lib_d, 18)

# --- Severance S01E03 : vient d'un pack de saison toujours en seed (E03 + E04),
#     importé par lien physique. L'historique Sonarr n'a pas le bon hash : seul
#     l'inode permet de retrouver le pack.
rel_p = "Severance.S01.1080p.WEB.x264-PACK"
pdir = f"{D}/torrents/series/{rel_p}"
mk(f"{pdir}/Severance.S01E03.1080p.WEB.x264-PACK.mkv", 9)
mk(f"{pdir}/Severance.S01E04.1080p.WEB.x264-PACK.mkv", 7)
lib_s = f"{D}/media/series/Severance/Season 01/Severance - S01E03 - Who Is Alive.mkv"
os.makedirs(os.path.dirname(lib_s))
os.link(f"{pdir}/Severance.S01E03.1080p.WEB.x264-PACK.mkv", lib_s)
fs = lt.file_storage()
lt.add_files(fs, pdir)
ct = lt.create_torrent(fs, 0)
ct.set_priv(True)
ct.add_tracker("http://127.0.0.1:9/announce")
lt.set_piece_hashes(ct, os.path.dirname(pdir))
with open(f"{ROOT}/severance-pack.torrent", "wb") as fh:
    fh.write(lt.bencode(ct.generate()))

# --- dossier non partagé
mk(f"{D}/media/films-perso/Vacances (2024)/Vacances (2024).mkv", 2)

radarr = {
    "api_key": "radarr-key",
    "roots": [f"{D}/media/films", f"{D}/media/films-perso"],
    "movies": [
        {"id": 1, "title": "Arrival", "year": 2016, "tmdbId": 329865, "imdbId": "tt2543164", "hasFile": True, "ratings": {"tmdb": {"votes": 9, "value": 7.6}, "rottenTomatoes": {"votes": 0, "value": 94, "type": "user"}},
         "rootFolderPath": f"{D}/media/films",
         "movieFile": {"id": 11, "path": lib_a, "size": os.path.getsize(lib_a), "sceneName": None,
                       "dateAdded": "2026-12-01T10:00:00Z",
                       "quality": {"quality": {"name": "Bluray-1080p", "resolution": 1080}},
                       "languages": [{"name": "French"}, {"name": "English"}]}},
        {"id": 2, "title": "Dune", "year": 2021, "tmdbId": 438631, "imdbId": "tt1160419", "hasFile": True,
         "rootFolderPath": f"{D}/media/films",
         "movieFile": {"id": 12, "path": lib_d, "size": os.path.getsize(lib_d), "sceneName": rel_d,
                       "dateAdded": "2026-11-01T10:00:00Z",
                       "quality": {"quality": {"name": "WEBDL-2160p", "resolution": 2160}},
                       "languages": [{"name": "French"}]}},
        {"id": 3, "title": "Vacances", "year": 2024, "tmdbId": 1, "hasFile": True,
         "rootFolderPath": f"{D}/media/films-perso",
         "movieFile": {"id": 13, "path": f"{D}/media/films-perso/Vacances (2024)/Vacances (2024).mkv", "size": 2097152,
                       "quality": {"quality": {"name": "Unknown"}}}},
    ],
    "history": [
        {"eventType": "downloadFolderImported", "movieId": 1, "sourceTitle": rel_a,
         "downloadId": orig_hash.upper(), "data": {"importedPath": lib_a, "droppedPath": f"{tdir}/{rel_a}.mkv"}},
        {"eventType": "grabbed", "movieId": 2, "sourceTitle": "NE PAS UTILISER", "downloadId": "F" * 40, "data": {}},
        {"eventType": "downloadFolderImported", "movieId": 2, "sourceTitle": rel_d,
         "downloadId": "AB" * 20, "data": {"importedPath": lib_d}},
    ],
    "series": [], "episodes": [], "episodefiles": [],
}
sonarr = {
    "api_key": "sonarr-key",
    "roots": [f"{D}/media/series"],
    "movies": [],
    "series": [{"id": 7, "title": "Severance", "titleSlug": "severance", "year": 2022, "tvdbId": 371980, "tmdbId": 95396,
                "rootFolderPath": f"{D}/media/series", "statistics": {"episodeFileCount": 1}}],
    "episodes": [{"id": 70, "seriesId": 7, "episodeNumber": 3, "seasonNumber": 1, "episodeFileId": 700}],
    "episodefiles": [{"id": 700, "seriesId": 7, "seasonNumber": 1, "path": lib_s, "size": os.path.getsize(lib_s),
                      "sceneName": None, "dateAdded": "2026-12-10T10:00:00Z",
                      "quality": {"quality": {"name": "WEBDL-1080p", "resolution": 1080}},
                      "languages": [{"name": "English"}]}],
    "history": [
        {"eventType": "downloadFolderImported", "episodeId": 70, "sourceTitle": "Severance.S01.1080p.WEB.x264-PACK",
         "downloadId": "CD" * 20,
         "data": {"importedPath": lib_s, "droppedPath": "/x/Severance.S01.1080p.WEB.x264-PACK/Severance.S01E03.1080p.WEB.x264-PACK.mkv"}},
    ],
}
for name, d in (("radarr", radarr), ("sonarr", sonarr)):
    with open(f"{ROOT}/{name}.json", "w") as fh:
        json.dump(d, fh, indent=1)

# --- profil qBittorrent de Bobby, mot de passe PBKDF2 comme le fait qBit
salt = os.urandom(16)
dk = hashlib.pbkdf2_hmac("sha512", b"qbit-pass-bob", salt, 100000, 64)
pw = f"@ByteArray({base64.b64encode(salt).decode()}:{base64.b64encode(dk).decode()})"
conf = f"""[LegalNotice]
Accepted=true

[BitTorrent]
Session\\Port=6881
Session\\Interface=lo
Session\\InterfaceName=lo
Session\\DHTEnabled=false
Session\\LSDEnabled=false
Session\\PeXEnabled=false
Session\\DefaultSavePath={D}/torrents
Session\\GlobalMaxRatio=1
Session\\ShareLimitAction=RemoveWithContent

[Preferences]
WebUI\\Port=8181
WebUI\\Username=admin
WebUI\\Password_PBKDF2="{pw}"
WebUI\\LocalHostAuth=true
WebUI\\HostHeaderValidation=false
Connection\\UPnP=false
"""
os.makedirs(f"{ROOT}/qbt/qBittorrent/config", exist_ok=True)
with open(f"{ROOT}/qbt/qBittorrent/config/qBittorrent.conf", "w") as fh:
    fh.write(conf)
lookup = {
    "movies": {"603": {"title": "The Matrix", "year": 1999, "tmdbId": 603, "titleSlug": "the-matrix-603", "images": []},
               "949": {"title": "Heat", "year": 1995, "tmdbId": 949, "images": []},
               "329865": {"id": 1, "title": "Arrival", "tmdbId": 329865, "hasFile": True},
               "438631": {"id": 2, "title": "Dune", "tmdbId": 438631, "hasFile": False}},
    "series": {"95396": {"title": "Severance", "tvdbId": 371980, "seasons": [{"seasonNumber": 1, "monitored": False}, {"seasonNumber": 2, "monitored": False}]},
               "81189": {"title": "Breaking Bad", "tvdbId": 81189,
                         "seasons": [{"seasonNumber": n, "monitored": True} for n in range(0, 6)]}},
}
for d in (radarr, sonarr):
    d["lookup"] = lookup
    d["profiles"] = [{"id": 4, "name": "HD-1080p"}, {"id": 7, "name": "Ultra-HD"}]
for name, d in (("radarr", radarr), ("sonarr", sonarr)):
    with open(f"{ROOT}/{name}.json", "w") as fh:
        json.dump(d, fh, indent=1)
bench = {"orig_hash": orig_hash, "lib_a": lib_a, "lib_d": lib_d, "lib_s": lib_s, "pack_dir": pdir, "pack_name": rel_p}
with open(f"{ROOT}/bench.json", "w") as fh:
    json.dump(bench, fh)
print(json.dumps(bench))
