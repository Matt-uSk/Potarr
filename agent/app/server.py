"""Client for the potarr server. The agent always calls out, never listens."""
import base64

import requests


class ServerError(Exception):
    def __init__(self, msg, status=None, data=None):
        super().__init__(msg)
        self.status = status
        self.data = data or {}


class Server:
    def __init__(self, url, token="", timeout=60):
        self.url = (url or "").rstrip("/")
        self.s = requests.Session()
        if token:
            self.s.headers["Authorization"] = f"Bearer {token}"
        self.timeout = timeout

    def _req(self, method, path, **kw):
        try:
            r = self.s.request(method, f"{self.url}{path}", timeout=self.timeout, **kw)
        except requests.exceptions.SSLError as exc:
            raise ServerError("certificat HTTPS du serveur refusé") from exc
        except requests.RequestException as exc:
            raise ServerError("serveur potarr injoignable") from exc
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code >= 400:
            raise ServerError(data.get("error") or f"HTTP {r.status_code}", r.status_code, data)
        return data

    def hello(self):
        try:
            d = self._req("GET", "/api/agent/hello")
        except ServerError as exc:
            if exc.status:
                raise ServerError(f"cette adresse ne répond pas comme un serveur potarr (HTTP {exc.status})") from exc
            raise
        if d.get("app") != "potarr":
            raise ServerError("cette adresse ne répond pas comme un serveur potarr")
        return d

    def invite_check(self, code):
        return self._req("POST", "/api/agent/invite/check", json={"code": code})

    def register(self, **payload):
        return self._req("POST", "/api/agent/register", json=payload)

    def heartbeat(self, payload):
        return self._req("POST", "/api/agent/heartbeat", json=payload)

    def sso_start(self, challenge, back):
        try:
            return self._req("POST", "/api/agent/sso/start", json={"challenge": challenge, "back": back})["url"]
        except ServerError as exc:
            if exc.status in (404, 405):
                raise ServerError("le serveur potarr doit d'abord être mis à jour (0.10.0 ou plus)") from exc
            raise

    def sso_finish(self, rid, code, verifier):
        return self._req("POST", "/api/agent/sso/finish", json={"id": rid, "code": code, "verifier": verifier})

    def push_catalog(self, items):
        return self._req("POST", "/api/agent/catalog", json={"items": items, "full": True})

    def put_torrent(self, local_id, info_raw, source_hash=None):
        return self._req("PUT", f"/api/agent/torrents/{local_id}",
                         json={"info": base64.b64encode(info_raw).decode(), "source_hash": source_hash})

    def jobs(self):
        return self._req("GET", "/api/agent/jobs").get("jobs", [])

    def tasks(self):
        """Seed jobs, add requests from the website and files to prepare first."""
        d = self._req("GET", "/api/agent/jobs")
        return d.get("jobs", []), d.get("requests", []), d.get("priority", []), d.get("probes", [])

    def probe_result(self, pid, ok):
        return self._req("POST", f"/api/agent/probe/{pid}", json={"ok": ok})

    def request_result(self, req_id, state, detail=""):
        return self._req("POST", f"/api/agent/requests/{req_id}", json={"state": state, "detail": detail[:300]})

    def job_result(self, job_id, state, detail="", reason=None):
        body = {"state": state, "detail": detail[:300]}
        if reason:
            body["reason"] = reason
        return self._req("POST", f"/api/agent/jobs/{job_id}", json=body)
