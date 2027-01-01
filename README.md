# Toadette

Bot Discord qui organise les events : sondages quotidiens de SQ (avec lobby privé) et de war, à boutons (avec raison demandée pour un drop de dernière minute), rappels libres ou quotidiens, remplaçants pingés quand un joueur de la line-up n'est pas en vocal, nettoyage des salons, messages quand le bot s'allume ou s'éteint, et annonces de mise à jour.

N'importe quel serveur peut l'ajouter. Chaque serveur règle ses propres salons, heures, messages et durées avec **/toadette config** (panneau) ou les commandes `/toadette …`. Toutes les commandes sont regroupées sous `/toadette` pour ne jamais entrer en conflit avec celles d'un autre bot. Tant que rien n'est réglé, le bot ne fait rien sur le serveur.

## Installation

Python 3.10+ requis.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.exemple .env   # puis colle le token du bot dans DISCORD_TOKEN_TOADETTE
```

`.env` contient tout ce qui est privé et n'est jamais publié :

| Variable | Rôle |
| --- | --- |
| `DISCORD_TOKEN_TOADETTE` | Token du bot (obligatoire) |
| `TOADETTE_OWNER_CHANNEL` | Identifiant du salon privé du propriétaire : ajouts du bot sur un serveur et alertes de plantage. Vide : personne n'est prévenu |

Lancer le bot :

```bash
python3 main.py
```

Les réglages des serveurs sont gardés dans `data/toadette.db` (SQLite, créé au premier lancement). Avec Docker, `data/` est monté comme volume dans [compose.yaml](compose.yaml) : il survit aux mises à jour.

La base garde aussi les votes des sondages (table `war_votes`, pour les wars et les SQ, voir [Wars](#wars)) et le dernier planning SQ (table `sq_planning`, voir [SQ](#sq)). `data/` contient aussi `heartbeat`, le signe de vie qui sert à repérer un arrêt brutal (voir [Allumage et arrêt](#allumage-et-arrêt)).

## Commandes

Toutes répondent en privé (seul celui qui tape la commande voit la réponse), dans la langue de son Discord. Les noms des commandes aussi sont traduits : ceux de ce README sont les noms français (voir [Langues](#langues)).
`/toadette help` est ouvert à tous. `/toadette config` et les commandes de réglage sont réservées aux membres qui ont **Gérer le serveur** (vérifié par le bot). Un serveur peut aussi cacher `/toadette` entièrement à certains rôles dans *Paramètres du serveur → Intégrations → Toadette*.

| Commande | Rôle |
| --- | --- |
| `/toadette help [sujet]` | Aide détaillée pour tout le monde, une page par partie choisie dans un menu : Accueil, SQ, War, Rappels, Nettoyage, Réglages et astuces. La line-up s'ouvre depuis la page War (bouton 📋 Line-up). `sujet` ouvre directement une page |
| `/toadette config` | Panneau : un accueil avec l'état de chaque section (Général, SQ, War, Rappels, Nettoyage), une page par section et une sous-page par thème. La line-up est dans War. Il se ferme après 14 min sans clic |
| `/toadette langue` | Langue des messages publics et automatiques du serveur (autocomplétion). `Automatique` : la langue du serveur dans Discord |
| `/toadette general fuseau` | Fuseau horaire du serveur (autocomplétion). Toutes les heures du serveur sont dans ce fuseau |
| `/toadette general statut [salon] [allumage] [arret]` | Salon où le bot écrit quand il s'allume et quand il s'éteint (sans salon : aucun message), et les textes |
| `/toadette general mises-a-jour [salon]` | Salon des annonces de mise à jour (sans salon : aucune annonce) |
| `/toadette sq salon` `auteurs` `inscription` `heure-nettoyage` `heure-sondages` `delais` `rappel-ajouter` `rappel-retirer` `categories` `dropped` `dropped-salon` `bouton-copier` | Réglages SQ |
| `/toadette war salon` `titre` `horaires` `heure-sondages` `rappel-ajouter` `rappel-retirer` `manquants` `categories` `dropped` `dropped-salon` `bouton-copier` | Réglages war |
| `/toadette war lineup-salon` `lineup-vocaux` `lineup-reglages` | Line-up de war : subs pingés quand un joueur n'est pas en vocal |
| `/toadette rappel ajouter` `retirer` `liste` | Rappels libres : un message à une date, répété ou non |
| `/toadette nettoyage ajouter` `retirer` `heure` | Salons vidés chaque jour |
| `/serveurs` | Liste des serveurs du bot. Seulement pour son propriétaire, et seulement sur le serveur du salon `TOADETTE_OWNER_CHANNEL` |

- Heures : `20`, `20h30`, `23:35`. Durées : `24h`, `1h30`, `90m`. `off` comme heure désactive.
- Dans un message : `@Rôle` devient une vraie mention, `\n` un retour à la ligne (commandes).
- `/toadette sq salon`, `/toadette war salon`, `/toadette war lineup-salon`, `/toadette general statut` ou `/toadette general mises-a-jour` sans salon désactive la fonction.
- Désactivable aussi : le vidage du salon SQ (`/toadette sq heure-nettoyage off`), les catégories ❕ Can sub et ✖️ Dropped (`/toadette war categories`, `/toadette sq categories`), le bouton Copier (`bouton-copier`, aussi dans les deux), les lobbies (`/toadette sq delais lobby:0`), le message des joueurs manquants (`/toadette war manquants heure:off`), le nettoyage (`/toadette nettoyage heure off`). Dans `/toadette config`, les options sont des boutons verts (activé) ou gris (désactivé), et le bouton rouge en bas d'une section la désactive.

## SQ

1. **Planning** : un des auteurs autorisés (`/toadette sq auteurs`, par défaut le salon d'annonces suivi `MK8DX 150cc Lounge #sq-schedule`) poste dans le salon SQ un message avec des lignes du type
   `` `#12` **3v3:** <t:TIMESTAMP:F> - <t:TIMESTAMP:R> ``

   - Ses events sont gardés dans la base (table `sq_planning`) : le planning reste connu une fois son message supprimé, jusqu'au prochain planning posté. Supprimer le message n'annule donc pas les SQ. Pour qu'il reste visible, l'épingler.
   - Un planning posté en cours de journée, ou modifié, a tout de suite les sondages du jour qui manquent.
   - Un autre message (« ok », etc.) ne déclenche rien.

