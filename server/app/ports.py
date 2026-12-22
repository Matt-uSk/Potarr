"""Peut-on joindre le qBittorrent de chaque membre depuis Internet ?

L'agent n'est jamais contacté : il donne le port d'écoute de qBittorrent, le serveur tente une
connexion vers l'IP publique d'où il appelle (ou celle vue par le tracker, si qBittorrent passe par
un VPN). Un membre du réseau du serveur ne peut pas être testé d'ici : l'agent d'un pote s'en charge.
"""
import ipaddress
import secrets
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

RECHECK = {"open": 6 * 3600, "closed": 600, "unknown": 600}
CONFIRM = 60            # un premier échec est vérifié une minute plus tard avant d'être annoncé
ANNOUNCE_FRESH = 3600
PROBE_TTL = 120
TESTER_FRESH = 180


def public(ip):
    try:
        a = ipaddress.ip_address(ip or "")
    except ValueError:
        return False
    a = getattr(a, "ipv4_mapped", None) or a
    return a.is_global and not a.is_multicast


def reach(ip, port, timeout=5):
    """True, False, or None if this machine cannot even try (no IPv6 route…)."""
    for attempt in range(2):
        try:
            socket.create_connection((ip, port), timeout=timeout).close()
            return True
        except (TimeoutError, ConnectionError):
            pass
        except OSError as exc:
            if getattr(exc, "errno", None) in (101, 97, 99):  # pas de route, famille ou adresse indisponible
                return None
        if attempt == 0:
            time.sleep(1)
    return False


class Ports:
    def __init__(self, wan_ip, background=True):
        self.lock = threading.RLock()
        self.wan_ip = wan_ip
        self.info, self.announced, self.testers, self.probes = {}, {}, {}, {}
        self.pool = ThreadPoolExecutor(4, thread_name_prefix="ports") if background else None

    # ------------------------------------------------------------ ce qu'on apprend
    def announce(self, uid, ip, port):
        if ":" in ip and not ip.startswith("::ffff:"):
            return  # double pile : l'IPv4 seule, sinon la cible changerait à chaque annonce
        with self.lock:
            self.announced[uid] = (ip, port, time.time())

    def forget(self, uid):
        with self.lock:
            for d in (self.info, self.announced, self.testers):
                d.pop(uid, None)

    def again(self, uid):
        """Oublie la date du dernier test : l'agent en déclenchera un à son prochain contact."""
        with self.lock:
            if uid in self.info:
                self.info[uid].update(at=0, fails=0, busy=0, state="unknown", reason="testing")

    def _targets(self, uid, ip, port):
        """[(ip, port)] à essayer ; un seul qui répond suffit."""
        out, wan = [], self.wan_ip()
        seen = self.announced.get(uid)
        if seen and time.time() - seen[2] < ANNOUNCE_FRESH:
            out.append((seen[0], seen[1]))
        if port:
            out.append((ip, port))
        near = [(wan, p) for i, p in out if (not public(i) or i == wan)]
        far = [(i, p) for i, p in out if public(i) and i != wan]
        return list(dict.fromkeys(far)), list(dict.fromkeys(near))

    def heartbeat(self, uid, ip, port, qbit_ok, can_probe=False, proxied=False):
        """Appelé à chaque contact de l'agent ; lance un test s'il est temps."""
        now = time.time()
        with self.lock:
            if can_probe and public(ip) and ip != self.wan_ip() and not proxied:
                self.testers[uid] = (ip, now)
            old = self.info.get(uid) or {}
            if not port:
                self.info[uid] = {"state": "unknown", "reason": "no_port", "port": None, "at": now, "fails": 0}
                return
            if not qbit_ok:
                return  # qBittorrent éteint : l'état du port ne veut rien dire, on garde le dernier
            if proxied:
                self.info[uid] = {"state": "unknown", "reason": "proxy", "port": port, "at": now, "fails": 0}
                return
            far, near = self._targets(uid, ip, port)
            target = (tuple(far), tuple(near))
            same = old.get("target") == target
            if old.get("busy") and now - old["busy"] < PROBE_TTL + 60 and same:
                return
            wait = CONFIRM - 5 if old.get("fails") == 1 else RECHECK.get(old.get("state"), 0)
            if same and now - (old.get("at") or 0) < wait:
                return
            if near and not far and not self.wan_ip():
                self.info[uid] = {"state": "unknown", "reason": "no_wan", "port": port, "at": now, "fails": 0, "target": target}
                return
            info = {"state": old.get("state", "unknown") if same else "unknown", "reason": old.get("reason", "testing") if same else "testing",
                    "port": (far or near)[0][1], "at": old.get("at") if same else None,
                    "fails": old.get("fails", 0) if same else 0, "target": target, "busy": now}
            self.info[uid] = info
        if far:
            job = lambda: self._direct(uid, target)  # noqa: E731
            self.pool.submit(job) if self.pool else job()
        else:
            self._ask(uid, target)

    def _direct(self, uid, target):
        # Un échec en IPv6 ne dit rien de l'IPv4, que les potes utilisent le plus souvent.
        res = [None if (got := reach(ip, port)) is False and ":" in ip else got for ip, port in target[0]]
        self._done(uid, target, True if True in res else False if False in res else None, "no_route")

    # ------------------------------------------------------------ test par l'agent d'un pote
    def _ask(self, uid, target):
        now = time.time()
        with self.lock:
            friends = [u for u, (_, at) in self.testers.items() if u != uid and now - at < TESTER_FRESH]
            if not friends:
                return self._done(uid, target, None, "no_friend")
            ip, port = target[1][0]
            self.probes[secrets.token_hex(8)] = {"uid": uid, "target": target, "tester": secrets.choice(friends),
                                                "ip": ip, "port": port, "at": now, "sent": False}
        return None

    def for_tester(self, uid):
        """Tests confiés à l'agent de ce membre."""
        now, out = time.time(), []
        with self.lock:
            for pid, p in list(self.probes.items()):
                if now - p["at"] > PROBE_TTL:
                    del self.probes[pid]
                elif p["tester"] == uid and not p["sent"] and len(out) < 3:
                    p["sent"] = True
                    out.append({"id": pid, "ip": p["ip"], "port": p["port"]})
        return out

    def probe_result(self, uid, pid, ok):
        with self.lock:
            p = self.probes.get(pid)
            if not p or p["tester"] != uid:
                return False
            del self.probes[pid]
            self._done(p["uid"], p["target"], ok, "no_friend")
            return True

    def _done(self, uid, target, ok, why):
        with self.lock:
            info = self.info.get(uid)
            if not info or info.get("target") != target:
                return  # l'adresse ou le port a changé entre-temps
            info["busy"], info["at"] = 0, time.time()
            if ok is None:
                info.update(state="unknown", reason=why, fails=0)
            elif ok:
                info.update(state="open", reason="", fails=0)
            else:
                info["fails"] += 1
                if info["fails"] >= 2:
                    info.update(state="closed", reason="")
                elif info["state"] != "open":
                    info.update(state="unknown", reason="testing")

    def view(self, uid):
        """Ce que l'interface affiche : jamais l'adresse testée."""
        with self.lock:
            i = self.info.get(uid)
            if not i:
                return {"state": "unknown", "reason": "waiting", "port": None, "at": None}
            return {"state": i["state"], "reason": i["reason"], "port": i["port"], "at": int(i["at"]) if i["at"] else None}
