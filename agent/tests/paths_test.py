"""Diagnostic d'accès aux fichiers : chaque erreur de montage, puis la correction tirée de docker inspect."""
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import paths  # noqa: E402

n = 0


def ok(cond, label, info=""):
    global n
    if not cond:
        print("ÉCHEC :", label, info)
        sys.exit(1)
    n += 1
    print("  ✓", label)


T = tempfile.mkdtemp(prefix="pathst")


def put(rel):
    p = f"{T}/{rel}"
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").write("x")
    return p


# Les chemins sont relatifs à un faux « / » : T joue le rôle de la racine du conteneur.
real = put("data/media/films/Dune (2021)/Dune.mkv")
R = f"{T}/data/media/films"
d = paths.diagnose("radarr", R, [real], [f"{T}/data"])
ok(d["code"] == "ok", "bon chemin")
ok(paths.diagnose("radarr", R, [f"{R}/parti/x.mkv", real], [])["code"] == "ok", "un film supprimé depuis ne fausse pas le verdict")
ok(paths.diagnose("radarr", R, [], [])["state"] == "empty", "dossier sans fichier : simple information")
ok(paths.diagnose("radarr", "D:\\Films", ["D:\\Films\\a.mkv"], [])["code"] == "windows", "chemin Windows reconnu")
d = paths.diagnose("radarr", "/nulle/part/films", ["/nulle/part/films/A/a.mkv"], [])
ok(d["code"] == "no_mount" and d["at"] == "/nulle", "aucun dossier branché", d)
os.makedirs(f"{T}/vide")
d = paths.diagnose("radarr", f"{T}/vide/media", [f"{T}/vide/media/A/a.mkv"], [f"{T}/vide"])
ok(d["code"] == "empty_mount" and d["at"] == f"{T}/vide", "dossier branché mais vide", d)
d = paths.diagnose("radarr", f"{T}/vide/media", [f"{T}/vide/media/A/a.mkv"], [])
ok(d["code"] == "no_mount", "un dossier vide de l'image (/media, /mnt) n'est pas pris pour un volume", d)
put("autre/photos/p.jpg"); put("autre/@eaDir/x")
d = paths.diagnose("radarr", f"{T}/autre/media/films", [f"{T}/autre/media/films/A/a.mkv"], [f"{T}/autre"])
ok(d["code"] == "wrong_folder" and d["seen"] == ["photos"] and d["missing"] == "media", "mauvais dossier : dit ce qu'il voit", d)
put("bis/films/Autre (1999)/z.mkv")
d = paths.diagnose("radarr", f"{T}/bis/films", [f"{T}/bis/films/A/a.mkv"], [f"{T}/bis"])
ok(d["code"] == "other_files", "bon nom de dossier mais mauvais disque", d)


def fixed(point, sample):
    """Applique la correction proposée et vérifie que le fichier tombe au bon endroit."""
    e = paths._elsewhere(sample, [point])
    ok(e is not None, f"fichier retrouvé sous {point[len(T):]}", e)
    host = point + e[1]                       # partie gauche corrigée
    ok(paths.under(sample, e[2]) and os.path.isfile(host + sample[len(e[2]):]), f"  la correction est exacte ({e[1] or '—'} → {e[2]})", e)


put("films/Dune (2021)/Dune.mkv")
fixed(f"{T}/films", "/data/media/films/Dune (2021)/Dune.mkv")
put("haut/data/media/films/Dune (2021)/Dune.mkv")
fixed(f"{T}/haut", "/data/media/films/Dune (2021)/Dune.mkv")
put("etage/nas/media/films/Dune (2021)/Dune.mkv")
fixed(f"{T}/etage", "/data/media/films/Dune (2021)/Dune.mkv")
put("etage2/sub/data/films/Dune (2021)/Dune.mkv")
fixed(f"{T}/etage2", "/data/films/Dune (2021)/Dune.mkv")
ok(paths._elsewhere("/x/films/Rien/Dune.mkv", [f"{T}/films"]) is None, "même nom de fichier dans un autre dossier : ignoré")
if os.geteuid():
    os.chmod(real, 0)
    ok(paths.diagnose("radarr", R, [real], [])["code"] == "denied", "problème de droits distingué")

mi = put("mountinfo")
open(mi, "w").write("1 0 0:1 / / rw - overlay o rw\n2 1 0:2 / /proc rw - proc p rw\n3 1 8:1 /c /config rw - ext4 d rw\n"
                    "4 1 8:1 /v /mes\\040films ro - ext4 d rw\n5 1 8:1 /h /etc/hosts rw - ext4 d rw\n")
