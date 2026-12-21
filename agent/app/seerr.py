"""Optional: send requests through Seerr / Overseerr / Jellyseerr instead of
adding straight to Radarr/Sonarr — Seerr then applies its own rules
(approval, default server, profiles)."""
import requests


class SeerrError(Exception):
    pass


class Seerr:
    def __init__(self, url, api_key, timeout=20):
        self.url = (url or "").rstrip("/")
        self.s = requests.Session()
        self.s.headers.update({"X-Api-Key": api_key or "", "Accept": "application/json"})
        self.timeout = timeout

    def _req(self, method, path, **kw):
        if not self.url:
            raise SeerrError("URL de Seerr manquante")
        try:
            r = self.s.request(method, f"{self.url}/api/v1{path}", timeout=self.timeout, **kw)
        except requests.RequestException as exc:
            raise SeerrError("Seerr injoignable") from exc
        if r.status_code == 409:
            raise SeerrError("déjà demandé dans Seerr")
        if r.status_code in (401, 403):
            raise SeerrError("clé API Seerr refusée")
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code >= 400:
            raise SeerrError(data.get("message") or f"HTTP {r.status_code}")
        return data

    def status(self):
        d = self._req("GET", "/status")
        return {"app": "Seerr", "version": d.get("version", "?")}

    def check_key(self):
        self._req("GET", "/settings/main")  # route réservée aux clés valides

    def request(self, kind, tmdb_id, seasons=None):
        if not tmdb_id:
            raise SeerrError("pas d'identifiant TMDB pour ce titre")
        body = {"mediaType": "movie" if kind == "movie" else "tv", "mediaId": int(tmdb_id)}
        if kind != "movie":
            body["seasons"] = sorted(seasons) if seasons else "all"
        d = self._req("POST", "/request", json=body)
        status = {1: "en attente d'approbation", 2: "approuvée", 3: "refusée"}.get(d.get("status"), "envoyée")
        return f"demande Seerr {status}"
