"""qBittorrent WebUI client, compatible 4.5+ and 5.x.

5.x renamed pause/resume to stop/start and the add parameter `paused` to
`stopped`; both spellings are sent. Auth: API key (Bearer, 5.2+) or
username/password (cookie).
"""
import time

import requests


class QbitError(Exception):
    pass


def _network_error(exc):
    if isinstance(exc, requests.exceptions.ReadTimeout):
        return QbitError("qBittorrent est joignable mais ne répond pas à temps (trop occupé ?)")
    if isinstance(exc, requests.exceptions.ConnectTimeout):
        return QbitError("qBittorrent injoignable : aucune réponse à cette adresse (pare-feu, IP ou port)")
    if isinstance(exc, requests.exceptions.SSLError):
        return QbitError("certificat HTTPS de qBittorrent refusé")
    if "refused" in str(exc).lower():
        return QbitError("qBittorrent injoignable : connexion refusée (éteint, ou mauvais port)")
    return QbitError("qBittorrent injoignable (URL ou réseau)")


# Action de qBit quand une limite de partage est atteinte : 3 = supprimer le
# torrent ET ses fichiers. Dangereux pour un torrent qui seede depuis la
# bibliothèque : potarr fixe donc toujours des limites illimitées par torrent.
SHARE_ACTION_DELETE_FILES = 3


class Qbit:
    def __init__(self, url, username="", password="", api_key="", timeout=30):
        self.url = (url or "").rstrip("/")
        self.username, self.password, self.api_key = username or "", password or "", api_key or ""
        self.timeout = timeout
        self.s = requests.Session()
        self.s.headers["Referer"] = self.url
        if self.api_key:
            self.s.headers["Authorization"] = f"Bearer {self.api_key}"
        self._logged = bool(self.api_key)

    def _login(self):
        try:
            r = self.s.post(f"{self.url}/api/v2/auth/login",
                            data={"username": self.username, "password": self.password}, timeout=self.timeout)
        except requests.RequestException as exc:
            raise _network_error(exc) from exc
        if r.status_code == 403:
            raise QbitError("qBittorrent a bloqué l'IP après trop d'échecs de connexion")
        # Réussite : 200 « Ok. » jusqu'à la 5.1, 204 sans contenu depuis la 5.2.
        # Échec : 200 « Fails. » avant, 401 depuis.
        if r.status_code == 401 or r.text.strip() == "Fails.":
            raise QbitError("identifiants qBittorrent refusés")
        if r.status_code != 204 and r.text.strip() != "Ok.":
            raise QbitError(f"réponse inattendue à cette adresse (HTTP {r.status_code}) : est-ce bien l'interface web de qBittorrent ?")
        self._logged = True

    def _req(self, method, path, retry=True, **kw):
        if not self._logged:
            self._login()
        try:
            r = self.s.request(method, f"{self.url}/api/v2{path}", timeout=self.timeout, **kw)
        except requests.RequestException as exc:
            raise _network_error(exc) from exc
        if r.status_code in (401, 403) and retry and not self.api_key:
            self._logged = False
            return self._req(method, path, retry=False, **kw)
        if r.status_code in (401, 403):
            raise QbitError("accès refusé par qBittorrent (identifiants ou clé API)")
        if r.status_code == 404:
            raise QbitError(f"endpoint absent : {path}")
        if r.status_code >= 400:
            raise QbitError(f"HTTP {r.status_code} sur {path} : {r.text[:120]}")
        return r

    # ------------------------------------------------------------- infos
    def version(self):
        app = self._req("GET", "/app/version").text.strip()
        api = self._req("GET", "/app/webapiVersion").text.strip()
        return app, api

    def preferences(self):
        return self._req("GET", "/app/preferences").json()

    def info(self, hashes=None, tag=None, category=None):
        params = {}
        if hashes:
            params["hashes"] = "|".join(hashes) if isinstance(hashes, (list, tuple, set)) else hashes
        if tag:
            params["tag"] = tag
        if category is not None:
            params["category"] = category
        return self._req("GET", "/torrents/info", params=params).json()

    def get(self, info_hash):
        rows = self.info(hashes=info_hash.lower())
        return rows[0] if rows else None

    def files(self, info_hash):
        return self._req("GET", "/torrents/files", params={"hash": info_hash}).json()

    def export(self, info_hash):
        return self._req("GET", "/torrents/export", params={"hash": info_hash}).content

    # ----------------------------------------------------------- actions
    def add(self, torrent_bytes, savepath, category, tag, skip_checking, stopped):
        flag = "true" if stopped else "false"
        data = {
            "savepath": savepath, "category": category, "tags": tag,
            "skip_checking": "true" if skip_checking else "false",
            "seedMode": "true" if skip_checking else "false",   # nouveau nom depuis l'API 2.16
            "paused": flag, "stopped": flag,          # 4.x / 5.x
            "autoTMM": "false",                       # jamais de déplacement automatique
            "contentLayout": "Original", "root_folder": "true",
            "ratioLimit": "-1", "seedingTimeLimit": "-1", "inactiveSeedingTimeLimit": "-1",
            "shareLimitAction": "Stop", "shareLimitsMode": "Default",
        }
        r = self._req("POST", "/torrents/add", data=data,
                      files={"torrents": ("potarr.torrent", torrent_bytes, "application/x-bittorrent")})
        if r.text.strip() == "Fails.":
            raise QbitError("qBittorrent a refusé le torrent")

    def add_download(self, torrent_bytes, category):
        """An ordinary download, as Radarr or Sonarr would add it: qBittorrent's own folder and limits."""
        r = self._req("POST", "/torrents/add", data={"category": category},
                      files={"torrents": ("potarr.torrent", torrent_bytes, "application/x-bittorrent")})
        if r.text.strip() == "Fails.":
            raise QbitError("qBittorrent a refusé le torrent")

    def wait_for(self, info_hash, timeout=30):
        end = time.time() + timeout
        while time.time() < end:
            t = self.get(info_hash)
            if t:
                return t
            time.sleep(0.5)
        raise QbitError("le torrent n'est pas apparu dans qBittorrent")

    def unlimited_sharing(self, info_hash):
        self._req("POST", "/torrents/setShareLimits", data={
            "hashes": info_hash, "ratioLimit": "-1", "seedingTimeLimit": "-1",
            "inactiveSeedingTimeLimit": "-1",
            # Obligatoires depuis les API 2.12 et 2.15.3, ignorés avant. « Stop » : jamais de suppression.
            "shareLimitAction": "Stop", "shareLimitsMode": "Default"})

    def rename_file(self, info_hash, old, new):
        self._req("POST", "/torrents/renameFile", data={"hash": info_hash, "oldPath": old, "newPath": new})

    def recheck(self, info_hash):
        self._req("POST", "/torrents/recheck", data={"hashes": info_hash})

    def start(self, info_hash):
        try:
            self._req("POST", "/torrents/start", data={"hashes": info_hash})
        except QbitError:
            self._req("POST", "/torrents/resume", data={"hashes": info_hash})

    def force_start(self, info_hash):
        """Bypass qBit's queue: with queueing on (3 active uploads by default), a
        potarr torrent would otherwise sit in « queuedUP » and never seed."""
        self._req("POST", "/torrents/setForceStart", data={"hashes": info_hash, "value": "true"})

    def delete(self, info_hash):
        # deleteFiles=false : potarr ne supprime JAMAIS de fichier
        self._req("POST", "/torrents/delete", data={"hashes": info_hash, "deleteFiles": "false"})
