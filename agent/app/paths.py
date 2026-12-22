"""L'agent voit-il les fichiers de Radarr et Sonarr ? Sinon, pourquoi, et quelle ligne corriger.

Un conteneur ne peut pas se donner accès à un dossier : on cherche donc la cause exacte et on écrit
la correction à recopier. `docker_mounts` lit la sortie de COMMAND, collée par la personne.
"""
import os
import re
import threading
import time

from . import arr

COMMAND = (
    "S=$(command -v sudo); $S docker inspect $($S docker ps -q) --format "
    "'#potarr|{{.Name}}|{{.Config.Image}}{{range .Mounts}}|{{.Source}}=>{{.Destination}}{{end}}|#fin' "
    "| grep -iE 'radarr|sonarr|qbit'"
)
SYSTEM = ("/proc", "/sys", "/dev", "/etc", "/run", "/config")
HOST_ROOT = re.compile(r"^/(volume\w+|mnt|srv|home|share|storage)/")
CACHE_SECONDS = 600
_cache = {}
_lock = threading.Lock()


def under(path, base):
    base = base.rstrip("/")
    return path == base or path.startswith(base + "/")


def join(base, rest):
    return (base.rstrip("/") + "/" + rest.strip("/")).rstrip("/") or "/"


def mounts(source="/proc/self/mountinfo"):
    """Dossiers branchés dans ce conteneur, hors système et hors /config."""
    out = set()
    try:
        with open(source, encoding="utf-8", errors="surrogateescape") as fh:
            for line in fh:
                p = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), line.split()[4])
                if p != "/" and not any(under(p, s) for s in SYSTEM):
                    out.add(p)
    except (OSError, IndexError):
        pass
    return sorted(out)


def _names(path, limit=6):
    """Quelques sous-dossiers visibles, ou None si on n'a pas le droit de regarder."""
    try:
        names = sorted(n for n in os.listdir(path) if not n.startswith((".", "@", "#")))
    except OSError:
        return None
    return names[:limit]


def _readable(path):
    try:
        with open(path, "rb") as fh:
            fh.read(4096)
        return "ok"
    except PermissionError:
        return "denied"
    except OSError:
        return "missing"


def _elsewhere(sample, points):
    """Le même fichier sous un autre dossier branché : (dossier, sous-dossier en trop, chemin attendu)."""
    parts = [p for p in sample.split("/") if p]
    for point in points:
        bases = [point] + [join(point, n) for n in (_names(point, 60) or [])]
        for base in bases:
            # Au moins « dossier du film/fichier », pour ne pas confondre deux fichiers de même nom.
            for i in range(len(parts) - 1):
                if os.path.isfile(join(base, "/".join(parts[i:]))):
                    extra = base[len(point):]
                    if i == 0:  # tout le chemin est là : il manque un étage à gauche
                        return point, extra + "/" + parts[0], "/" + parts[0]
                    return point, extra, "/" + "/".join(parts[:i])
    return None


def diagnose(service, root, samples, points=None):
    """Verdict pour un dossier, d'après quelques fichiers que Radarr ou Sonarr y connaît."""
    res = {"service": service, "root": root, "state": "ok", "code": "ok"}
    if not root.startswith("/"):
        return dict(res, state="error", code="windows")
    if not samples:
        return dict(res, state="empty", code="no_files")
    states = [_readable(s) for s in samples]
    if "ok" in states:
        return res
    res["state"] = "error"
    if "denied" in states:
        return dict(res, code="denied")
    points = mounts() if points is None else points
    found = _elsewhere(samples[0], points)
    if found:
        return dict(res, code="elsewhere", mount=found[0], add=found[1], want=found[2])
    at, rest = "/", [p for p in root.split("/") if p]
    top = "/" + rest[0]
    while rest and os.path.isdir(join(at, rest[0])):
        at = join(at, rest.pop(0))
    seen = _names(at)
    covered = any(under(root, p) for p in points)
    if not covered and (at == "/" or not seen):
        return dict(res, code="no_mount", at=top)
    if seen is None:
        return dict(res, code="denied")
    if not seen:
        return dict(res, code="empty_mount", at=at)
    if rest:
        return dict(res, code="wrong_folder", at=at, seen=seen, missing=rest[0])
    return dict(res, code="other_files", at=at, seen=seen)


