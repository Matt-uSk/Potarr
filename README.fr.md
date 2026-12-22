<p align="center">
  <img src="assets/banner.svg" alt="potarr" width="600">
</p>

<p align="center">
  <b>Partage tes bibliothèques Radarr et Sonarr entre potes — en BitTorrent privé, directement dans leurs *arr.</b>
</p>

<p align="center">
  <a href="https://github.com/Matt-uSk/Potarr/releases/latest"><img src="https://img.shields.io/github/v/release/Matt-uSk/Potarr?label=Release&color=2ea44f" alt="Release"></a>
  <a href="https://github.com/Matt-uSk/Potarr/stargazers"><img src="https://img.shields.io/github/stars/Matt-uSk/Potarr?label=Stars&color=f5a623&logo=github&logoColor=white" alt="Stars"></a>
  <a href="#démarrage-rapide"><img src="https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white" alt="Docker"></a>
  <a href="#traductions"><img src="https://img.shields.io/badge/i18n-EN%20%C2%B7%20FR-4FB8A5" alt="Langues"></a>
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/Changelog-view-6f42c1" alt="Changelog"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-0075ca" alt="MIT"></a>
  <a href="https://ko-fi.com/mattusk"><img src="https://img.shields.io/badge/Ko--fi-Buy%20me%20a%20coffee-FF5E5B?logo=ko-fi&logoColor=white" alt="Ko-fi"></a>
</p>

<p align="center">
  <a href="README.md">🇬🇧 English</a> · 🇫🇷 Français
</p>

<p align="center">
  <img src="assets/screenshot-agent.jpg" alt="Tableau de bord de l'agent potarr" width="800">
</p>

---