ok(paths.mounts(mi) == ["/mes films"], "dossiers branchés lus, système et /config ignorés")


def line(name, image, *m):
    return "#potarr|/" + name + "|" + image + "".join(f"|{a}=>{b}" for a, b in m) + "|#fin\n"


ROOTS = [("radarr", "/data/media/films"), ("sonarr", "/data/media/series")]
D = ("/volume1/data", "/data")
base = line("radarr", "lscr.io/linuxserver/radarr", ("/volume1/docker/radarr", "/config"), D) + line("sonarr", "x/sonarr", D)
r = paths.solve("matt@nas:~$ " + paths.COMMAND + "\n" + base + line("qbittorrent", "x/qbittorrent", D), ROOTS)
ok(r["ok"] and r["lines"] == ["- /volume1/data:/data:ro"], "ligne exacte, même collée avec l'invite et la commande", r)
ok(r["qbit_found"] and not r["mappings"] and not r["qbit_unseen"], "qBittorrent au même chemin : rien à faire")
wrapped = base[:90] + "\r\n" + base[90:]
ok(paths.solve(wrapped, ROOTS)["lines"] == ["- /volume1/data:/data:ro"], "ligne coupée par le terminal recollée")
r = paths.solve(line("radarr", "r", ("/v/films", "/movies")) + line("sonarr", "s", ("/v/séries tv", "/tv")) +
                line("qbittorrent", "q", ("/v", "/downloads")), [("radarr", "/movies"), ("sonarr", "/tv")])
ok(r["lines"] == ["- /v/films:/movies:ro", '- "/v/séries tv:/tv:ro"'], "deux dossiers séparés, espaces entre guillemets", r)
ok(r["mappings"] == [{"from": "/movies", "to": "/downloads/films"}, {"from": "/tv", "to": "/downloads/séries tv"}], "correspondances qBittorrent déduites", r)
r = paths.solve(base + line("qb", "x/qbittorrent", ("/volume1/data", "/nas")), ROOTS)
ok(r["mappings"] == [{"from": "/data", "to": "/nas"}], "une seule correspondance pour un dossier commun", r)
r = paths.solve(base + line("qb", "x/qbittorrent", ("/volume1/data/torrents", "/data/torrents")), ROOTS)
ok(r["qbit_unseen"] == [x for _, x in ROOTS], "qBittorrent qui ne voit que ses téléchargements : signalé", r)
r = paths.solve(line("radarr", "r", ("/a", "/data")) + line("sonarr", "s", ("/b", "/data")), ROOTS)
ok(r["code"] == "conflict", "même chemin pour deux dossiers différents : signalé", r)
r = paths.solve(line("radarr-4k", "x/radarr", ("/uhd", "/uhd")) + line("radarr", "x/radarr", D) + line("sonarr", "s", D), ROOTS)
ok(r["lines"] == ["- /volume1/data:/data:ro"], "plusieurs Radarr : celui qui a ce dossier", r)
ok(paths.solve("bonjour", ROOTS)["code"] == "unreadable" and paths.solve(paths.COMMAND, ROOTS)["code"] == "unreadable", "texte quelconque ou commande seule refusés")
ok(paths.solve(line("qbittorrent", "q", D), ROOTS)["code"] == "no_container", "Radarr absent du résultat : signalé")
ok(paths.host_lines([("radarr", "/volume1/films"), ("sonarr", "/tv")]) == ["- /volume1/films:/volume1/films:ro"], "Radarr sans Docker : chemin de la machine")

# La commande elle-même, avec un faux docker et avec ou sans sudo.
fake = put("bin/docker")
open(fake, "w").write("#!/bin/sh\n[ \"$1\" = ps ] && { echo abc; echo def; exit; }\n[ \"$2\" = abc ] && [ \"$3\" = def ] || exit 1\n"
                      "printf '%s' '" + base + line("plex", "plex", D) + "'\n")
os.chmod(fake, 0o755)
for sudo in (False, True):
    if sudo:
        open(put("bin/sudo"), "w").write('#!/bin/sh\nexec "$@"\n'); os.chmod(f"{T}/bin/sudo", 0o755)
    for sh in ("sh", "bash", "zsh"):
        if shutil.which(sh):
            out = subprocess.run([sh, "-c", paths.COMMAND], capture_output=True, text=True, env={"PATH": f"{T}/bin:/usr/bin:/bin"}).stdout
            ok(out.count("#potarr") == 2 and "plex" not in out and paths.solve(out, ROOTS)["ok"], f"commande exécutable dans {sh}, sudo : {sudo}", out)
shutil.rmtree(T)
print(f"\n{n} vérifications passées")
