# CLAUDE.md

**La Bataille de France** : jeu vidéo open source de reconquête de la France face aux zombies, en 2030. Le projet est en phase de **conception** : le gros du travail est dans la documentation, pas dans le code.

## Langue

- Le projet est français : conversations, documentation et commentaires en **français**.
- Noms de fichiers en ASCII, en minuscules avec des tirets (`tireur-de-precision.md`). Les fichiers d'index sont en majuscules (`UNITS.md`, `SYSTEMES.md`).

## Organisation

- `README.md` : carte locale des dépôts (hors dépôt).
- `BETA1.md` : liste locale (hors dépôt) du travail sur la beta 1 ; la tenir à jour (cocher, ajouter) à chaque étape.
- `.claude/` : ce fichier, les skills et les agents de Claude Code (dépôt `labatailledefrance/agent`).
- `documentation/README.md` : vision du jeu (scénario, gameplay, exigences).
- `documentation/OPEN-PROBLEMS.md` : problèmes techniques et de conception, avec identifiants (A-01, G-03…) et statuts (Ouvert, Piste, Prototype, Décidé).
- `documentation/game-elements/` :
  - `units/UNITS.md` : index et décisions de conception des unités ; une fiche par unité dans `units/<catégorie>/`.
  - `resources/RESOURCES.md` : liste commune des ressources (carburants, munitions, vivres…).
  - `systemes/SYSTEMES.md` : règles de simulation transverses (monde, tiles, combat, logistique…).
  - `zombies/ZOMBIES.md` : comportement des zombies.
  - `constructions/CONSTRUCTIONS.md` : constructions possibles.
  - `locations/LOCATIONS.md` : index des lieux d'intérêt (CTM, FOB Ouessant, centrales, barrages, bases aériennes, gares, ports, mairies, poches de survivants, bases et dépôts militaires, raffineries, usines d'armement, hôpitaux, eau potable), une fiche par type de lieu ; chaque catégorie et chaque couche dynamique a son interrupteur sur la carte (C-02).
  - `assets/ASSETS.md` : liste des assets à trouver (modèles 3D, animations, sons, icônes), avec priorité et statut ; pas de génération par IA des modèles.
- `prototypes/` : prototypes techniques jetables, un sous-dossier par prototype ; la liste (P-00 à P-26) est dans `prototypes/README.md` ; P-24 à P-26 restent en local, non versionnés : leurs enseignements vont dans `OPEN-PROBLEMS.md`. Pour en démarrer un : skill `nouveau-prototype`.
- `documentation/developpement/DEVELOPPEMENT.md` : dépôts du code, standard, pipelines, déploiement.
- Code de la beta 1, sur l'architecture de P-24 (un dépôt chacun) :
  - `.github/` : CONTRIBUTING, SECURITY, modèles d'issues, **workflows réutilisables** (rust, securite, codeql, dco, image, chart, binaire), tagués (v2.4.0) et épinglés par SHA dans chaque dépôt ;
  - `beta1-common/` : bibliothèque partagée (geo, codec, protocol et handshake sur FINGERPRINT calculé par `build.rs`, rng, formats des tiles, du graphe routier, de la carte et des lieux, catalogue et affichage envoyés au handshake, emprise des constructions), fuzzée ; les autres dépôts l'épinglent sur un même tag ;
  - `beta1-server/` : serveur Bevy sans rendu à 20 Hz, WebSocket, `--determinism` vérifié en CI à 1 et 16 threads ; plugins par domaine, contenu de base en mod `base` dans `mods/base/` (E-02, F-01, F-03) ;
  - `beta1-client/` : client natif Linux (Bevy, Vulkan), binaire signé publié en release sur un tag ; aussi bibliothèque (module `hote`, `Mode::Editeur`) embarquée par l'éditeur : un changement de cette API se suit dans `beta1-editor` ;
  - `beta1-datachain/` : chaîne de données, portée de P-07 et P-26 : tiles, graphe routier, carte, lieux, météo ; lancée en Job `datachain` (et CronJob `meteo`) par le chart `game` ;
  - `beta1-assets/` : manifeste des assets tiers (lockfile : URL, SHA-256, licence) et outil `assets` (téléchargement, vérification, conversion : Blender pour les maillages, Rust pour le reste), portés de P-24 à P-26 ; lancé en Job `assets` par le chart `game` ; le manifeste deviendra l'`assets.toml` du mod `base` (F-03) ;
  - `beta1-helm/` : chart `game`, installé sur srv (namespace `labatailledefrance`).
  - `beta1-editor/` : éditeur de scénario (Bevy, egui) : on pose les objets du catalogue sur le relief, il écrit le TOML du scénario d'un mod ; embarque le client comme bibliothèque (module `hote`, `Mode::Editeur`), se connecte au serveur de jeu ; binaire signé publié en release sur un tag, proposé sur le site (page Contribuer) ; en local, `editer.sh` à la racine (hors dépôt : serveur de jeu et données en local sur le mod du fichier).
