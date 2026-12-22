# potarr-agent

Le petit conteneur à installer chez chaque pote. Il fait le lien entre **ton** Radarr, **ton** Sonarr, **ton** qBittorrent et le serveur potarr.

Une fois l'assistant terminé, il n'y a plus rien à faire :

- il envoie au serveur la liste de tes films et épisodes, avec le **nom de release d'origine** (celui d'avant le renommage par Radarr/Sonarr) ;
- quand un pote veut un de tes fichiers, il l'ajoute **tout seul et temporairement** dans ton qBittorrent pour le partager, puis le retire quelques jours après ;
- de ton côté, tu ajoutes potarr comme indexer dans Radarr et Sonarr, et tu télécharges chez tes potes comme sur n'importe quel tracker.

**Il ne modifie, ne déplace et ne supprime jamais tes fichiers.** Tes médias sont montés en lecture seule, et quand il retire un torrent de qBittorrent c'est toujours « sans supprimer les fichiers ».

---

## Ce qu'il te faut

- Docker (Container Manager sur Synology, ou Docker sur n'importe quel Linux) ;
- **qBittorrent 4.5 ou plus récent** — obligatoire ;
- **Radarr et/ou Sonarr** — au moins un des deux ;
- l'adresse du serveur potarr et un **code d'invitation** (c'est l'hébergeur du serveur qui te les donne, le code ne sert qu'une fois) ;
- le **port d'écoute de qBittorrent ouvert** sur ta box (Outils → Options → Connexion dans qBittorrent). Sans ça, tes potes ont beaucoup de mal à récupérer tes fichiers.

---

## La règle d'or : le même chemin que Radarr

L'agent lit tes fichiers aux chemins que Radarr et Sonarr lui donnent. Il doit donc **voir tes médias exactement au même endroit qu'eux**.

Regarde dans ton `docker-compose` de Radarr la ligne qui monte tes médias, et recopie-la telle quelle dans celui de l'agent, en ajoutant `:ro` (lecture seule) à la fin.

| Dans Radarr tu as… | Dans l'agent tu mets… |
|---|---|
| `- /volume1/data:/data` | `- /volume1/data:/data:ro` |
| `- /mnt/user/media:/media` | `- /mnt/user/media:/media:ro` |
| `- /srv/films:/movies` et `- /srv/series:/tv` (Sonarr) | les deux lignes, avec `:ro` |

Si tu te trompes, pas de panique : l'étape « Fichiers » de l'assistant vérifie toute seule, dit ce qui cloche et te donne une commande à copier pour trouver les lignes exactes à mettre ici. Laisse la page ouverte pendant la correction, elle passe au vert d'elle-même.

---

## Installation sur Synology (Container Manager)

1. Dans File Station, crée un dossier `docker/potarr-agent`, et dedans un dossier vide nommé **`config`** (Synology ne le crée pas tout seul : sans lui, le conteneur refuse de démarrer avec « Bind mount failed … does not exist »).
2. Mets-y le fichier [`docker-compose.yml`](docker-compose.yml) de ce dossier, et vérifie la ligne des médias (voir la règle d'or ci-dessus). Par défaut c'est `/volume1/data:/data:ro`, le cas classique sur Synology.
3. Container Manager → **Projet** → **Créer** → nom `potarr-agent`, chemin `docker/potarr-agent`, « Utiliser le docker-compose.yml existant » → Suivant → Terminé.
4. Ouvre **http://IP-DU-NAS:7677** dans ton navigateur.

## Installation sur un Linux avec Docker

```bash
mkdir -p ~/potarr-agent/config && cd ~/potarr-agent
# copie ici le docker-compose.yml de ce dossier, puis :
nano docker-compose.yml        # vérifie la ligne des médias
docker compose up -d
```

Puis ouvre **http://IP-DE-LA-MACHINE:7677**.

> Le port 7677 est déjà occupé ? Change **seulement le nombre de gauche** dans `docker-compose.yml`, par exemple `"7700:7677"`, puis ouvre le port 7700.

---

## L'assistant, étape par étape

1. **Radarr** — coche « J'utilise Radarr », colle l'URL (ex. `http://192.168.1.10:7878`) et la clé API (Radarr → Réglages → Général → Clé API), clique **Tester la connexion**. Tes dossiers racine apparaissent : **décoche ceux que tu ne veux pas partager** (films de famille, etc.).
2. **Sonarr** — pareil (port 8989 en général). Tu peux sauter l'un des deux, pas les deux.
3. **qBittorrent** — URL de l'interface web, utilisateur et mot de passe (ou clé API si tu as qBittorrent 5.2+). Si un avertissement orange parle de « supprimer le torrent et ses fichiers », lis la section plus bas.
4. **Fichiers** — clique **Vérifier l'accès aux fichiers**. Tout doit être vert.
   - Le petit menu « qBittorrent voit mes fichiers sous un autre chemin » ne sert que si qBittorrent monte tes médias à un autre endroit que Radarr (ex. `/data` chez Radarr mais `/downloads` chez qBittorrent). Dans le cas classique, laisse vide.
5. **Serveur** — l'adresse du serveur et ton code d'invitation, puis **Vérifier**. Tu as déjà un compte sur le serveur (réinstallation, nouvelle machine, ou tu es l'hébergeur) ? Laisse le code vide.
6. **Compte** — choisis un identifiant et un mot de passe (10 caractères minimum), ou mets ceux de ton compte existant si tu as laissé le code vide. C'est le même compte pour le site du serveur et pour cette page. Le compte n'est créé qu'à la toute fin, quand tout le reste est validé : si quelque chose échoue, ton code d'invitation reste utilisable.

À la fin, l'agent t'affiche une **URL Torznab** et une **clé API**. Garde la page ouverte pour l'étape suivante.

---

## Ajouter potarr dans Radarr et Sonarr

Dans Radarr (puis pareil dans Sonarr) :

1. Réglages → **Indexeurs** → **+** → **Torznab** (tout en bas, « Custom »).
2. Nom : `potarr`.
3. URL : celle affichée par l'agent (elle finit par `/torznab`).
4. Clé API : celle affichée par l'agent.
5. **Tester** → **Enregistrer**.

Rien d'autre à changer : ton client de téléchargement reste ton qBittorrent habituel. Les releases de tes potes apparaissent dans les recherches de Radarr/Sonarr comme celles de n'importe quel tracker.

> Avec Prowlarr, ajoute plutôt un indexer « Generic Torznab » dans Prowlarr avec la même URL et la même clé.

---

## Ce qui se passe ensuite (tout seul)

**Envoi du catalogue** — toutes les 30 minutes, l'agent lit tes films et épisodes dans Radarr/Sonarr et envoie la liste au serveur. Seulement des métadonnées : titre, nom de release, taille, qualité. Aucun fichier ne quitte ta machine à ce moment-là.

**Préparation des torrents** — pour chaque fichier, le serveur a besoin d'un torrent :

- si le fichier est **encore dans un torrent de ton qBittorrent**, l'agent réutilise ce torrent : c'est instantané. Il le retrouve même sans historique Radarr/Sonarr (fichier importé par lien physique : c'est le même fichier sur le disque), et aussi quand l'épisode vient d'un **pack de saison** : c'est alors le pack d'origine qui est proposé à tes potes, sous son vrai nom, ce qui arrange Sonarr et cross-seed ;
- sinon, l'agent **lit le fichier pour calculer son empreinte** (« hachage »). C'est long la première fois : avec la limite par défaut de 100 Mo/s, compte environ 3 heures par To, donc plusieurs nuits pour une grosse bibliothèque. Ça tourne en fond ; tu peux monter la limite dans les réglages (un disque dur classique tient 150 à 250 Mo/s) ou la mettre à 0 pour aller au plus vite.

Tu peux suivre l'avancement sur le tableau de bord de l'agent, qui explique aussi pourquoi certains fichiers doivent être hachés. **Ce qu'un pote cherche ou demande passe en premier** : si quelqu'un veut un de tes films pas encore prêt, ton agent le traite avant le reste.

**Partage à la demande** — quand un pote demande un de tes fichiers et que personne d'autre ne l'a en partage, le serveur prévient ton agent, qui l'ajoute à ton qBittorrent :

- dans la catégorie **`potarr`** avec l'étiquette **`potarr`** (Radarr/Sonarr ne les voient donc pas) ;
- **directement depuis ta bibliothèque**, sans copie ni déplacement ;
- avec des limites de partage illimitées, et en « forcer le démarrage » pour ne pas rester bloqué dans la file d'attente de qBittorrent ;
- puis il le **retire après 7 jours sans activité** (réglable), sans toucher au fichier.

**Ajouter un titre depuis le site du serveur** — sur la fiche d'un film ou d'une série (ou d'une seule saison), le bouton « Ajouter à Radarr / Sonarr » passe par ton agent : il ajoute le titre à ton Radarr ou ton Sonarr avec le profil et le dossier choisis dans les réglages de l'agent, puis lance la recherche, qui trouve les releases de tes potes via potarr. Si tu préfères, l'agent peut passer par **Seerr** (Overseerr / Jellyseerr) à la place.

**Ce que tu télécharges chez tes potes** arrive dans ton qBittorrent comme d'habitude, et Radarr/Sonarr l'importent normalement. Comme le nom de release d'origine est conservé, cross-seed peut le reconnaître.

---

## Si l'assistant t'avertit d'une règle « supprimer le torrent et ses fichiers »

Dans qBittorrent, Options → BitTorrent → « Lorsque le ratio est atteint », l'action **« Supprimer le torrent et ses fichiers »** est dangereuse avec n'importe quel outil qui partage depuis ta bibliothèque.

L'agent s'en protège : il met **des limites illimitées sur chacun de ses torrents**, ce qui fait passer cette règle à côté (c'est testé). Mais si tu n'as pas une bonne raison de garder cette action, choisis plutôt « Mettre en pause » ou « Supprimer le torrent » (sans les fichiers).

---

## Le tableau de bord

Sur **http://IP:7677**, connecte-toi avec ton identifiant potarr. Tu y vois :

- l'état de Radarr, Sonarr, qBittorrent et du serveur ;
- combien de fichiers tu partages, combien sont prêts, combien restent à hacher ;
- ce qui est en partage en ce moment pour tes potes ;
- les dernières erreurs éventuelles.

Dans **Réglages** :

| Réglage | Par défaut | À quoi ça sert |
|---|---|---|
| Retirer un torrent après X jours sans activité | 7 | Ménage automatique dans ton qBittorrent |
| Hacher les fichiers absents de qBittorrent | oui | Le décocher rend ces fichiers invisibles pour tes potes |
| Débit maximal de lecture | 100 Mo/s | Pour ne pas saturer ton NAS pendant le hachage (0 = illimité) |
| Synchroniser toutes les X minutes | 30 | Fréquence d'envoi du catalogue |
| Ajouts depuis le catalogue | premier profil et premier dossier | Profil et dossier Radarr/Sonarr des ajouts faits depuis le site, ou passage par Seerr (à configurer d'abord dans Connexions) |
| Adresse de cet agent | remplie à l'installation | Le lien « Mon agent » sur le site du serveur |

Le thème (automatique, clair, sombre ou noir OLED) se choisit en haut à droite, sur l'agent comme sur le serveur.

---

## Questions fréquentes

**Est-ce que je dois laisser l'agent tourner tout le temps ?**
Oui, comme Radarr. S'il est éteint, tes fichiers restent dans le catalogue mais personne ne peut les récupérer chez toi tant qu'il ne revient pas.

**J'ai déjà le même film qu'un pote, en même qualité. Ça fait doublon ?**
Non : si c'est exactement la même release (même nom, même taille), vous partagez le même torrent et vos qBittorrent se complètent pour l'envoyer.

**Un fichier change (Radarr le remplace par une meilleure version) ?**
À la synchro suivante, l'ancien disparaît du catalogue, le nouveau est préparé.

**Je veux changer les dossiers partagés.**
Réglages → **Connexions** → Radarr ou Sonarr → **Tester**, coche ou décoche les dossiers, puis **Tester et enregistrer**.

**Est-ce que l'agent doit être accessible depuis Internet ?**
**Non, surtout pas.** L'agent appelle le serveur, jamais l'inverse. Laisse le port 7677 uniquement sur ton réseau local. Le seul port à ouvrir chez toi est celui de qBittorrent, comme pour n'importe quel torrent.

**J'ai oublié mon mot de passe.**
Demande à l'hébergeur du serveur : il supprime ton compte et t'envoie un nouveau code, puis tu refais l'assistant.

---

**Un service est en panne, ou son adresse a changé.**
Le tableau de bord donne la raison et un bouton **Retester**. Réglages → **Connexions** permet de modifier et tester Radarr, Sonarr, qBittorrent et l'adresse du serveur ; rien n'est enregistré si le test échoue.

## Mettre à jour

L'image `ghcr.io/matt-usk/potarr-agent:latest` est mise à jour à chaque version :

- Synology : Container Manager → Projet → potarr-agent → **Action → Construire** (il retélécharge l'image) ;
- Linux : `docker compose pull && docker compose up -d` ;
- ou automatiquement avec Watchtower, Dockhand, etc.

Ta configuration (dossier `config`) est conservée. La version en service s'affiche à côté du logo.

## Désinstaller ou tout recommencer

1. Dans qBittorrent, filtre sur la catégorie `potarr` et retire ces torrents **sans supprimer les fichiers** (ils pointent vers ta bibliothèque).
2. Arrête et supprime le projet (Container Manager) ou `docker compose down`.
3. Supprime le dossier `config` si tu veux repartir de zéro, puis relance. Dans l'assistant, laisse le code vide et reprends ton identifiant et ton mot de passe : ton compte et ta clé Torznab sont conservés.

Le dossier `config` contient tes réglages, chiffrés avec une clé générée au premier lancement et stockée à côté (`config/.secret`). Ne le partage pas.
