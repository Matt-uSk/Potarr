"""What this agent did, kept 90 days in config/history.db."""
import sqlite3
import threading
import time

KEEP_DAYS = 90
PAGE = 50
KINDS = ("seed", "download", "add", "remove")


class History:
    def __init__(self, path):
        self.lock = threading.Lock()
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, at INTEGER NOT NULL, kind TEXT NOT NULL, "
                          "name TEXT NOT NULL, state TEXT NOT NULL, detail TEXT)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS events_at ON events(at)")
        # Interrompu par un arrêt de l'agent : le serveur redonnera la tâche.
        self.conn.execute("UPDATE events SET state='failed', detail='interrompu par un arrêt de l''agent' WHERE state='running'")
        self.purged = 0.0

    def add(self, kind, name, state="running", detail=None):
        now = time.time()
        with self.lock:
            if now - self.purged > 86400:
                self.purged = now
                self.conn.execute("DELETE FROM events WHERE at<?", (int(now) - KEEP_DAYS * 86400,))
            return self.conn.execute("INSERT INTO events(at, kind, name, state, detail) VALUES(?,?,?,?,?)",
                                     (int(now), kind, str(name or "?")[:300], state, detail)).lastrowid

    def finish(self, event_id, state, detail=None):
        with self.lock:
            self.conn.execute("UPDATE events SET state=?, detail=? WHERE id=?",
                              (state, str(detail)[:500] if detail else None, event_id))

    def page(self, kind="", failed=False, page=1, size=PAGE):
        where, args = [], []
        if kind in KINDS:
            where.append("kind=?")
            args.append(kind)
        if failed:
            where.append("state='failed'")
        cond = f" WHERE {' AND '.join(where)}" if where else ""
        page = min(max(1, page), 10000)
        with self.lock:
            total = self.conn.execute(f"SELECT COUNT(*) FROM events{cond}", args).fetchone()[0]
            rows = self.conn.execute(f"SELECT * FROM events{cond} ORDER BY id DESC LIMIT ? OFFSET ?",
                                     (*args, size, (page - 1) * size)).fetchall()
        return {"items": [dict(r) for r in rows], "total": total, "page": page, "pages": max(1, -(-total // size)),
                "keep_days": KEEP_DAYS}
