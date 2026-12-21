# Changelog

## v0.3.0
- Interface multilingue : anglais et français inclus, langue choisie dans « Mon compte » (serveur, enregistrée sur le compte) ou « Réglages » (agent), langue du navigateur par défaut
- Traductions dans de simples fichiers `locales/<code>.json`, testables sans reconstruire via `config/locales/` ; outil `tools/i18n.py` pour repérer ce qui manque
- Les messages du serveur et de l'agent (erreurs, états des demandes, raisons de hachage) sont traduits aussi
- Serveur : bandeau « Ajoutés récemment » en haut du catalogue
- Administration : version de l'agent de chaque membre
- README en anglais et en français, bannière, Ko-fi

## v0.2.1
- Version affichée à côté du logo, dans les réglages de l'agent, l'administration et « Mon compte »
- Catalogue : vraie pagination (haut et bas) avec choix du nombre de titres par page (24, 48, 96, 200, tout)
- Images Docker publiées sur GHCR (`potarr-server`, `potarr-agent`)

## v0.2.0
- Agent : reprise des torrents de qBittorrent par inode (liens physiques), même sans historique Radarr/Sonarr
- Agent : les épisodes issus d'un pack de saison réutilisent le pack d'origine, publié sous son nom
- Agent : démarrage forcé des torrents potarr (sinon bloqués en « queuedUP » par la file d'attente de qBittorrent)
- Agent : ce que les potes cherchent ou demandent est préparé en premier ; diagnostic des fichiers à hacher
- « Ajouter à Radarr / Sonarr » depuis une fiche (série entière ou une saison), Seerr en option
- Fiches de séries rangées par saison, dépliables
- Thèmes automatique, clair, sombre et noir OLED
- Liens « Mon agent » (serveur) et « Ouvrir le serveur » (agent)

## v0.1.2
- Catalogue : tri, filtres (type, qualité, pote, « ce que je n'ai pas », « prêts »), recherche sans accents
- Affiches TMDB récupérées en parallèle et affichées au fil de l'eau, chargement paresseux
- Clé secrète du serveur générée et conservée dans `config/.secret`

## v0.1.1
- Rattacher un agent à un compte existant (admin, réinstallation) sans code d'invitation

## v0.1.0
- Première version : serveur (catalogue, tracker privé, Torznab, invitations) et agent (assistant, catalogue Radarr/Sonarr, préparation, seed à la demande)
