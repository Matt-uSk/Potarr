Banc de test (pas nécessaire pour utiliser l'agent) : `setup_bench.py` prépare des fichiers, un vrai qBittorrent et les fixtures ;
`fake_arr.py` simule Radarr/Sonarr ; `e2e_agent.py` (33 vérifications), `edge_agent.py` (10) et `wizard_test.js` (21) testent l'agent
contre un serveur potarr local sur le port 7676.

`paths_test.py` (sans banc) teste le diagnostic d'accès aux fichiers et la lecture de `docker inspect` ; `paths_ui_test.py` rejoue l'étape « Fichiers » dans Chrome, sur le banc.