2. **Nettoyage** (23h30 par défaut, `/toadette sq heure-nettoyage`). Tout le salon SQ est vidé, sauf les messages épinglés. Les lobbies (des fils) restent. Rien n'est posté entre le nettoyage et l'heure des sondages : mieux vaut les régler l'un juste après l'autre, car une SQ qui commence après le nettoyage n'a plus de sondage avant l'heure suivante.

3. **Sondages du jour** (23h35 par défaut, `/toadette sq heure-sondages`). Un sondage par SQ des 24h qui suivent, avec les mêmes boutons que ceux des [wars](#wars). ❕ Can sub et ✖️ Dropped sont désactivés par défaut pour les SQ (`/toadette sq categories`).

4. **Lobby** (1h avant par défaut). Un fil privé `… - #12 - Lobby` est créé avec tous les ✅, qui y sont pingés, dès qu'il y en a assez pour former une squad (3 en 3v3, 2 en 2v2…). En dessous, pas de lobby ni de ping ; le bot revérifie chaque minute jusqu'au début. Un format sans taille (FFA) s'ouvre dès le premier ✅. Si un lien d'inscription est réglé, le message explique comment inscrire les squads.
   Un joueur qui vote ✅ plus tard est ajouté au lobby, et celui qui quitte ✅ en est retiré. Le lobby est supprimé 4h après le début (par défaut).

5. **Rappels** (`/toadette sq rappel-ajouter`) : messages envoyés chaque jour à heure fixe dans le salon SQ, seulement s'il reste une SQ à venir avant les prochains sondages.

Le bot relit le salon chaque minute (dernier planning, sondages `… (ID: #12)`, lobbies retrouvés par leur nom). Au démarrage, ou quand un réglage SQ change, il poste les sondages du jour qui manquent.

## Wars

- **Heure des sondages** (23h35 par défaut) : un sondage par horaire de war (20h, 21h, 22h, 23h par défaut) pour les 24h qui suivent. Chaque sondage affiche la date et l'heure converties à l'heure de chaque membre.
  On vote avec les **boutons** sous le sondage : ✅ Can / ❕ Can sub / ❔ Not sure / ❌ Can't. Un seul vote par joueur. On peut changer de vote, mais pas le retirer : recliquer sur son vote ne fait rien. Les votes sont gardés dans la base (table `war_votes`, effacés au nettoyage du salon ou au bout de 7 jours, comme ceux des SQ), puisque Discord ne garde pas les clics sur les boutons.
- **Drop** : un joueur ✅ ou ❕ qui clique ❌ **peu avant** la war (2h par défaut, `/toadette war dropped`) passe en **✖️ Dropped**. Un Dropped qui revote ✅, ❕ ou ❔ en sort ; recliquer ❌ ne change rien.
  Si le staff a choisi un **salon des drops** (`/toadette war dropped-salon`, ou `/toadette config` → War → ✖️ Drops), une popup demande d'abord la raison, dans la langue du Discord du joueur. La raison est obligatoire (vide ou espaces : refusée) et le drop n'est fait qu'une fois la popup validée : la fermer ne change rien. Le salon des drops reçoit alors qui drop, la war, l'heure du drop (et combien de temps avant la war), la raison et un lien vers le sondage, sans pinger personne. Si le joueur change ensuite d'avis, ce salon reçoit aussi « ✖️ Dropped → ✅ Can » (ou ❕ / ❔) avec l'heure, en vert pour ✅, blanc pour ❕ et noir pour ❔ : seul ce premier changement après le drop est signalé. Sans salon des drops, le drop est fait directement, sans raison ni message au staff.
- **Catégories** (`/toadette war categories`) : ❕ Can sub et ✖️ Dropped s'activent ou se désactivent, séparément des SQ. Les joueurs déjà dans une catégorie désactivée y restent affichés.
- **Bouton Copier** : un à côté de chaque réponse, et « Tout copier » en bas du sondage. Il envoie à celui qui clique les noms, dans un seul message facile à copier. Désactivable (`/toadette war bouton-copier`) : il disparaît aussi des sondages déjà postés.
  Sa réponse est dans la langue de celui qui clique. Les rappels sont envoyés tels qu'ils sont écrits.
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

## Rappels libres

`/toadette rappel ajouter` (ou `/toadette config` → Rappels, qui permet aussi de les modifier) programme un message dans n'importe quel salon.

- **Jour** : `25/12`, `25/12/2027`, `demain`, `lundi`… Vide : la prochaine fois qu'il est cette heure.
- **Répétition** : `non`, ou un nombre d'heures, de jours, de semaines ou de mois (`6h`, `3 jours`, `2 semaines`, `1 mois`). Elle est comptée depuis la première date : un rappel mensuel du 31 tombe le dernier jour des mois plus courts. L'heure affichée ne bouge pas au changement d'heure (sauf pour une répétition en heures).
- Un rappel non répété est effacé une fois envoyé. 25 rappels au maximum par serveur.
- Si le bot était éteint à l'heure prévue, le rappel part au redémarrage s'il a moins d'une heure de retard. Sinon, cet envoi est sauté.

## Nettoyage

Chaque jour à l'heure réglée (23h30 par défaut), les salons choisis sont vidés (messages épinglés conservés).

## Langues

Français, anglais, espagnol et japonais pour l'instant.

| Message | Langue |
| --- | --- |
| Réponse privée, formulaire, noms des commandes | Celle du Discord de la personne |
| Sondage, lobby, message automatique, message au staff | Celle du serveur : `/toadette langue`, sinon celle du serveur dans Discord, sinon anglais |

- Discord ne laisse choisir la langue d'un serveur qu'aux serveurs « Communauté ». Ailleurs, elle vaut en général anglais : utiliser `/toadette langue`.
- Une variante absente prend la langue la plus proche (`es-419` → `es-ES`, `en-GB` → `en`), sinon l'anglais.
- Les textes écrits par le serveur (rappels, titres, messages personnalisés) ne sont jamais traduits. Un message par défaut jamais modifié suit la langue du serveur.
- Les réglages d'avant cette fonction sont convertis tout seuls : la langue du serveur est celle des wars, sinon des SQ, sinon des mises à jour (« Français + English » devient français).

### Ajouter une langue

1. Copier `bot/locales/en.json` sous le code de la langue chez Discord ([liste](https://docs.discord.com/developers/reference#locales)) : `de.json`, `pt-BR.json`…
2. Traduire les valeurs, jamais les clés ni ce qui est entre accolades (`{time}`, `{cmd:sq.channel}`, `{@page.war}`…).
   - `cmd.*.name` et `opt.*` : noms des commandes, en minuscules, sans espace, 32 caractères au plus.
   - Pluriels : les formes de la langue (`one`, `few`, `many`, `other`…).
   - `input.*` : mots acceptés à la saisie (« demain », « lundi », « h »…). Ceux de toutes les langues restent acceptés.
3. Lancer `python -m unittest` : clés, variables, pluriels et limites de Discord sont vérifiés.
4. Redémarrer le bot. Aucun code à modifier.

S'il manque une clé, le texte anglais est affiché et un avertissement est écrit dans les logs. Aucune traduction n'est demandée à un service extérieur.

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

L'alerte est envoyée dans le salon `TOADETTE_OWNER_CHANNEL` (dans `.env`) et pinge le propriétaire du bot (portail développeur). Pour reconnaître un arrêt brutal, le bot écrit chaque minute l'heure dans `data/heartbeat` et efface ce fichier quand il s'arrête proprement : s'il le retrouve en démarrant, c'est qu'il a été coupé. Pendant l'arrêt, un deuxième Ctrl+C coupe tout de suite.

## Annonces de mise à jour

Chaque serveur peut choisir un salon (`/toadette general mises-a-jour` ou `/toadette config` → Général) pour être prévenu des mises à jour :

```txt
🆕 Toadette a été mis à jour !
• Line-up de war : …
Détails : /toadette help
```

- **Dès qu'un serveur choisit son salon**, Toadette y poste les nouveautés de la dernière version.
- **Ensuite, à chaque mise à jour**, il y poste les nouveautés. Le bot repère seul qu'il a été mis à jour : au démarrage, il compare une empreinte de son code (`bot/*.py`) à celle qu'il a annoncée à chaque serveur (gardée dans les réglages du serveur).
- Les nouveautés viennent de [bot/changelog.py](bot/changelog.py). **À chaque mise à jour, ajouter un identifiant unique en haut de `CHANGELOG`**, et ses textes sous la clé `changelog.<identifiant>` dans chaque fichier de [bot/locales/](bot/locales/), avant de déployer. Seules les entrées que le serveur n'a pas encore reçues sont envoyées (3 au plus). Sans nouvelle entrée, le message dit « Corrections et améliorations. »
- Comme les messages d'allumage, rien n'est annoncé sans `TOADETTE_STATUS_MESSAGES=1`, donc seulement depuis le Docker du NAS.

## Ajout sur un serveur

Quand le bot est ajouté sur un serveur :

- la personne qui l'a ajouté reçoit en privé un message de présentation (dans la langue du serveur) qui l'invite à taper `/toadette config` ;
- le salon `TOADETTE_OWNER_CHANNEL` (dans `.env`) reçoit « X a ajouté Toadette sur le serveur Y ».

## Permissions Discord

**Portail développeur → Bot** : activer **Message Content Intent**.

**Portail développeur → OAuth2 → URL Generator** : scopes `bot` et `applications.commands`, puis cocher les permissions ci-dessous (entier : `360777477248`).

| Permission | Pourquoi |
| --- | --- |
| Voir les logs du serveur | Savoir qui a ajouté le bot, pour lui écrire en privé |
| Voir les salons | Voir les messages, et qui est dans les vocaux de la line-up (le bot doit voir ces vocaux) |
| Envoyer des messages | Poster les sondages, les rappels, les appels des remplaçants, les messages d'allumage et d'arrêt et les annonces de mise à jour |
| Créer des fils privés | Créer le lobby |
| Envoyer des messages dans les fils | Écrire dans le lobby |
| Gérer les messages | Vider les salons |
| Gérer les fils | Supprimer le lobby |
| Intégrer des liens | Afficher l'embed du sondage |
| Voir les anciens messages | Relire le planning et les sondages du salon |
| Mentionner tout le monde | Pinger des rôles qui ne sont pas mentionnables par tous |

## Organisation du code

| Fichier | Rôle |
| --- | --- |
| [main.py](main.py) | Point d'entrée (lance `python -m bot` avec le Python du venv) |
| [bot/\_\_main\_\_.py](bot/__main__.py) | Charge le token, ouvre la base, démarre le client et gère l'arrêt (propre ou sur erreur) |
| [bot/config.py](bot/config.py) | Constantes communes à tous les serveurs |
| [bot/settings.py](bot/settings.py) | Base SQLite : réglages de chaque serveur, tables des votes et du planning SQ |
| [bot/commands.py](bot/commands.py) | Commandes slash, toutes sous `/toadette` |
| [bot/owner.py](bot/owner.py) | `/serveurs`, réservée au propriétaire du bot |
| [bot/help.py](bot/help.py) | Pages de `/toadette help` et leur menu |
| [bot/status.py](bot/status.py) | Messages d'allumage et d'arrêt, signe de vie, alertes de plantage |
| [bot/updates.py](bot/updates.py) | Détection des mises à jour et annonce |
| [bot/changelog.py](bot/changelog.py) | Liste des nouveautés annoncées (leurs textes sont dans bot/locales) |
| [bot/i18n.py](bot/i18n.py) | Traductions : langues disponibles, pluriels, noms des commandes |
| [bot/locales/](bot/locales/) | Un fichier de textes par langue |
| [tests/](tests/) | Tests : `python -m unittest` |
| [bot/panel.py](bot/panel.py) | Panneau `/toadette config` : pages et navigation (composants « V2 » de Discord). Les commandes de réglage répondent aussi avec la page concernée |
| [bot/forms.py](bot/forms.py) | Formulaires du panneau : champs, vérification, modification des réglages |
| [bot/client.py](bot/client.py) | Client Discord et arbre des commandes partagés, accès aux salons |
| [bot/state.py](bot/state.py) | Relecture de l'état sur Discord (planning, sondages, lobbies) |
| [bot/polls.py](bot/polls.py) | Sondages à boutons, communs aux wars et aux SQ : votes, drops (popup et message au staff), bouton Copier |
| [bot/sq.py](bot/sq.py) | SQ : planning mémorisé, sondages du jour, lobbies à ouvrir et supprimer, vidage du salon |
| [bot/reminders.py](bot/reminders.py) | Rappels libres : lecture des dates et répétitions, prochain envoi, envoi |
| [bot/lobby.py](bot/lobby.py) | Lobby : création, synchro des votes, suppression |
| [bot/scheduler.py](bot/scheduler.py) | Boucles de fond : SQ chaque minute, messages programmés de chaque serveur, line-up toutes les 30 s |
| [bot/war.py](bot/war.py) | Wars : sondages du jour, joueurs manquants, nettoyage des salons |
| [bot/lineup.py](bot/lineup.py) | Line-up : lecture des lignes LU / SUB, vérification du vocal, ping des subs |
| [bot/text.py](bot/text.py) | Choix de la langue, messages par défaut, mentions de rôles, envoi des messages réglés par les serveurs |
| [bot/timeutil.py](bot/timeutil.py) | Heures, durées et fuseaux horaires |
| [bot/events.py](bot/events.py) | Handlers Discord (démarrage et boutons persistants, ajout sur un serveur, planning) |

## Conditions et confidentialité

- [Conditions d'utilisation](docs/conditions.md)
- [Politique de confidentialité](docs/confidentialite.md)

## Licence

Toadette est distribué sous licence [GNU AGPL-3.0](LICENSE). Vous pouvez utiliser, modifier et redistribuer ce code, mais si vous faites tourner une version modifiée de ce bot, vous devez publier son code source sous la même licence.
