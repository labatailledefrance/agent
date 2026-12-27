---
name: revue-avant-pr
description: Revue d'analyse d'une branche avant sa PR, dans un dépôt Rust du jeu (beta1-common, beta1-server, beta1-client, beta1-datachain, beta1-assets, analyse) : mesurer ce que les changements touchent avec l'outil analyse, se remettre en question sur l'implémentation, corriger, et résumer la revue dans la PR. À lancer avant chaque `gh pr create` d'un dépôt Rust, sans exception.
---

# Revue d'analyse avant la PR

Le code de la beta 1 s'écrit en sessions successives, chacune sans vue d'ensemble : il s'additionne au lieu de converger. La revue redonne cette vue, à l'endroit touché, **avant** que la PR parte. Elle ne se saute pas, même pour une PR « petite » : c'est sur les petites que la dérive passe.

## 1. Mesurer

Depuis la racine, la branche commitée ou non :

```
analyse/target/release/analyse revue <dépôt> -o /tmp/revue.md
```

(Si le binaire manque ou date, prendre celui que la CI d'`analyse` publie, rien ne se compile en local : `gh run list -R labatailledefrance/analyse --branch main -L 1`, puis `gh run download <run> -R labatailledefrance/analyse -n analyse-linux-x86_64 -D analyse/target/release`, et `chmod +x`.) La commande réindexe le dépôt si besoin, puis rend :

- les fichiers et fonctions touchés, avec leur taille et le nombre de PR passées sur chaque fichier ;
- les fonctions touchées au-delà du seuil d'`analyse.toml` ;
- les fonctions touchées difficiles à lire (complexité cognitive), et ce qu'elles étaient avant la branche : une valeur qui monte est un cas de plus ajouté au lieu d'être extrait ;
- les **appels directs vers d'autres domaines** depuis les fonctions touchées ;
- les cycles de modules qui passent par un module touché ;
- les données d'autres domaines écrites par les systèmes touchés ;
- les fonctions touchées qui ressemblent à d'autres ;
- le verdict des règles d'architecture (`analyse regles`, celui de la CI) ;
- les questions à se poser.

Pour un changement de protocole qui touche plusieurs dépôts, une revue par dépôt.

## 2. Se remettre en question

Lire le rapport en entier et répondre honnêtement à chaque question, pour ce changement :

1. Ce code est-il à sa place ? Chaque **appel direct vers un autre domaine** listé : un message, ou une fonction pure dans un module commun, serait-il mieux ?
2. Une **fonction semblable** existe-t-elle ? Chercher (`analyse appelants`, `grep`) avant de garder une nouvelle fonction.
3. Une **fonction longue** touchée : le cas ajouté devrait-il en être extrait ? Une fonction de la dette qu'on touche, c'est le moment de la réduire.
4. Un **nombre du jeu** écrit en Rust au lieu du TOML du mod `base` (E-02) ? Une durée en ticks sans `TICKS_PER_SECOND` (`crate::app::secondes` dans le serveur) ?
5. Une **donnée d'un autre domaine** écrite ? Le domaine propriétaire devrait l'écrire lui-même, sur un message.
6. La **décision** suivie (identifiant d'`OPEN-PROBLEMS.md`) est-elle citée là où le code la fait ? Le code la fait-il vraiment, ou une version plus facile ?
7. **Déterminisme** : même hash à 1 et 16 threads ; tâches de fond rendues à un tick fixé.
8. Qu'est-ce qui deviendrait faux si la cadence, le nombre de joueurs ou la taille du monde changeait ?
9. Si ce module était réécrit aujourd'hui, l'écrirait-on ainsi ? Sinon, quel petit pas l'en rapproche **dans cette PR** ?

## 3. Corriger

Ce que la revue montre et qui se corrige dans le périmètre de la PR se corrige maintenant, puis la revue se relance. Ce qui dépasse la PR va dans `TODO_FIX.md` (racine, hors dépôt), avec le fichier et la raison.

Les règles d'architecture ne s'assouplissent pas pour faire passer une PR :

- jamais de `--accepter` (faire entrer une infraction dans la dette) sans l'accord explicite de l'utilisateur ;
- une exception à un motif (`// analyse: autorise <motif> : raison`) seulement quand le motif se trompe (un 20 qui n'est pas une cadence), jamais pour ne pas corriger ;
- ce qui est résorbé sort de la dette : `analyse regles <dépôt> --dette`, et le fichier `analyse-dette.toml` part dans la PR.

## 4. Résumer dans la PR

La description de la PR a une section **Revue d'analyse** (modèle de PR de l'organisation) : ce que la revue a relevé, ce qui a été corrigé, ce qui reste et pourquoi, et les réponses aux questions qui comptaient pour ce changement. Pas de copie du rapport entier : l'essentiel, en quelques lignes.
