"""Historique de l'agent (sans réseau)."""
import os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app.history import History
n = 0
def ok(c, l):
    global n
    assert c, l
    n += 1; print("  ✓", l)
p = os.path.join(tempfile.mkdtemp(), "history.db"); h = History(p)
a = h.add("seed", "Film A"); h.finish(a, "done", "seed depuis la bibliothèque"); b = h.add("download", "Film B"); h.finish(b, "failed", "NotFound"); h.add("seed", "Film C")
ok([x["name"] for x in h.page()["items"]] == ["Film C", "Film B", "Film A"], "plus récent d'abord")
ok(h.page(kind="seed")["total"] == 2 and h.page(failed=True)["items"][0]["detail"] == "NotFound" and h.page(kind="' OR 1=1")["total"] == 3, "filtres par type et par échec")
h = History(p); x = h.page()["items"]
ok(len(x) == 3 and x[0]["state"] == "failed" and "arrêt" in x[0]["detail"], "après un redémarrage : conservé, tâche interrompue signalée")
h.conn.execute("UPDATE events SET at=? WHERE name='Film A'", (int(time.time()) - 91 * 86400,)); h.purged = 0; h.add("remove", "Film D", "done")
ok(sorted(x["name"] for x in h.page()["items"]) == ["Film B", "Film C", "Film D"], "plus de 90 jours : effacé")
for i in range(120): h.add("add", f"T{i}", "done")
ok(h.page(page=3)["pages"] == 3 and len(h.page(page=3)["items"]) == 23, "pages de 50")
print(f"\n{n} vérifications passées")
