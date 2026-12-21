"""Série déjà dans Sonarr : on ne cherche que les épisodes manquants (sans réseau)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import arr

n = 0
def ok(c, label):
    global n
    assert c, label
    n += 1; print("  ✓", label)

def ep(i, s, has, air="2020-01-01T00:00:00Z"):
    return {"id": i, "seasonNumber": s, "hasFile": has, "airDateUtc": air}

class Sonarr:
    def __init__(self, eps):
        self.eps, self.calls = eps, []
        self.series = {"id": 7, "seasons": [{"seasonNumber": s, "monitored": False} for s in (1, 2)]}
    def get(self, path, **kw):
        return [self.series] if path == "/series/lookup" else self.eps if path == "/episode" else self.series
    def put(self, path, body): self.calls.append((path, body))
    def post(self, path, body): self.calls.append((path, body))
    def sent(self, path): return [b for p, b in self.calls if p == path]

s = Sonarr([ep(1, 1, True), ep(2, 1, False), ep(3, 1, False, "2999-01-01T00:00:00Z"), ep(4, 2, False), ep(5, 2, False)])
msg = arr.add_series(s, 99, [1, 2])
ok(s.sent("/episode/monitor") == [{"episodeIds": [2, 4, 5], "monitored": True}], "ni l'épisode présent ni l'épisode à venir ne sont touchés")
ok([x["monitored"] for x in s.sent("/series/7")[0]["seasons"]] == [False, True], "seule la saison vide est suivie en entier")
ok(s.sent("/command") == [{"name": "SeasonSearch", "seriesId": 7, "seasonNumber": 2}, {"name": "EpisodeSearch", "episodeIds": [2]}], "saison vide : pack ; saison entamée : épisode seul")
ok(msg.endswith("(3)"), msg)
s = Sonarr([ep(1, 1, True), ep(4, 2, False)])
ok("aucun épisode manquant" in arr.add_series(s, 99, [1]) and not s.calls, "saison complète : rien n'est envoyé à Sonarr")
print(f"\n{n} vérifications passées")