- `website/` : site vitrine (Vite, React, TypeScript ; polices VT323 et Jersey 10 (titres) depuis Google Fonts), publié par la CI sur GitHub Pages au domaine racine `labatailledefrance.fr` ; `srv.labatailledefrance.fr` porte le serveur et ses données (`/ws`, `/tiles/`, `/assets/`, `/publications.json`), le reste renvoie au site, qui propose le téléchargement du client et de l'éditeur de scénario.
- `data/` : données brutes (`sources/`) et générées (`generated/`), non versionnées.
- `.worktrees/` : copies de travail (git worktrees), une par dépôt (voir « Façon de travailler »).

La racine du projet n'est **pas** un dépôt git ; ne pas l'initialiser. Chaque sous-dossier versionné est un dépôt **public** de l'organisation, du même nom (`.claude/` est [`labatailledefrance/agent`](https://github.com/labatailledefrance/agent)). Le `README.md` de la racine et `BETA1.md` ne sont dans aucun dépôt.

## GitHub

- Organisation **`labatailledefrance`** (via `gh`). Les dépôts y sont créés **au besoin**.
- **Commits signés** avec la YubiKey de l'utilisateur (clé GPG `E9F8ED1DC0CD00CE`, configuration globale `commit.gpgsign = true`) : ne jamais désactiver la signature dans un dépôt. Chaque commit demande le PIN ou un contact sur la clé ; si la signature échoue, s'arrêter et prévenir l'utilisateur, sans commiter en clair.
- **`main` protégée partout** (ruleset « main protégée ») : une branche par changement, `git commit -s -S` (Signed-off-by et signature), PR, CI verte, fusion en **squash** (`gh pr merge --squash`, GitHub signe le commit). **Jamais de push direct sur `main`**, documentation comprise.
- Les workflows des contributeurs extérieurs attendent une approbation.

## Façon de travailler

Une seule session de Claude Code, lancée depuis la racine, travaille sur tous les dépôts.

- **Worktrees** : ne jamais travailler dans les clones de la racine, qui restent sur `main` (lecture, `jouer.sh`, `editer.sh`). Un worktree par dépôt dans `.worktrees/<dépôt>` (`git -C <dépôt> fetch && git -C <dépôt> worktree add ../.worktrees/<dépôt> -b <branche> origin/main`), gardé d'une tâche à l'autre pour garder son `target/` (`git switch -c <branche> origin/main`) ; jamais dans le scratchpad, vidé au redémarrage.
- **`BETA1.md`** : à la fin d'une tâche, cocher sa ligne et y noter ce qui reste. Toujours par Edit, jamais réécrit en entier.
- **Protocole** : serveur et client avancent ensemble : un tag de `beta1-common` qui change le fingerprint impose de suivre dans le serveur et le client ; les deux PR sont fusionnées, puis déployées ensemble avec une release du client. L'éditeur (`beta1-editor`) passe ensuite à ce client (PR, puis release).
- **Déploiement** sur srv (`helm upgrade`) **seulement sur demande de l'utilisateur** : le monde repart de zéro.
- **Essais locaux** : serveur de jeu sur le port 7425, données sur 8000 (`jouer.sh --local`).
- Chaque commit demande un contact sur la YubiKey : le moins de commits possible.

## Règles du code (beta 1)

Détail et justification : `documentation/developpement/DEVELOPPEMENT.md` et `.github/CONTRIBUTING.md`.

