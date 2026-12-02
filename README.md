# Toadette

Bot Discord qui organise les events : sondages de dispo SQ avec lobby privé, sondages quotidiens de war à boutons (avec raison demandée pour un drop de dernière minute), rappels, remplaçants pingés quand un joueur de la line-up n'est pas en vocal, nettoyage des salons, messages quand le bot s'allume ou s'éteint, et annonces de mise à jour.

N'importe quel serveur peut l'ajouter. Chaque serveur règle ses propres salons, heures, messages et durées avec **/toadette config** (panneau) ou les commandes `/toadette …`. Toutes les commandes sont regroupées sous `/toadette` pour ne jamais entrer en conflit avec celles d'un autre bot. Tant que rien n'est réglé, le bot ne fait rien sur le serveur.

## Installation

Python 3.10+ requis.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.exemple .env   # puis colle le token du bot dans DISCORD_TOKEN_TOADETTE
```

Lancer le bot :

```bash
python3 main.py
```

Les réglages des serveurs sont gardés dans `data/toadette.db` (SQLite, créé au premier lancement). Avec Docker, `data/` est monté comme volume dans [compose.yaml](compose.yaml) : il survit aux mises à jour. Au tout premier lancement (base vide), les 2 serveurs d'origine sont pré-remplis avec leurs réglages d'avant ([bot/settings.py](bot/settings.py), `initial_settings`). Leur line-up (salon et vocaux, `initial_lineup`) est aussi remplie si la base existait déjà avant cette fonction.

La base garde aussi les votes des sondages de war (table `war_votes`, voir [Wars](#wars)). `data/` contient aussi `heartbeat`, le signe de vie qui sert à repérer un arrêt brutal (voir [Allumage et arrêt](#allumage-et-arrêt)).

## Commandes

Toutes répondent en privé (seul celui qui tape la commande voit la réponse), dans la langue de son Discord (français ou anglais).
`/toadette help` est ouvert à tous. `/toadette config` et les commandes de réglage sont réservées aux membres qui ont **Gérer le serveur** (vérifié par le bot). Un serveur peut aussi cacher `/toadette` entièrement à certains rôles dans *Paramètres du serveur → Intégrations → Toadette*.

| Commande | Rôle |
| --- | --- |
| `/toadette help [sujet]` | Aide détaillée pour tout le monde, une page par partie choisie dans un menu : Accueil, SQ, War, Nettoyage, Réglages et astuces. La line-up s'ouvre depuis la page War (bouton 📋 Line-up). `sujet` ouvre directement une page |
| `/toadette config` | Panneau : menu de section (Général, SQ, War, Nettoyage), choix des salons, boutons qui ouvrent des formulaires. La line-up se règle depuis War (bouton 📋 Line-up) |
| `/toadette general fuseau` | Fuseau horaire du serveur (autocomplétion). Toutes les heures du serveur sont dans ce fuseau |
| `/toadette general statut [salon] [allumage] [arret]` | Salon où le bot écrit quand il s'allume et quand il s'éteint (sans salon : aucun message), et les textes |
| `/toadette general mises-a-jour [salon] [langue]` | Salon et langue des annonces de mise à jour (sans salon : aucune annonce) |
| `/toadette sq salon` `langue` `auteurs` `delais` `inscription` `ping-ajouter` `ping-retirer` `options` | Réglages SQ |
| `/toadette war salon` `langue` `titre` `horaires` `heure-sondages` `rappel-ajouter` `rappel-retirer` `manquants` `dropped` `dropped-salon` `bouton-copier` | Réglages war |
| `/toadette war lineup-salon` `lineup-vocaux` `lineup-reglages` | Line-up de war : subs pingés quand un joueur n'est pas en vocal |
| `/toadette nettoyage ajouter` `retirer` `heure` | Salons vidés chaque jour |

- Heures : `20`, `20h30`, `23:35`. Durées : `24h`, `1h30`, `90m`. `off` comme heure désactive.
- Dans un message : `@Rôle` devient une vraie mention, `\n` un retour à la ligne (commandes). Dans le panneau, le formulaire accepte plusieurs lignes : chaque message commence par une ligne avec l'heure seule.
- `/toadette sq salon`, `/toadette war salon`, `/toadette war lineup-salon`, `/toadette general statut` ou `/toadette general mises-a-jour` sans salon désactive la fonction.
- Désactivable aussi : le vidage du salon SQ à chaque planning et la suppression des pings (`/toadette sq options`), le bouton Copier (`/toadette war bouton-copier`), les lobbies (`/toadette sq delais lobby:0`), le Dropped (`/toadette war dropped 0`), le message des joueurs manquants (`/toadette war manquants heure:off`), le nettoyage (`/toadette nettoyage heure off`). Dans `/toadette config`, ce sont les boutons verts/gris de la dernière ligne.

## SQ

1. **Planning** : un des auteurs autorisés (`/toadette sq auteurs`, par défaut le salon d'annonces suivi `MK8DX 150cc Lounge #sq-schedule`) poste dans le salon SQ un message avec des lignes du type
   `` `#12` **3v3:** <t:TIMESTAMP:F> - <t:TIMESTAMP:R> ``

   - Tous les messages postés **avant** le planning sont supprimés (anciens sondages et pings compris), sauf les messages épinglés. Le planning lui-même reste. Désactivable (`/toadette sq options vider-salon:False`) : les anciens sondages sont alors quand même supprimés après leur event.
   - Les events passés sont ignorés. Un event plus proche que le délai du sondage a son sondage posté tout de suite.
   - Un autre message (« ok », etc.) ne déclenche rien.

