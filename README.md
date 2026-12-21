<p align="center"><img src="server/static/logo.svg" width="72" alt=""></p>
<h1 align="center">potarr</h1>

Partage de bibliothèques Radarr/Sonarr **entre potes**, en BitTorrent privé.

- **[`server/`](server/)** — le serveur, un seul pour le groupe : comptes et invitations, catalogue commun avec affiches TMDB, tracker privé, indexer Torznab, site web.
- **[`agent/`](agent/)** — à installer chez chaque membre, à côté de Radarr, Sonarr et qBittorrent. Un assistant, puis plus rien à faire.

Une fois l'agent installé, on ajoute potarr comme indexer Torznab dans Radarr et Sonarr : les releases des autres membres apparaissent à côté de celles des trackers, et se téléchargent avec son qBittorrent habituel, depuis tous les membres qui les ont.

## Installer

| | Image | Guide |
|---|---|---|
| Agent (chaque membre) | `ghcr.io/matt-usk/potarr-agent:latest` | [agent/README.md](agent/README.md) |
| Serveur (l'hébergeur) | `ghcr.io/matt-usk/potarr-server:latest` | [server/README.md](server/README.md) |

Il suffit du `docker-compose.yml` du dossier concerné et d'un dossier `config` à côté.

## Versions

Les versions du serveur et de l'agent avancent ensemble (`VERSION` dans `server/app/__init__.py` et `agent/app/__init__.py`). Quand elle change sur `main`, une GitHub Action crée la release et publie les deux images (amd64 et arm64). Historique : [CHANGELOG.md](CHANGELOG.md).

Licence MIT.
