"""Limits password / invite guessing: MAX failures per IP address and per window.

An attempt is counted before it is checked (so parallel requests can't slip
through) and given back when it succeeds. In memory: one worker, reset on restart.
"""
import threading
import time

MAX = 10
WINDOW = 600


class Limiter:
    def __init__(self, limit=MAX, window=WINDOW):
        self.limit, self.window = limit, window
        self.lock = threading.Lock()
        self.hits = {}

    def take(self, key):
        """0 if the attempt is allowed, otherwise seconds to wait."""
        now = time.time()
        with self.lock:
            if len(self.hits) > 5000:
                self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < self.window}
            hits = [t for t in self.hits.get(key, []) if now - t < self.window]
            if len(hits) >= self.limit:
                self.hits[key] = hits
                return int(self.window - (now - hits[0])) + 1
            self.hits[key] = hits + [now]
            return 0

    def give_back(self, key):
        with self.lock:
            if self.hits.get(key):
                self.hits[key].pop()


def message(wait):
    return f"Trop d'essais : réessaie dans {max(1, round(wait / 60))} min"