def _samples(service, svc, roots):
    """Gardé quelques minutes : l'assistant revérifie sans arrêt et une bibliothèque peut être grosse."""
    key = (service, svc.get("url"), svc.get("api_key"), tuple(roots))
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
    client = arr.ArrClient(svc.get("url"), svc.get("api_key"), timeout=30)
    found = arr.sample_files(service, client, roots)
    with _lock:
        _cache.clear() if len(_cache) > 20 else None
        _cache[key] = (time.time(), found)
    return found


def check(cfg):
    """Tous les dossiers partagés de `cfg` ({"radarr": {...}, "sonarr": {...}})."""
    results = []
    for service in ("radarr", "sonarr"):
        svc = cfg.get(service) or {}
        if not svc.get("enabled"):
            continue
        roots = [r.rstrip("/") or "/" for r in svc.get("root_folders") or []]
        try:
            samples = _samples(service, svc, roots)
        except arr.ArrError as exc:
            results.append({"service": service, "root": "", "state": "error", "code": "arr", "error": str(exc)})
            continue
        results += [diagnose(service, r, samples.get(r) or []) for r in roots]
    return results


# ------------------------------------------------------------ correction
def docker_mounts(text):
    """[{name, image, mounts: [(source, destination)]}] ; tolère les retours à la ligne du terminal."""
    out = []
    for block in re.findall(r"#potarr\|(.*?)\|#fin", text or "", re.S):
        fields = re.sub(r"[\r\n]+", "", block).split("|")
        if "{{" in block or len(fields) < 2:  # la commande elle-même, collée avec son résultat
            continue
        pairs = [tuple(f.split("=>", 1)) for f in fields[2:] if "=>" in f]
        out.append({"name": fields[0].lstrip("/"), "image": fields[1],
                    "mounts": [(a, b.rstrip("/") or "/") for a, b in pairs if a.startswith("/")]})
    return out


def _pick(containers, word, covers=None):
    """Conteneurs de cette application, le nom exact d'abord."""
    hits = [c for c in containers if word in c["name"].lower() or word in c["image"].lower()]
    if covers:
        hits = [c for c in hits if any(under(covers, d) for _, d in c["mounts"])]
    return sorted(hits, key=lambda c: (c["name"].lower() != word, word not in c["image"].lower()))


def _longest(pairs, path, side):
    hits = [p for p in pairs if under(path, p[side])]
    return max(hits, key=lambda p: len(p[side])) if hits else None


def solve(text, roots):
    """Lignes « volumes » exactes et correspondances qBittorrent. roots : [(service, dossier)]."""
    containers = docker_mounts(text)
    if not containers:
        return {"ok": False, "code": "unreadable"}
    lines, mappings, unseen, unknown = {}, [], [], []
    qbits = _pick(containers, "qbit")
    for service, root in roots:
        hits = _pick(containers, service, root)
        if not hits:
            unknown.append({"service": service, "root": root, "container": bool(_pick(containers, service))})
            continue
        src, dst = _longest(hits[0]["mounts"], root, 1)
        if lines.setdefault(dst, src) != src:
            return {"ok": False, "code": "conflict", "at": dst, "a": lines[dst], "b": src}
        if not qbits:
            continue
        host = join(src, root[len(dst.rstrip("/")):])
        q = _longest(qbits[0]["mounts"], host, 0)
        if not q:
            unseen.append(root)
            continue
        seen_as = join(q[1], host[len(q[0].rstrip("/")):])
        if seen_as != root:
            # Règle la plus large possible : le dossier branché s'il l'est aussi chez qBittorrent.
            whole = under(src, q[0])
            m = {"from": dst if whole else root,
                 "to": join(q[1], src[len(q[0].rstrip("/")):]) if whole else seen_as}
            if m not in mappings:
                mappings.append(m)
    if not lines:
        return {"ok": False, "code": "no_container", "unknown": unknown}
    return {"ok": True, "lines": [f"- {volume(s, d)}" for d, s in sorted(lines.items())], "mappings": mappings,
            "qbit_unseen": unseen, "qbit_found": bool(qbits), "unknown": unknown}


def volume(src, dst):
    text = f"{src}:{dst}:ro"
    return f'"{text}"' if re.search(r"\s#|: |[\"'{}\[\]&*!|>%@`]", text) or " " in text else text


def host_lines(roots):
    """Radarr installé sans Docker : ses chemins sont déjà ceux de la machine."""
    paths = sorted({r for _, r in roots if HOST_ROOT.match(r)})
    return [f"- {volume(p, p)}" for p in paths]
