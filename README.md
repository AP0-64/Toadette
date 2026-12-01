# Bot Toadette

Bot Discord qui organise les events : il poste un sondage de dispo, puis ouvre un lobby privé où les joueurs dispo s'organisent en squads.

Il tourne dans 2 salons, sur 2 serveurs différents (`BOT_CHANNEL_IDS`). Chaque salon a son propre planning, ses sondages et ses lobbies.

## Installation

Python 3.10+ requis.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.exemple .env   # puis colle le token du bot dans DISCORD_TOKEN_BOTTOADETTE
```

Lancer le bot :

```bash
python3 main.py
```

## Déroulé

1. **Planning** : `ap0_64` ou le salon d'annonces suivi `MK8DX 150cc Lounge #sq-schedule` poste, dans un des salons du bot, un message avec des lignes du type
   `` `#12` **3v3:** <t:TIMESTAMP:F> - <t:TIMESTAMP:R> ``

   - Tous les messages postés **avant** le planning sont supprimés (anciens sondages et pings compris), sauf les messages épinglés. Le planning lui-même reste.
   - Le nouveau planning remplace le précédent **de ce salon** (l'autre serveur garde le sien).
   - Les events passés sont ignorés. Un event dans moins de 24h a son sondage posté tout de suite.
   - Un autre message (« ok », etc.) ne déclenche rien.

2. **H-24h : sondage** dans le salon, avec les réactions ✅ Can / ❓ Not sure / ❌ Can't.
   Un seul vote par joueur, et la liste des votants se met à jour en direct.

3. **H-1h : lobby**. Un fil privé `… - #12 - Lobby` est créé avec tous les ✅, qui y sont pingés.
   Les joueurs y discutent pour former leurs squads, puis les inscrivent sur le
   [salon d'inscription](https://discord.com/channels/445404006177570829/772517883107475516)
   (autre serveur), où un fil est créé pour chaque squad.

   Un joueur qui vote ✅ plus tard est ajouté au lobby, et celui qui retire son ✅ en est retiré.

4. **H+4h : nettoyage**. Le lobby et le sondage sont supprimés.

5. **Ping Lounge** : tous les jours à 9h et 16h (heure de Paris), le bot écrit `@Lounge` dans chacun de ses salons.
   Si le serveur a un rôle `Lounge`, il est vraiment mentionné (notification). Sinon c'est du simple texte.
   Le ping est supprimé dès qu'il n'y a plus aucun sondage au-dessus de lui.

Rien n'est stocké sur disque : le bot relit ses salons chaque minute.

- les prochains sondages viennent du **dernier planning** du salon ;
- un sondage déjà publié (embed `… (ID: #12)`) n'est jamais reposté ;
- les lobbies sont retrouvés par leur nom (`… - #12 - Lobby`).

Un redémarrage ne fait donc rien perdre. Si un planning a été posté pendant que le bot était éteint, le salon est vidé au démarrage et les sondages dus sont publiés.

## Wars

Indépendant des SQ, dans les salons `WAR_CHANNELS` (un par serveur). Toutes les heures sont celles de Paris.

- **23h35 : sondages** des wars du lendemain, de 20h, 21h, 22h et 23h. Chaque sondage affiche la date et l'heure converties à l'heure de chaque membre.
  Réactions : ✅ Can / ❕ Can sub / ❔ Not sure / ❌ Can't, un seul vote par joueur.
  Un joueur ✅ ou ❕ qui passe à ❌ **à moins de 2h** de la war est affiché en **✖️ Dropped**.
  S'il revote, il sort de Dropped.
- **9h** : mention des rôles + « Oubliez pas de voter ».
- **13h** : mention des rôles + « Oubliez pas de mettre vos dispos ».
- **17h** : mention des rôles + une ligne `21:00 : +x` par war à qui il manque 1 à 3 joueurs pour être 6 (seuls les ✅ comptent).
  Les wars complètes, ou à qui il en manque 4 ou plus, n'ont pas de ligne. Si aucune war n'a de ligne, le message n'est pas envoyé.
- **23h30 : nettoyage** des salons `WAR_PURGE_CHANNEL_IDS` (messages épinglés conservés).
- **23h40** : mention des rôles du salon.

Si le bot démarre dans la journée, il poste les sondages manquants des wars pas encore commencées.

## Permissions Discord

**Portail développeur → Bot** : activer **Message Content Intent**.

**Portail développeur → OAuth2 / Bot → Permissions du bot** : cocher les cases ci-dessous (entier : `360777477312`).

| Permission | Pourquoi |
| --- | --- |
| Voir les logs du serveur | Savoir qui a ajouté le bot, pour lui écrire en privé |
| Voir les salons | Voir les messages et réactions |
| Envoyer des messages | Poster les sondages |
| Créer des fils privés | Créer le lobby |
| Envoyer des messages dans les fils | Écrire dans le lobby |
| Gérer les messages | Retirer l'ancien vote quand un joueur change d'avis, vider le salon à chaque planning |
| Gérer les fils | Supprimer le lobby à H+4h |
| Intégrer des liens | Afficher l'embed du sondage |
| Voir les anciens messages | Relire le planning et les sondages du salon |
| Mentionner tout le monde | Pinger le rôle `@Lounge` s'il n'est pas mentionnable par tous |
| Ajouter des réactions | Mettre ✅ ❓ ❌ |

## Réglages

Les réglages se trouvent dans [bot/config.py](bot/config.py) :

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `SECONDS_BEFORE` | 24h | Publication du sondage |
| `HISTORY_LIMIT` | 200 | Messages relus pour retrouver le planning et les sondages |
| `REMINDER_BEFORE` | 1h | Ouverture du lobby |
| `THREADS_LIFETIME` | 4h | Suppression du lobby après le début de l'event |
| `REGISTRATION_URL` | — | Lien du salon d'inscription des squads |
| `BOT_CHANNEL_IDS` | 2 salons (un par serveur) | Seuls salons où le bot lit les plannings et écrit |
| `LOUNGE_PING_TIMES` | 9h et 16h (Paris) | Heures du ping `@Lounge` |
| `LOUNGE_ROLE_NAME` | `@Lounge` | Nom du rôle pingé |
| `PLANNING_AUTHORS` | `ap0_64`, `MK8DX 150cc Lounge #sq-schedule` | Comptes autorisés à poster un planning |

## Organisation du code

| Fichier | Rôle |
| --- | --- |
| [main.py](main.py) | Point d'entrée (lance `python -m bot` avec le Python du venv) |
| [bot/\_\_main\_\_.py](bot/__main__.py) | Charge le token et démarre le client |
| [bot/config.py](bot/config.py) | Réglages |
| [bot/client.py](bot/client.py) | Client Discord partagé |
| [bot/state.py](bot/state.py) | Relecture de l'état sur Discord (planning, sondages, lobbies) |
| [bot/polls.py](bot/polls.py) | Sondages : embed, votes, création |
| [bot/lobby.py](bot/lobby.py) | Lobby : création, synchro des votes, suppression |
| [bot/scheduler.py](bot/scheduler.py) | Boucles de fond (H-24h, H-1h, H+4h, ping Lounge) |
| [bot/war.py](bot/war.py) | Wars : sondages quotidiens, rappels, nettoyage de 23h30 |
| [bot/events.py](bot/events.py) | Handlers Discord (planning, purge du salon, réactions) |
