"""Vérification des mises à jour, avec un faux GitHub (sans réseau)."""
import os, sys, time
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from app import updates as u
n = 0
def ok(c, label):
    global n
    assert c, label
    n += 1; print("  ✓", label)
calls, answer = [], {}
class R:
    def raise_for_status(self):
        if answer.get("fail"): raise u.requests.HTTPError("403")
    def json(self): return answer["d"]
u.requests.get = lambda *a, **k: (calls.append(1), R())[1]
def release(tag, age):
    answer.clear(); answer["d"] = {"tag_name": tag, "published_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - age))}
    u._state["next"] = 0
release("v0.3.10", 7200)
ok(u.check("0.3.9", "0.3.10", "0.4.0", None, "x") == ["0.3.10", "", "", None, None], "0.3.10 plus récente que 0.3.9 ; version illisible = inconnue")
u.check("0.3.9"); ok(len(calls) == 1, "GitHub interrogé une seule fois")
answer["fail"] = True; u._state["next"] = 0
ok(u.check("0.3.9") == ["0.3.10"] and u._state["next"] - time.time() < 1000, "GitHub en panne : dernier résultat gardé, nouvel essai dans 15 min")
release("v0.3.11", 60)
ok(u.check("0.3.10", "0.3.11") == [None, ""], "release toute fraîche : pas annoncée tant que les images ne sont pas prêtes")
answer["d"] = ["?"]; u._state.update(seen=None, next=0)
ok(u.check("0.3.9") == [None], "réponse inattendue : aucune erreur")
os.environ["UPDATE_CHECK"] = "0"; k = len(calls); u._state["next"] = 0
ok(u.check("0.3.9") == [None] and len(calls) == k, "UPDATE_CHECK=0 : aucun appel")
ok(open(os.path.join(ROOT, "app/updates.py")).read() == open(os.path.join(ROOT, "../agent/app/updates.py")).read(), "même fichier côté agent")
print(f"\n{n} vérifications passées")
