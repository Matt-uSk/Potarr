"""Adresse de Radarr/Sonarr envoyée pour les boutons « Ouvrir dans… » (sans réseau)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app.worker import browser_url
def url(conn, link="", on=True):
    return browser_url({"radarr": {"enabled": on, "url": conn}, "links": {"radarr": link}}, "radarr")
CASES = [
    (url("http://192.168.1.10:7878"), "http://192.168.1.10:7878", "adresse du réseau local reprise telle quelle"),
    (url("https://nas.example/radarr/"), "https://nas.example/radarr", "sous-dossier gardé"),
    (url("http://radarr:7878"), "", "nom de conteneur : pas de lien mort"),
    (url("http://localhost:7878"), "", "localhost : pas de lien mort"),
    (url("http://127.0.0.1:7878"), "", "127.0.0.1 : pas de lien mort"),
    (url("http://radarr:7878", "https://radarr.example"), "https://radarr.example", "adresse choisie prioritaire"),
    (url("http://moi:secret@192.168.1.10:7878"), "http://192.168.1.10:7878", "mot de passe jamais envoyé"),
    (url("http://192.168.1.10:7878", on=False), "", "Radarr désactivé : rien"),
]
for got, want, label in CASES:
    assert got == want, (label, got)
    print("  ✓", label)
print(f"\n{len(CASES)} vérifications passées")
