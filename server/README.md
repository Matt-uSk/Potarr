# potarr — serveur

Partage de médias entre potes, en torrents privés. Le serveur tient
l'annuaire, l'indexer et le tracker ; les fichiers circulent directement
entre les qBittorrent des membres.

Ce dépôt est le **serveur**, à installer chez une seule personne. Chaque
membre installe ensuite l'**agent** chez lui (projet séparé). Toi aussi, si tu veux partager ta bibliothèque : dans l'assistant de l'agent, laisse le code d'invitation vide et mets ton compte admin.

Projet privé, non distribué pour l'instant.

## Comment ça marche

1. Tu crées un code d'invitation dans l'administration.
2. Ton pote lance l'agent chez lui. L'assistant vérifie son Radarr, son
   Sonarr et son qBittorrent, puis lui demande l'adresse du serveur et le
   code. Son compte n'est créé qu'une fois tout validé.
3. L'agent lit Radarr et Sonarr et envoie le catalogue au serveur, avec le
   nom de release d'origine (historique des *arr, sinon `sceneName`).
4. Pour chaque fichier, l'agent prépare un torrent privé marqué
   `source=potarr`. Si le fichier est encore dans qBittorrent, il réutilise
   les hachages existants : aucun calcul. Sinon il hache en tâche de fond.
5. Chaque membre déclare **un seul indexer Torznab** dans Radarr et Sonarr.
   Les releases de tous les potes y apparaissent.
6. Quand quelqu'un prend une release, le serveur lui sert un `.torrent` avec
   sa passkey, et demande à jusqu'à trois détenteurs de seeder. Leur agent
   ajoute le torrent à leur qBittorrent, et le retire après une période sans
   activité. Rien n'est injecté en masse.

Les agents appellent toujours le serveur, jamais l'inverse : **seul le
serveur doit être joignable depuis Internet.** Chez tes potes, il suffit que
qBittorrent le soit, ce qui est déjà le cas s'ils font du torrent.

## Installation

Crée un dossier avec un sous-dossier `config`, mets-y le
[`docker-compose.yml`](docker-compose.yml) du dépôt, puis :

```bash
docker compose up -d
```

L'image `ghcr.io/matt-usk/potarr-server` est publiée à chaque version
(amd64 et arm64). Pour construire depuis les sources à la place, remplace
`image:` par `build: .` dans ce dossier.

Puis ouvre `http://<ip>:7676` : l'assistant crée le compte administrateur,
enregistre l'adresse publique et, si tu veux, la clé TMDB.

Au premier lancement, une clé secrète est générée dans `config/.secret`. Elle
chiffre la clé TMDB et signe les sessions : **sauvegarde le dossier `config`
en entier** et ne le supprime pas lors des mises à jour. (Tu peux aussi
fournir ta propre clé avec la variable `SECRET_KEY` ; elle a alors priorité.)

### Mettre à jour

```bash
docker compose pull && docker compose up -d
```

ou via Dockhand / Watchtower, qui voient la nouvelle image `:latest`. Le
dossier `config` est conservé, la base est migrée automatiquement. La version
en service s'affiche à côté du logo.

### Derrière un reverse proxy

Le serveur doit être joignable depuis Internet, idéalement en HTTPS derrière
ton reverse proxy. Deux réglages comptent :

- `TRUSTED_PROXIES=1` : le tracker lit alors l'IP réelle des pairs dans
  `X-Forwarded-For`. **À mettre à 0 si le serveur est exposé sans proxy**,
  sinon n'importe qui peut usurper son adresse.
- `COOKIE_SECURE` : laisse 0 tant que tu ouvres aussi l'interface en
  `http://` sur le réseau local, sinon la connexion échoue sans message.

### Ton propre qBittorrent

Ton qBittorrent est sur le même réseau que le serveur. Il annonce donc avec
son adresse locale, que tes potes ne peuvent pas joindre. Le tracker la
remplace par **l'IP publique de ton réseau** quand il la transmet à quelqu'un
d'extérieur, et garde l'adresse locale entre machines du même réseau.

Cette IP est détectée automatiquement. Tu peux la fixer dans
Administration → Réglages, et tu dois le faire si la détection échoue : sans
elle, tes potes ne pourront pas télécharger chez toi. Le port de ton
qBittorrent doit être redirigé, comme pour n'importe quel torrent.

## Le site