2. **Sondage** (24h avant par défaut) avec les réactions ✅ Can / ❓ Not sure / ❌ Can't (les sondages SQ restent à réactions).
   Un seul vote par joueur, et la liste des votants se met à jour en direct.

3. **Lobby** (1h avant par défaut). Un fil privé `… - #12 - Lobby` est créé avec tous les ✅, qui y sont pingés. Si un lien d'inscription est réglé, le message explique comment inscrire les squads.
   Un joueur qui vote ✅ plus tard est ajouté au lobby, et celui qui retire son ✅ en est retiré.

4. **Nettoyage** (4h après le début par défaut). Le lobby et le sondage sont supprimés.

5. **Pings** (`/toadette sq ping-ajouter`) : messages envoyés chaque jour à heure fixe dans le salon SQ. Chacun est supprimé dès qu'il n'y a plus aucun sondage au-dessus de lui (désactivable : `/toadette sq options supprimer-pings:False`).
   Tout message texte du bot dans le salon SQ compte comme un ping (les sondages sont des embeds).

La langue réglée (`/toadette sq langue` : français, anglais ou les deux) est celle des messages des lobbies.

L'état des SQ n'est pas stocké : le bot relit le salon chaque minute (dernier planning, sondages `… (ID: #12)`, lobbies retrouvés par leur nom). Si un planning a été posté pendant que le bot était éteint, le salon est vidé au démarrage (si le vidage est activé) et les sondages dus sont publiés.

## Wars

- **Heure des sondages** (23h35 par défaut) : un sondage par horaire de war (20h, 21h, 22h, 23h par défaut) pour les 24h qui suivent. Chaque sondage affiche la date et l'heure converties à l'heure de chaque membre.
  On vote avec les **boutons** sous le sondage : ✅ Can / ❕ Can sub / ❔ Not sure / ❌ Can't. Un seul vote par joueur. On peut changer de vote, mais pas le retirer : recliquer sur son vote ne fait rien. Les votes sont gardés dans la base (table `war_votes`, effacés au nettoyage du salon ou au bout de 7 jours), puisque Discord ne garde pas les clics sur les boutons. Les anciens sondages votés par réactions restent lus depuis leurs réactions ; y retirer sa réaction ne retire pas le vote.
- **Drop** : un joueur ✅ ou ❕ qui clique ❌ **peu avant** la war (2h par défaut, `/toadette war dropped`) passe en **✖️ Dropped**. Un Dropped qui revote ✅, ❕ ou ❔ en sort ; recliquer ❌ ne change rien.
  Si le staff a choisi un **salon des drops** (`/toadette war dropped-salon`, ou `/toadette config` → War → ✖️ Drops), une popup demande d'abord la raison, dans la langue du Discord du joueur. La raison est obligatoire (vide ou espaces : refusée) et le drop n'est fait qu'une fois la popup validée : la fermer ne change rien. Le salon des drops reçoit alors qui drop, la war, l'heure du drop (et combien de temps avant la war), la raison et un lien vers le sondage, sans pinger personne. Si le joueur change ensuite d'avis, ce salon reçoit aussi « ✖️ Dropped → ✅ Can » (ou ❕ / ❔) avec l'heure, en vert pour ✅, blanc pour ❕ et noir pour ❔ : seul ce premier changement après le drop est signalé. Sans salon des drops, le drop est fait directement, sans raison ni message au staff.
- **Bouton Copier** : il envoie à celui qui clique la liste des noms (tous, puis par réponse), facile à copier. Désactivable (`/toadette war bouton-copier`) : il disparaît aussi des sondages déjà postés.
  La langue réglée (`/toadette war langue`) est celle du bouton Copier et de ses messages. Les rappels sont envoyés tels qu'ils sont écrits.
