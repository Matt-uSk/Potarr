# Changelog

## v0.13.0
- Fiche d'un titre : filtrer les releases (en commun, pas chez moi, épisodes qui me manquent, mieux que ma version, seulement chez moi) et par membre. Rien ne change dans l'agent

## v0.12.1
- Catalogue : les affiches retrouvent leur apparence d'avant la 0.12.0, dont les styles de la page Stats débordaient sur elles
- Stats : libellés mieux coupés sur téléphone. Rien ne change dans l'agent

## v0.12.0
- Page « Stats » à la place d'« Activité » : une vue d'ensemble pour tout le groupe (catalogue commun, activité du moment, volume échangé) et un classement de qui partage le plus, puis Transferts, Demandes et Seeds comme avant. Rien ne change dans l'agent

## v0.11.2
- Administration → Membres : l'activité du tracker est comptée par membre, et non par membre et par torrent. Les clients partis sans prévenir ne sont plus comptés. Rien ne change dans l'agent

## v0.11.1
- Notifications : aide simplifiée pour l'option JSON. Rien ne change dans l'agent

## v0.11.0
- Port de qBittorrent : le serveur vérifie qu'il est joignable depuis Internet et l'affiche (Mon compte → Mon agent, accueil de l'agent, Administration). Pour un membre sur le réseau du serveur, l'agent d'un pote fait le test. Agents en 0.11.0
- Catalogue : filtre « Mieux que ma version », pour ce que tu as déjà mais qu'un pote a en meilleure résolution ; ces releases sont marquées sur la fiche
- Notifications (Mon compte → Notifications) vers Discord, ntfy ou un webhook JSON : agent hors ligne, dossier disparu, port fermé, téléchargement terminé

## v0.10.0
- Agent : « Se connecter avec le serveur », à activer dans Réglages → Sécurité. Ta session du serveur (passkey ou double authentification comprise) ouvre l'agent, sans deuxième code. Désactivé par défaut ; le mot de passe de l'agent reste valable. Serveur et agent en 0.10.0

## v0.9.1
- Clé Radarr/Sonarr régénérée sur le serveur : l'agent reçoit la nouvelle (serveur et agent 0.9.1) et rappelle de la recopier
- Serveur, Mon compte → Radarr / Sonarr : la passkey du tracker est visible, avec ce à quoi elle sert
- Agent, Réglages → Sécurité : on voit que sa double authentification est distincte de celle du serveur, et si celle du serveur est active
- Double authentification : recommencer l'activation sans avoir validé garde la même clé

## v0.9.0
- Assistant de l'agent, étape « Fichiers » : la vérification se lance toute seule et se répète, la page passe au vert dès que le docker-compose est corrigé
- Quand un dossier n'est pas visible, l'agent dit pourquoi (ligne manquante, dossier vide, mauvais dossier, bon fichier sous un autre chemin, droits) au lieu d'afficher un nom de film
- Une commande à copier et son résultat à coller : l'agent écrit les lignes exactes à mettre dans son docker-compose.yml, et remplit la correspondance de chemins de qBittorrent si besoin
- Même contrôle dans Réglages → Partage, et alerte sur l'accueil si un dossier disparaît après l'installation

## v0.8.1
- Les boutons Retour et Suivant du navigateur (et le geste du trackpad) marchent partout, sur le serveur comme sur l'agent ; revenir au catalogue retrouve l'endroit où tu étais
- Chaque fiche a sa propre adresse : elle survit au rechargement et peut s'envoyer à un pote

## v0.8.0
- Notes : TMDB sur chaque affiche et chaque fiche, Rotten Tomatoes sur les fiches de films (transmise par Radarr, agent 0.8.0), et tri « Mieux notés » qui tient compte du nombre de votes
- Casting sous les releases : un clic sur un acteur montre ses autres titres disponibles chez les potes, avec un lien vers sa filmographie TMDB
- Bande-annonce dans la fiche ; YouTube n'est contacté qu'au clic
- Après la mise à jour, les infos TMDB de tout le catalogue sont redemandées en arrière-plan

## v0.7.0
- Serveur : page « Activité » avec les transferts (qui a pris quoi, chez qui, quand, durée, vitesse), les demandes et les seeds. L'admin voit tout, chaque membre seulement ses propres échanges
- Agent : page « Historique » (seeds, téléchargements, ajouts, retraits, échecs), conservée après un redémarrage
- L'historique est gardé 90 jours, puis effacé automatiquement

## v0.6.1
- Fiche d'un film qu'un pote en ligne peut envoyer : « Télécharger cette release chez les potes » devient le bouton principal, et « Ajouter à Radarr » devient « Laisser Radarr choisir »
- Explications raccourcies en bas des fiches

## v0.6.0
- Fiches : bouton « Télécharger cette release », qui prend exactement la version d'un pote. L'agent ajoute le titre si besoin et fait télécharger la release par Radarr ou Sonarr, qui l'importe donc normalement
- Si Radarr ou Sonarr ne la trouve pas dans ses indexeurs, l'agent la dépose dans qBittorrent, dans la catégorie qu'il surveille
- Séries : seuls les épisodes de la release sont suivis
- Correction : ajouter une seule saison d'une série absente de Sonarr pouvait ne rien chercher
- Les agents doivent être en 0.6.0 pour ce bouton

## v0.5.0
- Serveur : connexion par passkey (Touch ID, Face ID, Windows Hello, clé de sécurité, gestionnaire de mots de passe), à ajouter dans Mon compte → Sécurité
- Une passkey remplace le mot de passe et le code à 6 chiffres ; le mot de passe reste valable en secours
- En retirer une ferme les autres sessions ouvertes
- Demande que l'adresse publique du serveur soit un nom de domaine en HTTPS

## v0.4.0
- Double authentification (facultative) sur le site du serveur et sur l'agent : code à 6 chiffres d'une application, QR code, 8 codes de secours à usage unique
- Le code est aussi demandé pour rattacher un agent à un compte existant
- L'activer ou la couper ferme toutes les autres sessions ; 10 codes faux bloquent les essais pendant 10 minutes
- L'admin peut retirer la 2FA d'un membre qui a perdu son téléphone et ses codes

## v0.3.13
- Agent : Seerr se règle dans l'onglet Connexions, avec les autres services ; l'onglet Ajouts garde seulement la case pour y faire passer les ajouts

## v0.3.12
- Catalogue : tri par taille, plus petits d'abord
- Tri par taille : un titre que plusieurs potes ont n'est plus compté plusieurs fois

## v0.3.11
- Agent, qBittorrent 5.2 et plus : la connexion par utilisateur et mot de passe fonctionne (elle répondait « identifiants refusés » même avec les bons)
- Agent, qBittorrent récent : le lancement du seed pouvait échouer, car de nouveaux paramètres sont obligatoires
- Une adresse qui n'est pas celle de qBittorrent est signalée comme telle, au lieu de « identifiants refusés »

## v0.3.10
- Une release dont l'agent est éteint, ou dont le qBittorrent est en panne, est annoncée avec 0 source : Radarr et Sonarr en prennent une autre au lieu de rester bloqués à 0 %
- Fiches : les releases indisponibles sont marquées « hors ligne », avec la dernière fois où l'agent a été vu
- Si une source s'éteint pendant un téléchargement, les autres potes qui ont la même release sont sollicités sans attendre
- Un agent est affiché hors ligne après 5 minutes de silence au lieu de 15

## v0.3.9
- Fiches : bouton « Ouvrir dans Radarr » ou « Ouvrir dans Sonarr » pour les titres que tu as déjà
- Agent : adresse à utiliser pour ces boutons, dans Réglages → Général (facultatif)
- Serveur et agent ouverts sur la même adresse IP : se connecter à l'un ne déconnecte plus de l'autre (il faudra se reconnecter une fois)

## v0.3.8
- Vérification des mises à jour : une pastille en haut de page prévient quand une nouvelle version est sortie, et l'onglet « Informations » donne la commande à lancer
- Sur le serveur, l'admin est prévenu pour le serveur, chaque membre pour son propre agent
- La vérification interroge GitHub toutes les 6 heures au plus ; `UPDATE_CHECK=0` dans le `docker-compose.yml` la coupe
- « Nouveautés » ouvre la page des versions sur GitHub

## v0.3.7
- Réglages rangés en onglets : « Mon compte » et « Administration » sur le serveur, « Réglages » sur l'agent
- Nouvel onglet « Informations » des deux côtés : version, changelog, GitHub et Ko-fi

## v0.3.6
- Fiche d'une série déjà chez toi : plus de bouton « Ajouter toute la série » ; s'il te manque des épisodes que tes potes ont, un bouton propose de chercher seulement ceux-là
- Une saison que tu as dans une autre release n'est plus proposée à l'ajout
- Agent : pour une série déjà dans Sonarr, seuls les épisodes diffusés et sans fichier sont suivis et recherchés ; ceux que tu as ne sont plus touchés

## v0.3.5
- Fiches : liens vers la bande-annonce (YouTube, dans la langue des fiches, sinon en anglais), vers TMDB et vers le Seerr du membre
- Agent : l'adresse de Seerr peut être renseignée seule, pour le lien, sans faire passer les ajouts par lui

## v0.3.4
- Serveur : le catalogue utilise toute la largeur de la fenêtre, avec autant d'affiches par ligne que possible
- Serveur : curseur « Taille des affiches », mémorisé sur chaque appareil
- Serveur : option dans « Mon compte » pour masquer le bandeau « Ajoutés récemment » ; il montre maintenant 24 titres

## v0.3.3
- Serveur : le nom du serveur s'affiche à côté du logo et dans l'onglet du navigateur
- « Ajoutés récemment » reste visible quand un filtre est actif ; seule une recherche, ou les pages suivantes, le masque
- Le catalogue s'ouvre toujours en page 1 (la page reste gardée au retour d'une fiche)
- Après une mise à jour, l'ancienne interface n'est plus servie par le cache du navigateur ou du proxy

