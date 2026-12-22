"""Is a newer potarr release out? Asks GitHub at most every 6 hours, only when someone opens the interface.

The same file is used by the server and the agent. UPDATE_CHECK=0 turns it off.
"""
import calendar
import os
import re
import threading
import time

import requests

API = os.environ.get("UPDATE_URL", "https://api.github.com/repos/Matt-uSk/potarr/releases/latest")
EVERY, RETRY = 6 * 3600, 15 * 60
IMAGES_DELAY = 20 * 60  # la release sort avant les images Docker : on n'annonce rien trop tôt
_lock = threading.Lock()
_state = {"seen": None, "since": 0.0, "next": 0.0}


def parse(version):
    m = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", str(version or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def _refresh():
    with _lock:
        now = time.time()
        if now < _state["next"]:
            return
        _state["next"] = now + RETRY
        try:
            r = requests.get(API, timeout=5, headers={"Accept": "application/vnd.github+json", "User-Agent": "potarr"})
            r.raise_for_status()
            d = r.json()
            seen = parse(d["tag_name"])
            since = calendar.timegm(time.strptime(d["published_at"], "%Y-%m-%dT%H:%M:%SZ"))
            if seen:
                _state.update(seen=seen, since=since)
                if now - since >= IMAGES_DELAY:
                    _state["next"] = now + EVERY
        except (requests.RequestException, ValueError, KeyError, TypeError):
            pass  # hors ligne ou GitHub en panne : on garde ce qu'on savait


def check(*versions):
    """For each version: the newer one available ("0.3.8"), "" if up to date, None if unknown."""
    if os.environ.get("UPDATE_CHECK", "1") == "0":
        return [None] * len(versions)
    _refresh()
    seen, out = _state["seen"], []
    for v in map(parse, versions):
        if not seen or not v:
            out.append(None)
        elif v >= seen:
            out.append("")
        else:
            out.append(".".join(map(str, seen)) if time.time() - _state["since"] >= IMAGES_DELAY else None)
    return out