- **Rappels** (`/toadette war rappel-ajouter`) : messages envoyés chaque jour à heure fixe.
- **Joueurs manquants** (17h par défaut) : une ligne `21:00 : +x` par war à qui il manque 1 à 3 joueurs pour être 6 (valeurs par défaut, seuls les ✅ comptent), dans le message réglé (`{manquants}` = la liste). Si aucune war n'a de ligne, rien n'est envoyé.

Si le bot démarre en cours de journée, il poste les sondages manquants des wars pas encore commencées. Ils sont aussi postés dès qu'un réglage war change.

## War : line-up

Le staff poste la line-up de la war dans le salon réglé (`/toadette war lineup-salon`), par exemple :

```txt
ce soir 21h war contre la cf
host eux
op 05
LU @A @B @C @D @E @F
SUB @G @H
```

- Les joueurs sont les mentions de la ligne `LU` (ou `Line-up`), les remplaçants celles de la ligne `SUB`. Une liste peut continuer sur les lignes suivantes.
- L'heure de la war est la première heure du message (`21h`, `21h30`, `21:00` ou un timestamp Discord), le jour où la line-up est postée. Sans heure, c'est l'heure par défaut (`/toadette war lineup-reglages heure-defaut`). S'il n'y en a pas non plus, la line-up est ignorée.
- Si plusieurs line-ups sont postées pour la même heure, seule la dernière compte (pratique pour corriger).
- **9 min avant la war** (`delai`), chaque joueur LU qui n'est dans aucun des vocaux réglés (`/toadette war lineup-vocaux`) est remplacé par un SUB tiré au hasard : un SUB par absent, tant qu'il en reste. Chaque SUB choisi est pingé dans le salon de la line-up avec le message réglé (`{sub}` = le SUB, `{heure}` = l'heure de la war). Les absents ne sont pas nommés.
- Chaque war n'est vérifiée qu'une fois. Une line-up postée après l'heure de vérification n'est pas vérifiée.

## Nettoyage

Chaque jour à l'heure réglée (23h30 par défaut), les salons choisis sont vidés (messages épinglés conservés).

## Allumage et arrêt

Chaque serveur peut choisir un salon (`/toadette general statut` ou `/toadette config` → Général) où Toadette écrit :

- au démarrage : « ✅ Toadette est en ligne. » (pas à chaque reconnexion) ;
- à l'arrêt : « 💤 Toadette se désactive. »

Les deux textes sont modifiables.

Ces messages et les alertes ci-dessous ne sont envoyés **que par le Docker du NAS** : [compose.yaml](compose.yaml) définit `TOADETTE_STATUS_MESSAGES: "1"`. Lancé en local (`python3 main.py`), sans cette variable, le bot n'écrit rien à personne quand il s'allume ou s'éteint, et ne crée pas `data/heartbeat`. Pour tester en local, ajouter `TOADETTE_STATUS_MESSAGES=1` dans `.env`.

Selon la façon dont le bot s'arrête :

| Arrêt | Message d'arrêt des serveurs | Alerte au propriétaire |
| --- | --- | --- |
| Ctrl+C, `docker stop`, `docker compose down` | Tout de suite (le bot a 8 s pour écrire, `docker stop` coupe au bout de 10 s) | Aucune |
| Erreur Python qui arrête le bot | Tout de suite, si Discord répond encore | Tout de suite, avec l'erreur |
| `kill -9`, coupure de courant, NAS planté (ou erreur dont l'alerte n'a pas pu partir) | Au redémarrage, juste avant le message d'allumage | Au redémarrage, avec l'heure du dernier signe de vie |

L'alerte est envoyée dans `ALERT_CHANNEL_ID` ([bot/config.py](bot/config.py)) et pinge le propriétaire du bot (portail développeur). Pour reconnaître un arrêt brutal, le bot écrit chaque minute l'heure dans `data/heartbeat` et efface ce fichier quand il s'arrête proprement : s'il le retrouve en démarrant, c'est qu'il a été coupé. Pendant l'arrêt, un deuxième Ctrl+C coupe tout de suite.

## Annonces de mise à jour

Chaque serveur peut choisir un salon et une langue (`/toadette general mises-a-jour` ou `/toadette config` → Général) pour être prévenu des mises à jour :

```txt
🆕 Toadette a été mis à jour !
• Line-up de war : …
Détails : /toadette help
```

- **Dès qu'un serveur choisit son salon**, Toadette y poste les nouveautés de la dernière version.
- **Ensuite, à chaque mise à jour**, il y poste les nouveautés. Le bot repère seul qu'il a été mis à jour : au démarrage, il compare une empreinte de son code (`bot/*.py`) à celle qu'il a annoncée à chaque serveur (gardée dans les réglages du serveur).
- Les nouveautés viennent de [bot/changelog.py](bot/changelog.py). **À chaque mise à jour, ajouter une entrée en haut de `CHANGELOG`** (identifiant unique, texte français et anglais) avant de déployer. Seules les entrées que le serveur n'a pas encore reçues sont envoyées (3 au plus). Sans nouvelle entrée, le message dit « Corrections et améliorations. »
- Comme les messages d'allumage, rien n'est annoncé sans `TOADETTE_STATUS_MESSAGES=1`, donc seulement depuis le Docker du NAS.

## Ajout sur un serveur

Quand le bot est ajouté sur un serveur :

- la personne qui l'a ajouté reçoit en privé un message de présentation (français et anglais) qui l'invite à taper `/toadette config` ;
- le salon `JOIN_LOG_CHANNEL_ID` ([bot/config.py](bot/config.py)) reçoit « X a ajouté Toadette sur le serveur Y ».

## Permissions Discord

**Portail développeur → Bot** : activer **Message Content Intent**.

**Portail développeur → OAuth2 → URL Generator** : scopes `bot` et `applications.commands`, puis cocher les permissions ci-dessous (entier : `360777477312`).

| Permission | Pourquoi |
| --- | --- |
| Voir les logs du serveur | Savoir qui a ajouté le bot, pour lui écrire en privé |
| Voir les salons | Voir les messages et réactions, et qui est dans les vocaux de la line-up (le bot doit voir ces vocaux) |
| Envoyer des messages | Poster les sondages, les rappels, les pings des remplaçants, les messages d'allumage et d'arrêt et les annonces de mise à jour |
| Créer des fils privés | Créer le lobby |
| Envoyer des messages dans les fils | Écrire dans le lobby |
| Gérer les messages | Retirer l'ancienne réaction quand on revote (sondages SQ), vider les salons |
| Gérer les fils | Supprimer le lobby |
| Intégrer des liens | Afficher l'embed du sondage |
| Voir les anciens messages | Relire le planning et les sondages du salon |
| Mentionner tout le monde | Pinger des rôles qui ne sont pas mentionnables par tous |
| Ajouter des réactions | Mettre les réactions des sondages SQ |

## Organisation du code

| Fichier | Rôle |
| --- | --- |
| [main.py](main.py) | Point d'entrée (lance `python -m bot` avec le Python du venv) |
| [bot/\_\_main\_\_.py](bot/__main__.py) | Charge le token, ouvre la base, démarre le client et gère l'arrêt (propre ou sur erreur) |
| [bot/config.py](bot/config.py) | Constantes communes à tous les serveurs |
| [bot/settings.py](bot/settings.py) | Base SQLite : réglages de chaque serveur, réglages d'origine, table des votes de war |
| [bot/commands.py](bot/commands.py) | Commandes slash, toutes sous `/toadette` |
| [bot/help.py](bot/help.py) | Pages de `/toadette help` et leur menu |
| [bot/status.py](bot/status.py) | Messages d'allumage et d'arrêt, signe de vie, alertes de plantage |
| [bot/updates.py](bot/updates.py) | Détection des mises à jour et annonce |
| [bot/changelog.py](bot/changelog.py) | Journal des nouveautés annoncées |
| [bot/panel.py](bot/panel.py) | Panneau `/toadette config` : menus et formulaires |
| [bot/client.py](bot/client.py) | Client Discord et arbre des commandes partagés |
| [bot/state.py](bot/state.py) | Relecture de l'état sur Discord (planning, sondages, lobbies, pings) |
| [bot/polls.py](bot/polls.py) | Sondages SQ : embed, votes, création |
| [bot/lobby.py](bot/lobby.py) | Lobby : création, synchro des votes, suppression |
| [bot/scheduler.py](bot/scheduler.py) | Boucles de fond : SQ chaque minute, messages programmés de chaque serveur, line-up toutes les 30 s |
| [bot/war.py](bot/war.py) | Wars : sondages, boutons de vote, drops (popup et message au staff), bouton Copier, joueurs manquants, nettoyage |
| [bot/lineup.py](bot/lineup.py) | Line-up : lecture des lignes LU / SUB, vérification du vocal, ping des subs |
| [bot/text.py](bot/text.py) | Langues, mentions de rôles, envoi des messages programmés |
| [bot/timeutil.py](bot/timeutil.py) | Heures, durées et fuseaux horaires |
| [bot/events.py](bot/events.py) | Handlers Discord (démarrage et boutons persistants, ajout sur un serveur, planning, réactions) |

## Conditions et confidentialité

- [Conditions d'utilisation](docs/conditions.md)
- [Politique de confidentialité](docs/confidentialite.md)

## Licence

Toadette est distribué sous licence [GNU AGPL-3.0](LICENSE). Vous pouvez utiliser, modifier et redistribuer ce code, mais si vous faites tourner une version modifiée de ce bot, vous devez publier son code source sous la même licence.