- Code en français, **termes techniques en anglais** (handshake, encode, Reader, broadcast, `--listen`…).
- Rust édition 2024, chaîne fixée par `rust-toolchain.toml` ; **pas d'`unsafe`** (`unsafe_code = "forbid"`) ; clippy `-D warnings` ; rustfmt (`max_width = 120`).
- **Dépendances** : versions exactes (`=x.y.z`), dernière version publiée (pas de délai d'attente : règle des deux semaines abandonnée le 2026-12-02), licence compatible AGPL (`cargo deny`). Images et charts tiers : **dhi.io** d'abord, toujours **par digest**. Actions GitHub épinglées par SHA.
- **Déterminisme** : même hash d'état quel que soit le nombre de threads ; tout calcul en tâche de fond rend son résultat à un tick fixé.
- **Organisation du serveur** : un plugin Bevy par domaine (n'écrit que ses composants, communique par messages), phases ordonnées dans `app.rs`, détection d'ambiguïté en erreur ; tout ce qui décrit le jeu est en TOML dans des mods (`mods/base/`), le comportement en Rust (E-02, F-01).
- **Déployer** : `cosign verify` (cosign ≥ 3 ; celui de la distribution ne lit pas les signatures) du chart et des digests d'images publiés par la CI, puis sur srv `KUBECONFIG=/etc/rancher/k3s/k3s.yaml helm upgrade game oci://ghcr.io/labatailledefrance/charts/game …` (commande complète dans le README de `beta1-helm`). Une mise à jour du serveur remet le monde à zéro (H-01) ; si le protocole change, publier en même temps une release du client (tag `v*` de `beta1-client`). P-26 ne tourne plus sur srv (namespace supprimé le 2026-11-27) ; ses fichiers restent dans `/srv/zombie-p26`.

## Conventions de documentation

- **Fiches d'unités** : même structure partout. Identité, Versions, Postes, Ordres possibles (ordres propres à l'unité), Armement, Équipement, Besoins logistiques, Mobilité, Interactions, Face aux zombies, Décisions, Questions ouvertes.
- **Pas de chiffres** pour les statistiques de jeu : niveaux qualitatifs (faible / moyen / élevé). Les chiffres viendront plus tard, dans le catalogue TOML de `beta1-server` (E-02), jamais dans les fiches.
- **Ressources** : dans les fiches, utiliser exactement les noms de `RESOURCES.md`.
- **Exactitude** : les informations sur l'arsenal réel dont on n'est pas sûr sont marquées « à vérifier ».
- **Liens** : relatifs, entre fichiers `.md` d'un **même dépôt**. D'un dépôt à l'autre, URL GitHub complète (`https://github.com/labatailledefrance/<dépôt>/blob/main/<chemin>`). Pas de lien vers `data/` (non versionné) ni vers `CLAUDE.md` : chemin en texte. Après une modification de structure, vérifier qu'aucun lien n'est cassé (skill `verifier-liens`).

## Traitement des décisions

L'utilisateur répond souvent aux questions ouvertes **en bloc**, sous la forme `Fiche / - Question ?: Réponse`. Pour les reporter : skill `traiter-decisions` ; après une série de décisions, l'agent `relecteur-coherence` cherche ce qui les contredit encore.

Quand on propose des questions à l'utilisateur, les donner dans ce même format pour qu'il puisse y répondre en bloc.

## Décisions structurantes (à respecter)

- **Nom du jeu** : « La Bataille de France » ; domaine `labatailledefrance.fr`, organisation GitHub `labatailledefrance`.
- Monde à l'échelle **1:1**, métropole et outre-mer seulement, **sans les TAAF, Clipperton ni le Pacifique** (Nouvelle-Calédonie, Polynésie française, Wallis-et-Futuna, hors des données de l'IGN) ; le reste du globe est affiché en gris. Les navires naviguent réellement sur toutes les mers (G-01).
- **Temps réel**, sans accélération ; si le calcul ne suit plus, le temps ralentit sous ×1 pour tous (A-02).
- **Multijoueur seulement** : une seule partie officielle, sur un serveur unique qui fait autorité, en WebSocket seul (`srv.labatailledefrance.fr`, pile native Kubernetes : ingress Traefik, qui filtre les abus ; tiles et assets servis par nginx, image `donnees` ; le reste de l'hôte renvoie au site) ; monde persistant ; remise à zéro décidée par l'administrateur, et **toute mise à jour du serveur remet le monde à zéro** (pas de migration) ; instantané toutes les 5 min (A-12, A-13, H-01, H-07).
- **Client natif Linux** (Bevy, Vulkan, plusieurs threads) ; le navigateur (WebAssembly, WebGPU) est **abandonné** (2026-11-30) ; Linux x86_64 seulement pour commencer, releases GitHub signées (cosign) et attestées (SLSA) ; il affiche et envoie des ordres, il ne simule rien ; cache permanent dans `cache/` à côté de l'exécutable (F-01, F-04, H-06).
- **Pas de compte** (pour le moment), anonymat total ; **tout le monde commande tout**, sans verrou, le dernier ordre l'emporte (« le joueur » = n'importe quel joueur) ; **pas de pilotage manuel** : on commande une unité, même seule, par des ordres, jamais au clavier ; un seul ordre à la fois (un ordre de groupe remplace ceux des membres) ; l'unité choisit ses cibles, pas de micro-management, sauf missions de feu sur zone, destructions d'infrastructure et frappes votées, ordonnées par le joueur (D-02) ; actions irréversibles (nucléaire, frappe sur un barrage, liste close) soumises au **vote des joueurs connectés** (majorité, une voix par adresse IP) (H-02 à H-04).
- Objectif de **1 000 joueurs simultanés** sur 1 Gbit/s, sans CDN (H-05).
- Données géographiques : **IGN** (BD TOPO, RGE ALTI) en priorité, OpenStreetMap en complément. Tiles **précalculées par le projet** (chaîne en Rust, un processus par département) installées sur le serveur, téléchargées par le client à la demande et gardées en cache (H-06) ; relief en nœuds de 2 m (B-01, P-07), de 1 m à partir de P-26, depuis le **RGE ALTI 1 m** seul (5 m en secours) : **pas de LiDAR HD** (B-01).
- **Positions** : tile (zone de projection, ix, iy) + position locale f32 centrée ; ECEF f64 pour les navires en mer ; rendu relatif à la caméra, recalé au-delà de 5 km ; ticks en u64 (dates relatives compactes en u32 modulaire), shaders nourris de phases (C-01).
- **Tiles et assets dans le chart `game`**, un seul namespace : un Job `datachain-<hash>` (pas un hook Helm) remplit la PVC `tiles` depuis la PVC `sources`, un Job `assets-<hash>` la PVC `assets` (`sources/` → `publications/<id>/`), toutes gardées à la désinstallation ; le serveur de données (nginx, image `donnees`) les sert, le serveur lit les tiles ; publications adressées par leurs entrées (digest de l'image, qui contient le manifeste, et zones), terminées par `MANIFESTE` et `COMPLET` ; un Job ne refait rien si la sienne existe ; seul `/publications.json`, écrit par le chart, change ; seuls ces Jobs et le CronJob `meteo` sortent du cluster (DNS puis 443) ; mods d'un opérateur sur la PVC `mods`, listés dans `mods.liste` (H-06, F-03).
- **Bâtiments générés au chargement** depuis la BD TOPO, jamais stockés ; porte, toit, matériaux et usage rangés par la chaîne (quelques octets par bâtiment), façades dessinées par le shader, styles régionaux par département en TOML dans `base` (hash d'affichage) ; rendu en morceaux fusionnés de 250 m ; monuments, bâtiments de scénario et dégâts initiaux = **surcharges des tiles** déclarées dans les mods (remplacer, ajouter en WGS84, supprimer, endommager), appliquées par le serveur au chargement ; la chaîne ignore les mods (B-02, G-06, P-08).
- **Recherche de chemin routière** : graphe national unique, CCH (ordre calculé par la chaîne, une métrique par classe d'itinéraire, personnalisation partielle après une coupure), replanification en tâche de fond ; sens uniques respectés sur les seules chaussées séparées ; un pont du jeu = une traversée (tabliers regroupés) (A-07, B-03, P-09).
- **Simulation par tiles** d'environ 1 km : actives, inertes ou sûres. Pas d'**auto-résolution** des combats, sauf à l'intérieur d'un bâtiment (contenant, intérieur non simulé, B-02).
- **Direction artistique au niveau de Project Zomboid** (« low-poly » = ce niveau : modèles et arbres détaillés, textures peintes, **jamais de formes à facettes**) ; effets (feu, fumée, braises) en planches animées au niveau de Factorio ; assets existants ou modélisés par le projet, **pas de modèles générés par IA** ; **passe pixel art** plein écran légère (pixel de 1, palette à 60 %, contours) sur des maillages, sans Gaussian splats, **à revoir** (E-01, P-24).
- **Météo réelle** (données ouvertes de Météo-France, ARPEGE sans jeton, CronJob `meteo` sur l'image de la chaîne, ingérée à tick fixé ; `meteo.actif=false` : météo calme) et **marées** calculées depuis FES2022, prévisibles (annuaire, lune) : on planifie sur les marées à des semaines, sur la météo à quelques jours ; la météo agit sur le feu, la mer, l'aviation, la vue, la mobilité et les besoins ; cycle jour-nuit réel (A-11).
- **Carte et lisibilité** : vue simplifiée en carte d'état-major (une projection par territoire, puis le globe) ; lieux affichés sur la carte et le globe, un bouton par catégorie ; bâtiments transparents devant les unités, silhouettes à travers les murs (C-02, C-03, C-06).
- **Commandement et IA** : échelons réels dans le catalogue, jusqu'au régiment (la brigade n'est pas commandable), un ordre à un échelon est décomposé par l'IA du chef ; un ordre est un état désiré que l'unité poursuit (boucle de réconciliation, réflexes par scores d'utilité) ; sans ordre, elle tient sa position et se défend ; alertes communes, sans résumé du front (D-01 à D-04).
- **Limites du monde** : frontières terrestres infranchissables, sans zombie entrant ; les zombies ne vont pas en mer au-delà de l'estran (outre-mer et navires au mouillage = refuges) ; relief modifiable (cratères, fossés, talus) en différences dans le fichier de la tile (G-01, G-02, B-05).
- **État initial** : infrastructure intacte mais à l'arrêt, dégâts sur liste posée dans le scénario avec l'éditeur (surcharges, B-02), stocks militaires partiels ; force d'invasion décrite dans le mod `base`, issue de l'armée actuelle réorganisée (corps de reconquête, division de débarquement, division de reconquête blindée, une brigade de garnison ; brigades stationnées à La Réunion et en Guyane, mais toute la force au large de la Normandie au départ (provisoirement, tant que les navires ne sont pas simulés, une tête de pont à Utah Beach : un exemplaire de chaque véhicule, un groupe de combat, un dépôt de F-34), en plus de la **FOB Ouessant**, île déjà tenue (hélicoptères, deux Rafale C dont un aux AASM incendiaires, arme fictive, hôpitaux de campagne, dépôt avancé), les autres îles restant zombifiées ; seule la brigade portuaire tient un port, seul le régiment de chemin de fer une gare et ses voies) ; **tous les commandements au-dessus de la brigade siègent à Saint-Martin**, simple décor (ni lieu ni cible) (organigramme arrêté à la brigade, sur le site : `website/src/organigramme/`) (G-06).
- **Efficacité réaliste** de l'arsenal face aux zombies : c'est voulu.
- **Feu** : la végétation brûle par cases de 2 m (intacte, en feu, brûlée), seules les cases en feu coûtent ; propagation en temps d'arrivée (une file triée par tick, déterministe), combustibles en TOML dans `base`, vent, humidité et pluie réels ; les zombies s'y enflamment et le propagent, la fumée les attire (A-06).
- **Constructions** : un élément à la fois, posé en chantier (le seul ordre possible sans unité), accroché aux voisins ou empilé ; les bâtisseurs envoyés bâtir une zone y choisissent eux-mêmes leur chantier ; matériaux pris au dépôt à portée, terre sur place ; bâtie, une construction ferme le passage des cases de 2 m de son emprise (copie du terrain de la tile) et coupe la vue au-dessus de 1,8 m (sauf le filet de camouflage, franchissable et sans coupure de vue au sol) ; même géométrie au serveur et au client (`beta1-common`, module `emprise`) ; le scénario peut en poser déjà bâties (type, position, cap, empilement), sans coût ni chantier (G-06).
- **Logistique complète** : tout ce qui est consommé est produit, transporté et livré. Exception : les ressources que la France ne peut pas produire sont fournies par des pays non spécifiés, ajoutées aux stocks des ports d'outre-mer environ toutes les deux semaines (livraison non simulée), puis transportées par le joueur (G-03). Beta 1 : cargaison en **lots** (ni caisses ni palettes), une ressource par variante de munition, comptée au coup ; fret pour les seuls véhicules à charge utile (citerne à part) ; munitions refaites sans ordre à l'arrêt près d'un dépôt ou d'un véhicule logistique ; décharger hors dépôt crée un dépôt au sol ; les corps sont une ressource (D-05).
- **Scénario** : métropole entièrement zombifiée (rares poches de survivants), sauf Ouessant, tenue par l'armée (FOB Ouessant) ; environ 10 M d'humains en outre-mer ; les civils de métropole sont des **colons** débarqués par les ports reconquis (A-10, A-15). Aucune condition de victoire (G-07).
- **Pas de politique** simulée ; l'arme nucléaire est utilisable.
- Jeu **100 % open source**, code en **Rust portable**, sous licence **AGPL-3.0-or-later** ; documentation sous **CC-BY-SA-4.0** ; contributions sous DCO (F-05).
- Moteur **Bevy** : serveur sans rendu (simulation sur l'exécuteur multi-thread), client complet en natif Linux (Vulkan, plusieurs threads). Données mises à jour ensemble groupées dans un même composant ; taille de lot minimale sur toute requête parallèle ; états fréquents en champs, marqueurs réservés aux changements rares (F-01, F-02).
- **Tâches de fond à tick fixé** : tout calcul asynchrone (chemins, flow fields) rend son résultat à un tick fixé à son lancement, que le tick attend ; les tâches de fond ne cassent plus le déterminisme (A-12, P-24).
- **Code du jeu** : les dépôts `beta1-*` suivent l'architecture de P-24 (bibliothèque commune carte + protocole, binaires serveur et client, protocole binaire écrit à la main, file d'envoi bornée par client) ; on y porte P-26, module par module. Zombies individuels jusqu'à ~1 km de la caméra, carte de densité au-delà ; objectif 60 ko/s par client (F-01, H-05, P-24).
- **Données du jeu en TOML** : un fichier par objet, dans des mods (contenu de base = mod `base`, `beta1-server/mods/base/`, à la Factorio), validation stricte au démarrage (`--check` en CI), compilées en `Catalogue` indexé par entiers, hash dans le hash d'état, envoyé au client au handshake, JSON Schema versionné et vérifié en CI ; pas de rechargement à chaud ; textes en clés de traduction Fluent, français seul (E-02, E-05) ; un instantané d'un autre hash de catalogue n'est pas repris (A-13).
- **Éditeur de scénario** (`beta1-editor`, 2026-12-03) : le scénario d'un mod (dont `base`) s'écrit en posant les objets à l'écran ; le TOML reste la source de vérité, réécrit sans perte (`toml_edit`) ; catalogue et modèles pris au serveur de jeu (srv, ou un serveur local sur le mod du fichier), ni zombies ni unités vivantes ; releases signées, proposées sur le site ; un véhicule posé seul est un groupe d'un membre (membre par membre avec l'organigramme, D-01) ; format à venir : `cap` en degrés (0 = nord, sens horaire) des groupes (la formation tourne avec) et aéronefs, constructions bâties au départ (`[[scenario.constructions]]`, sans coût ni chantier ; sur une case occupée : refusée au démarrage, jamais décalée ; un dépôt bâti porte ses stocks, `[[scenario.depots]]` reste pour les dépôts sans modèle) ; tente, abri modulaire, filet de camouflage (franchissable, sans coupure de vue au sol) et sacs de sable sont des constructions, sans genre « décor » ; mobilier urbain semé par le client, comme les arbres ; ensuite monuments (fichier de surcharges du mod), bâtiments de scénario et dégâts (dans le scénario) (B-02), puis poches de survivants sur un bâtiment de la BD TOPO ; poches et FOB envoyées au client par le serveur, retirées de la chaîne (C-02) (F-03, G-06).
- **Mods de données seulement** (`mod.toml`, ordre par dépendances, fournis par une PVC ; la partie officielle ne charge que `base`), pas de code de mod chargé à l'exécution ; un mod est un **dossier autonome, assets compris** (`assets.toml` : fichier du dossier ou source externe, licence déclarée ; liste de licences imposée à `base` seul, hors de laquelle un asset n'entre qu'avec l'autorisation de son auteur (`LicenseRef-autorisation-auteur`, F-05) ; identifiants préfixés par le mod), assets publiés par hash par le Job `assets`, rendus Blender mis en cache par leurs entrées (refaits seulement quand ils changent) ; assets faits par le projet sous CC-BY-SA-4.0 et servis par le nginx des données, **hors du hash d'état** (hash d'affichage) ; le projet ne redistribue aucun asset tiers, les moddeurs si ; un mod de comportement est un fork. **Pas de sandbox de sécurité** : ce n'est pas un objectif. Les mods ne tournent que côté serveur (F-03).
- Références (F-02) : **serveur** `srv.labatailledefrance.fr` (EPYC 7351P, 16 cœurs / 32 threads, 128 Go, 2 × 8 To HDD en RAID 0, 1 Gbit/s, k3s + Traefik) pour le budget de simulation ; **client** et mesure des prototypes : Ryzen 7 5700X, 32 Go de DDR4, RTX 3060 12 Go.

## Utilisateur

DevSecOps / RSSI, sans expérience du jeu vidéo. Expliquer les notions de développement de jeu avec des analogies tirées de l'infrastructure, des systèmes distribués ou de la sécurité. Donner des recommandations franches plutôt que des listes d'options.