## v0.3.2
- Agent : nouvelle section « Connexions » dans les réglages, pour modifier et retester Radarr, Sonarr, qBittorrent et l'adresse du serveur, et changer les dossiers partagés, sans refaire l'assistant
- Agent : la raison d'une panne est affichée (connexion refusée, délai dépassé, identifiants…), avec un bouton « Retester » ; nouvel essai chaque minute tant qu'un service est en panne
- Agent : la préparation se met en pause quand qBittorrent ne répond pas, au lieu de hacher pour rien
- Agent : la liste des fichiers de qBittorrent est conservée entre deux redémarrages, pour ne plus le surcharger au démarrage

## v0.3.1
Correctif de sécurité, mise à jour recommandée pour le serveur et les agents.
- **Agent** : un torrent n'est plus démarré sur un fichier de la bibliothèque que s'il est vérifié à 100 % exactement. Avant, un fichier presque identique (99,99 %) pouvait être complété, donc réécrit, par qBittorrent
- **Agent** : le reste d'un essai interrompu n'est plus jamais redémarré
- Connexion, inscription et codes d'invitation : 10 échecs par adresse et par 10 minutes
- Changer son mot de passe ferme toutes les autres sessions (reconnexion nécessaire après cette mise à jour)
- En-têtes de sécurité (CSP, anti-iframe…), cookie réservé à HTTPS quand le site est en HTTPS
- Requêtes trop volumineuses refusées avant connexion
- Torrents et catalogues des membres contrôlés plus strictement (chemins, caractères de contrôle, imbrication)
- Administration : alerte si le serveur est derrière un proxy avec `TRUSTED_PROXIES=0`
- Corrigé : téléchargement impossible d'un torrent au nom non latin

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