> [!IMPORTANT]
> Ce projet a été développé principalement **avec l'aide d'une IA** (codé avec Claude, d'Anthropic). C'est un outil de homelab pour un petit groupe de potes, pas un produit.

> [!WARNING]
> **Aucun audit de sécurité formel** n'a été fait. Le serveur doit être joignable depuis Internet : passe-le derrière un reverse proxy en HTTPS. Les agents restent sur le réseau local de chaque membre.

> [!CAUTION]
> Fourni **tel quel**, sans garantie ni support. À utiliser à tes risques, et ne partage que ce que tu as le droit de partager.

---

## Principe

potarr a deux parties :

| | Où | Rôle |
|---|---|---|
| **Serveur** | un seul, chez l'hébergeur du groupe | comptes et codes d'invitation à usage unique, catalogue commun avec affiches TMDB, tracker BitTorrent privé, **un seul indexer Torznab** pour tout le monde, site web |
| **Agent** | chez chaque membre, à côté de Radarr, Sonarr et qBittorrent | lit Radarr/Sonarr, prépare les torrents, seede à la demande via le qBittorrent du membre, exécute « Ajouter à Radarr / Sonarr » |

Chaque membre ajoute potarr comme indexer Torznab dans Radarr et Sonarr. Les releases des autres apparaissent alors à côté de ses trackers habituels et se téléchargent avec son qBittorrent habituel — **depuis tous les membres qui les ont, en même temps**.

- **Rien à faire une fois configuré** : Radarr et Sonarr alimentent le catalogue, l'agent fait le reste.
- **Noms de release d'origine** (avant renommage par Radarr/Sonarr) : les *arr des autres les analysent correctement et cross-seed les reconnaît.
- **Rien n'est injecté d'office dans un qBittorrent** : un fichier n'est partagé que quand quelqu'un le demande, puis retiré après quelques jours sans activité. **Aucun fichier n'est jamais déplacé ni supprimé.**
- **Pas de hachage quand on peut l'éviter** : un fichier encore dans un torrent de qBittorrent (y compris un **pack de saison**, retrouvé via les liens physiques) réutilise ses empreintes ; seul le reste est haché, en fond, avec une limite de débit.
- **Les agents ne font que des connexions sortantes** : seul le serveur doit être joignable depuis Internet.

## Fonctionnalités

- Assistants d'installation (serveur et agent) ; le code d'invitation n'est consommé qu'une fois Radarr/Sonarr et qBittorrent vérifiés
- Catalogue avec affiches, notes TMDB, casting, bande-annonce, tri, filtres (type, qualité, membre, « masquer ce que j'ai », « prêts seulement »), recherche sans accents, pagination, bandeau « Ajoutés récemment »
- Séries rangées par saison, dépliables ; packs de saison affichés sous leur nom d'origine
- **Télécharger une release précise** d'un pote depuis sa fiche, importée ensuite par Radarr / Sonarr
- **Ajouter à Radarr / Sonarr** depuis une fiche (titre entier ou une saison), en option **via Seerr** (Overseerr / Jellyseerr)
- Ce qu'un pote cherche est préparé en premier chez ceux qui l'ont
- **Test du port de qBittorrent** depuis Internet, pour repérer un membre que les autres ne peuvent pas joindre
- **Notifications** par membre vers Discord, ntfy ou un webhook JSON (agent hors ligne, dossier disparu, port fermé, téléchargement terminé)
- qBittorrent 4.5+ et 5.x (mot de passe ou clé API), Radarr v3+, Sonarr v3/v4
- Thèmes clair, sombre et **noir OLED** · français et anglais, [d'autres langues bienvenues](#traductions)
- Images Docker `amd64` et `arm64`

## Démarrage rapide

### Membre : installer l'agent

Le volume des médias **doit être monté au même chemin que dans Radarr/Sonarr** (en lecture seule) :

```yaml
services:
  potarr-agent:
    image: ghcr.io/matt-usk/potarr-agent:latest
    container_name: potarr-agent
    restart: unless-stopped
    ports:
      - "7677:7677"
    environment:
      - TZ=Europe/Zurich
    volumes:
      - ./config:/config
      - /volume1/data:/data:ro   # comme dans ton Radarr, avec :ro
```

```bash
mkdir config && docker compose up -d
# → http://<ton-ip>:7677, l'assistant te guide
```

Sur Synology, crée d'abord le dossier `config` (Container Manager ne le fait pas). Ajoute ensuite l'URL et la clé Torznab affichées à la fin de l'assistant dans Radarr et Sonarr (Réglages → Indexeurs → + → Torznab). Laisse **Minimum Seeders à 1** (valeur par défaut) : une release dont tous les détenteurs sont hors ligne est annoncée avec 0 source, et Radarr et Sonarr en prennent une autre au lieu de rester bloqués.

Guide complet : [agent/README.md](agent/README.md).

### Hébergeur : installer le serveur

```yaml
services:
  potarr-server:
    image: ghcr.io/matt-usk/potarr-server:latest
    container_name: potarr-server
    restart: unless-stopped
    ports:
      - "7676:7676"
    environment:
      - TZ=Europe/Zurich
      - TRUSTED_PROXIES=1   # seulement derrière un reverse proxy
    volumes:
      - ./config:/config
```

Ouvre le port 7676 une fois, crée le compte admin, indique l'adresse publique en HTTPS et (en option) une clé TMDB, puis crée des codes d'invitation dans **Administration**. Pour partager ta propre bibliothèque, installe aussi un agent et laisse le code d'invitation vide.

**Mises à jour** : l'interface prévient quand une nouvelle version est sortie (demande à GitHub, toutes les 6 heures au plus). Pour couper cette vérification, ajoute `UPDATE_CHECK=0` à `environment`.

Guide complet : [server/README.md](server/README.md).

### Mettre à jour

```bash
docker compose pull && docker compose up -d
```

ou laisse Watchtower / Dockhand s'en charger. `config/` est conservé, la base se migre toute seule. La version en service s'affiche à côté du logo.

## Traductions

L'interface est écrite en français ; chaque autre langue est un simple fichier JSON à côté du code :

```
server/locales/en.json
agent/locales/en.json
```

Les clés sont les phrases françaises, les valeurs leur traduction ; `{n}`, `{app}`… sont des emplacements à garder tels quels. Pour ajouter une langue :

1. copie `en.json` en `<code>.json` (par ex. `de.json`) dans `server/locales/` **et** `agent/locales/`, et renseigne `_meta.label` (par ex. `"Deutsch"`) ;
2. traduis les valeurs — une valeur vide retombe sur le français ;
3. teste sans reconstruire : dépose le fichier dans `config/locales/` de ton serveur ou de ton agent, il apparaît dans le choix de langue ;
4. `python3 tools/i18n.py check` liste ce qui manque ; propose une pull request.

Chacun choisit sa langue dans **Mon compte** (serveur) ou **Réglages** (agent) ; par défaut, c'est celle du navigateur.

## Sécurité

| Donnée | Protection |
|--------|------------|
| Mots de passe | hash Werkzeug |
| Double authentification (facultative, serveur et agent) | TOTP, secret chiffré (Fernet), codes de secours hachés, chaque code ne sert qu'une fois |
| Passkeys (facultatives, serveur) | WebAuthn, vérification biométrique ou PIN exigée, liées à l'adresse publique en HTTPS ; seule la clé publique est stockée |
| Clés API (Radarr, Sonarr, qBittorrent, Seerr, TMDB), jeton d'agent | chiffrement Fernet, clé dans `config/.secret` (ou `SECRET_KEY`) |
| Jetons d'agent côté serveur | stockés hachés (SHA-256) |
| Torrents | `private=1` + `source=potarr` : essaim séparé, pas de DHT ni PEX, jamais mélangé à un tracker privé existant |

**Téléphone et codes de secours perdus ?** Un membre demande à l'admin (Administration → Membres → Retirer la 2FA). L'admin lance `docker exec potarr-server python -m app.reset_2fa <identifiant>`. Pour un agent : `docker exec potarr-agent python -m app.reset_2fa && docker restart potarr-agent`.

Les routes d'installation se verrouillent après la première configuration. Suspendre un membre coupe immédiatement son indexer, son accès au tracker et ses tâches.

## Changelog

Voir [CHANGELOG.md](CHANGELOG.md).

## Soutenir le projet

potarr est gratuit. S'il te rend service, tu peux m'offrir un café sur **[Ko-fi](https://ko-fi.com/mattusk)** ☕ — merci !

## Licence

MIT