- **Catalogue** : tri (ajout, titre, année, partage, qualité, taille), filtres (type, qualité, pote, « ce que je n'ai pas », « prêts »), recherche sans accents ni casse ; les affiches arrivent au fil de l'eau.
- **Fiche** : les séries sont rangées par saison, dépliables ; un pack de saison apparaît sous son nom d'origine. Le bouton « Ajouter à Radarr / Sonarr » (titre entier ou une saison) est exécuté par l'agent du membre.
- **Mon agent** : lien direct vers l'agent du membre (sur son réseau local).
- Thème automatique, clair, sombre ou noir OLED.

## Brancher Radarr et Sonarr

Dans Mon compte : l'URL Torznab et ta clé personnelle. Radarr ou Sonarr →
Réglages → Indexeurs → + → Torznab. Le client de téléchargement reste ton
qBittorrent habituel : rien d'autre à configurer.

## Ce que voit qui

- Chaque membre voit le catalogue de tous les membres. Ce qu'il a déjà ne
  lui est pas proposé dans Radarr.
- Le catalogue web affiche jaquettes et synopsis (TMDB, mis en cache), qui a
  quoi, et en quelle qualité.
- Les chemins des fichiers ne quittent jamais la machine du membre.

## Suspendre ou supprimer un membre

Suspendre coupe immédiatement son indexer, son accès au tracker, son agent
et sa connexion web ; il disparaît des essaims des autres. Ce qu'il a déjà
téléchargé reste chez lui — c'est vrai de tout système de partage.
Supprimer efface en plus son catalogue du serveur.

## Sécurité

| Élément | Protection |
|---|---|
| Interface | compte par membre, mot de passe hashé, sessions signées |
| Agent | jeton aléatoire, stocké hashé (SHA-256) |
| Indexer | clé personnelle, régénérable |
| Tracker | passkey personnelle dans l'URL d'announce |
| Torrents | `private=1` (pas de DHT ni de PEX), `source=potarr` (essaim distinct de tout autre tracker) |
| Clé TMDB | chiffrée (Fernet) |
| Invitations | usage unique, expiration au choix |

L'assistant est verrouillé une fois le serveur configuré. Aucun audit formel.

### Pourquoi `source=potarr`

Ajouter simplement le tracker potarr à un torrent qui vient d'un tracker
privé marcherait du premier coup — l'URL d'announce est hors du dictionnaire
`info`, donc l'info-hash ne change pas. Mais ce serait servir le contenu de
ce tracker à des non-membres, avec la passkey du membre dans le même client :
c'est bannissable partout. Le champ `source` change l'info-hash, ce qui crée
un essaim indépendant, sans recalculer les pièces.

## Format de l'announce

`https://<serveur>/announce?passkey=<passkey>` — c'est la seule forme que
libtorrent, donc qBittorrent, accepte vers un tracker en localhost (sa
protection anti-SSRF exige le chemin exact `/announce`). La forme
`/<passkey>/announce` reste acceptée.

## Données

Tout est dans le volume `/config` :

| Fichier | Contenu |
|---|---|
| `potarr.db` | membres, invitations, catalogue, torrents, tâches (SQLite) |
| `posters/` | affiches TMDB en cache |

Les essaims du tracker vivent en mémoire : un redémarrage les vide, et les
clients les remplissent à leur announce suivant. C'est pour ça que gunicorn
tourne avec **un seul worker**.

## API

| Route | Accès | Rôle |
|---|---|---|
| `GET /api/agent/hello` | libre | l'assistant de l'agent vérifie qu'il parle à un serveur potarr |
| `POST /api/agent/invite/check` | libre | vérifie un code sans le consommer |
| `POST /api/agent/register` | code d'invitation, ou identifiant + mot de passe d'un compte existant | crée le compte (ou rattache un nouvel agent à un compte existant, l'ancien jeton est révoqué) et renvoie jeton, passkey, clé Torznab |
| `POST /api/agent/catalog` | jeton d'agent | envoie le catalogue (remplacement complet) |
| `PUT /api/agent/torrents/<id>` | jeton d'agent | envoie le dictionnaire `info` d'un élément |
| `GET /api/agent/torrents/<id>` | jeton d'agent | torrent de référence (adoption) |
| `GET /api/agent/jobs` · `POST /api/agent/jobs/<id>` | jeton d'agent | tâches de seed et leur résultat |
| `POST /api/agent/heartbeat` | jeton d'agent | état des services et de la préparation |
| `GET /torznab/api` | clé Torznab | `caps`, `search`, `movie`, `tvsearch` |
| `GET /torznab/download/<info_hash>` | clé Torznab | `.torrent` personnalisé |
| `GET /announce` · `GET /scrape` | passkey | tracker |

## Tests

`tests/` contient la suite qui a validé cette version : bout en bout avec
agents simulés (60 vérifications), vrai téléchargement BitTorrent avec
libtorrent à travers le tracker, substitution d'IP pour le réseau local,
TMDB, et l'interface dans un DOM (connexion, catalogue, compte,
administration, assistant).

## Stack

Python 3.12 / Flask / Gunicorn / SQLite, interface en JS sans dépendance.
