"""Aide de /toadette help : une page par sujet, choisie dans un menu.

Chaque page explique en détail ce que fait le bot et toutes les commandes du sujet,
avec leurs paramètres et leurs valeurs par défaut. L'aide est dans la langue du
Discord de la personne (français ou anglais).
"""
import discord

from .text import tr

HELP_COLOR = 0xF47FFF

# (clé, emoji, nom FR, nom EN, résumé FR, résumé EN)
TOPICS = [
    ("home", "🏠", "Accueil", "Home", "Ce que fait Toadette", "What Toadette does"),
    ("sq", "🎮", "SQ", "SQ", "Planning, sondages, lobbies, pings", "Schedule, polls, lobbies, pings"),
    ("war", "⚔️", "War", "War",
     "Sondages, drops et raisons, Copier, rappels, manquants, line-up",
     "Polls, Dropped, Copy, reminders, missing players, line-up"),
    ("purge", "🧹", "Nettoyage", "Cleanup", "Salons vidés chaque jour", "Channels emptied every day"),
    ("setup", "⚙️", "Réglages et astuces", "Settings & tips",
     "Panneau, droits, allumage / arrêt, formats", "Panel, permissions, start / stop, formats"),
]
# Pages sans entrée dans le menu : page -> (section du menu, nom FR, nom EN)
SUBPAGES = {"lineup": ("war", "⚔️ War — 📋 Line-up", "⚔️ War — 📋 Line-up")}
TOPIC_KEYS = [key for key, *_ in TOPICS] + list(SUBPAGES)


def topic_name(key: str, lang: str) -> str:
    """Nom affiché d'une page."""
    if key in SUBPAGES:
        _, french, english = SUBPAGES[key]
        return tr(lang, french, english)
    for k, emoji, french, english, *_ in TOPICS:
        if k == key:
            return f"{emoji} {tr(lang, french, english)}"
    return key


def help_page(topic: str, lang: str) -> discord.Embed:
    """Page d'aide du sujet, dans la langue de la personne ("fr" ou "en")."""

    def t(french: str, english: str) -> str:
        return tr(lang, french, english)

    embed = discord.Embed(title=f"Toadette — {topic_name(topic, lang)}", color=HELP_COLOR)

    def add(french_name: str, english_name: str, french: str, english: str) -> None:
        embed.add_field(name=t(french_name, english_name), value=t(french, english)[:1024], inline=False)

    if topic == "sq":
        embed.description = t(
            "À partir du planning posté dans le salon SQ, Toadette publie un sondage par event, "
            "ouvre un fil privé (lobby) pour ceux qui peuvent jouer, puis supprime tout après l'event.",
            "From the schedule posted in the SQ channel, Toadette publishes one poll per event, "
            "opens a private thread (lobby) for those who can play, then deletes everything after the event.",
        )
        add(
            "1. Planning", "1. Schedule",
            "Un **auteur autorisé** poste dans le salon SQ un message avec des lignes comme :\n"
            "`` `#12` **3v3:** <t:TIMESTAMP:F> - <t:TIMESTAMP:R> ``\n"
            "• Par défaut, l'auteur autorisé est le salon d'annonces suivi `MK8DX 150cc Lounge #sq-schedule`.\n"
            "• Tout ce qui est au-dessus du planning est supprimé (sauf les épinglés), si l'option est activée.\n"
            "• Les events passés sont ignorés. Les autres messages (« ok »…) ne déclenchent rien.",
            "An **allowed author** posts a message in the SQ channel with lines like:\n"
            "`` `#12` **3v3:** <t:TIMESTAMP:F> - <t:TIMESTAMP:R> ``\n"
            "• By default, the allowed author is the followed announcement channel `MK8DX 150cc Lounge #sq-schedule`.\n"
            "• Everything above the schedule is deleted (except pinned messages), if the option is on.\n"
            "• Past events are ignored. Other messages (\"ok\"…) trigger nothing.",
        )
        add(
            "2. Sondage", "2. Poll",
            "**24h avant** l'event (par défaut) : sondage ✅ Can / ❓ Not sure / ❌ Can't. "
            "Un seul vote par personne : un nouveau vote retire l'ancien. La liste des votants "
            "se met à jour en direct. Un event plus proche que ce délai a son sondage tout de suite.",
            "**24h before** the event (default): ✅ Can / ❓ Not sure / ❌ Can't poll. "
            "One vote per person: a new vote removes the old one. The voter list updates live. "
            "An event closer than this delay gets its poll right away.",
        )
        add(
            "3. Lobby", "3. Lobby",
            "**1h avant** (par défaut) : fil privé `… - #12 - Lobby` avec tous les ✅, qui y sont pingés. "
            "Pas de lobby tant que personne n'a voté ✅ (réessayé chaque minute). Un ✅ ajouté plus tard "
            "rejoint le lobby, un ✅ retiré en sort. Si un lien d'inscription est réglé, le message explique "
            "comment inscrire les squads avec `!c`.",
            "**1h before** (default): private thread `… - #12 - Lobby` with every ✅, who are pinged. "
            "No lobby while nobody voted ✅ (retried every minute). A ✅ added later joins the lobby, "
            "a removed ✅ leaves it. If a registration link is set, the message explains how to register "
            "squads with `!c`.",
        )
        add(
            "4. Suppression et pings", "4. Deletion and pings",
            "**4h après le début** (par défaut) : le lobby et le sondage sont supprimés.\n"
            "**Pings** : messages envoyés chaque jour à heure fixe dans le salon SQ (ex. `@Lounge` à 9h). "
            "Chacun est supprimé dès qu'il n'y a plus de sondage au-dessus de lui (désactivable).",
            "**4h after the start** (default): the lobby and the poll are deleted.\n"
            "**Pings**: messages sent every day at a fixed time in the SQ channel (e.g. `@Lounge` at 9:00). "
            "Each one is deleted once no poll is left above it (can be turned off).",
        )
        add(
            "Commandes (Gérer le serveur)", "Commands (Manage Server)",
            "`/toadette sq salon [salon]` : salon SQ. Sans salon : SQ désactivées.\n"
            "`/toadette sq langue` : langue des lobbies (français, anglais ou les deux).\n"
            "`/toadette sq auteurs auteurs:` : noms d'utilisateur autorisés, séparés par des virgules.\n"
            "`/toadette sq delais [sondage] [lobby] [suppression]` : ex. `24h` `1h` `4h`. `lobby:0` = pas de lobby.\n"
            "`/toadette sq inscription [lien]` : lien du salon d'inscription (vide = aucun).\n"
            "`/toadette sq ping-ajouter heure texte` / `ping-retirer heure` : pings quotidiens.\n"
            "`/toadette sq options [vider-salon] [supprimer-pings]` : activer / désactiver.\n"
            "Tout se règle aussi dans `/toadette config` → SQ.",
            "`/toadette sq salon [salon]`: SQ channel. No channel: SQ off.\n"
            "`/toadette sq langue`: lobby language (French, English or both).\n"
            "`/toadette sq auteurs auteurs:`: allowed usernames, comma separated.\n"
            "`/toadette sq delais [sondage] [lobby] [suppression]`: e.g. `24h` `1h` `4h`. `lobby:0` = no lobby.\n"
            "`/toadette sq inscription [lien]`: registration channel link (empty = none).\n"
            "`/toadette sq ping-ajouter heure texte` / `ping-retirer heure`: daily pings.\n"
            "`/toadette sq options [vider-salon] [supprimer-pings]`: turn on / off.\n"
            "Everything can also be set in `/toadette config` → SQ.",
        )

    elif topic == "war":
        embed.description = t(
            "Chaque jour, un sondage par horaire de war, des rappels, et le nombre de joueurs qui "
            "manquent. Pour les subs pingés quand un joueur n'est pas en vocal : bouton **📋 Line-up** ci-dessous.",
            "Every day, one poll per war time, reminders, and how many players are missing. For subs "
            "pinged when a player isn't in voice: **📋 Line-up** button below.",
        )
        add(
            "Sondages", "Polls",
            "Chaque jour à **23:35** (par défaut), un sondage par horaire de war (**20h, 21h, 22h, 23h** "
            "par défaut) pour les 24h suivantes, titré « War 21 ». L'heure s'affiche à l'heure de chaque membre.\n"
            "Si le bot démarre en cours de journée, ou si un réglage war change, les sondages manquants "
            "des wars pas encore commencées sont postés.",
            "Every day at **23:35** (default), one poll per war time (**20:00, 21:00, 22:00, 23:00** "
            "by default) for the next 24 hours, titled \"War 21\". The time shows in each member's time zone.\n"
            "If the bot starts during the day, or a war setting changes, missing polls for wars that "
            "haven't started are posted.",
        )
        add(
            "Votes et Dropped", "Votes and Dropped",
            "On vote avec les **boutons** sous le sondage : ✅ Can / ❕ Can sub / ❔ Not sure / ❌ Can't. "
            "Un seul vote par personne. On peut changer de vote, mais pas le retirer.\n"
            "**Drop** : un ✅ ou ❕ qui clique ❌ **moins de 2h** avant la war (par défaut) passe en "
            "**✖️ Dropped**. Si le staff a choisi un salon des drops, une **popup demande d'abord "
            "pourquoi** : la raison est obligatoire, et le drop n'est fait qu'une fois la popup validée "
            "(la fermer ne change rien). Le staff reçoit alors dans son salon qui drop, quelle war, à "
            "quelle heure et pourquoi. Un Dropped qui revote ✅, ❕ ou ❔ sort de Dropped, et le staff "
            "en est aussi prévenu dans ce salon.",
            "Vote with the **buttons** under the poll: ✅ Can / ❕ Can sub / ❔ Not sure / ❌ Can't. "
            "One vote per person. You can change your vote, but not remove it.\n"
            "**Drop**: a ✅ or ❕ who clicks ❌ **less than 2h** before the war (default) becomes "
            "**✖️ Dropped**. If the staff chose a drops channel, a **popup first asks why**: the "
            "reason is required, and the drop only happens once the popup is confirmed (closing it "
            "changes nothing). The staff then get who dropped, which war, when and why in their "
            "channel. A Dropped player voting ✅, ❕ or ❔ again leaves Dropped, and the staff are told "
            "in that channel too.",
        )
        add(
            "Bouton Copier", "Copy button",
            "Sous chaque sondage. Il envoie à celui qui clique (lui seul le voit) les noms en texte "
            "simple : tout le monde, puis une liste par réponse. Désactivable : il disparaît aussi "
            "des sondages déjà postés.",
            "Under each poll. It sends the person who clicks (only they see it) the names as plain "
            "text: everyone, then one list per answer. Can be turned off: it also disappears from "
            "polls already posted.",
        )
        add(
            "Rappels et joueurs manquants", "Reminders and missing players",
            "**Rappels** : messages envoyés chaque jour à heure fixe dans le salon des wars, tels qu'ils "
            "sont écrits (les mentions de rôles pingent).\n"
            "**Joueurs manquants** : à **17h** (par défaut), une ligne `21:00 : +2` par war à qui il "
            "manque **1 à 3** joueurs pour être **6**. Seuls les ✅ comptent (pas les ❕). Le message "
            "réglé est envoyé avec `{manquants}` remplacé par ces lignes. Si aucune war n'est concernée, "
            "rien n'est envoyé.",
            "**Reminders**: messages sent every day at a fixed time in the war channel, as written "
            "(role mentions ping).\n"
            "**Missing players**: at **17:00** (default), one line `21:00 : +2` per war missing "
            "**1 to 3** players to reach **6**. Only ✅ count (not ❕). The set message is sent with "
            "`{manquants}` replaced by those lines. If no war qualifies, nothing is sent.",
        )
        add(
            "Commandes (Gérer le serveur)", "Commands (Manage Server)",
            "`/toadette war salon [salon]` : salon des wars. Sans salon : wars désactivées.\n"
            "`/toadette war langue` : langue du bouton Copier et de ses messages.\n"
            "`/toadette war titre titre:` : titre des sondages (« War »).\n"
            "`/toadette war horaires heures:` : ex. `20 21 22 23` ou `20h30 21h30`.\n"
            "`/toadette war heure-sondages heure:` : heure de publication (ex. `23:35`).\n"
            "`/toadette war rappel-ajouter heure texte` / `rappel-retirer heure`.\n"
            "`/toadette war manquants [heure] [joueurs] [max_manquants] [message]` : `heure:off` désactive.\n"
            "`/toadette war dropped duree:` : ex. `2h`, `0` = pas de Dropped.\n"
            "`/toadette war dropped-salon [salon]` : salon du staff pour les drops (vide = pas de raison).\n"
            "`/toadette war bouton-copier actif:`.\n"
            "Tout se règle aussi dans `/toadette config` → War. Les commandes `lineup-…` sont "
            "expliquées sur la page **📋 Line-up**.",
            "`/toadette war salon [salon]`: war channel. No channel: wars off.\n"
            "`/toadette war langue`: language of the Copy button and its messages.\n"
            "`/toadette war titre titre:`: poll title (\"War\").\n"
            "`/toadette war horaires heures:`: e.g. `20 21 22 23` or `20h30 21h30`.\n"
            "`/toadette war heure-sondages heure:`: posting time (e.g. `23:35`).\n"
            "`/toadette war rappel-ajouter heure texte` / `rappel-retirer heure`.\n"
            "`/toadette war manquants [heure] [joueurs] [max_manquants] [message]`: `heure:off` turns it off.\n"
            "`/toadette war dropped duree:`: e.g. `2h`, `0` = no Dropped.\n"
            "`/toadette war dropped-salon [salon]`: staff channel for drops (empty = no reason).\n"
            "`/toadette war bouton-copier actif:`.\n"
            "Everything can also be set in `/toadette config` → War. The `lineup-…` commands are "
            "explained on the **📋 Line-up** page.",
        )

    elif topic == "lineup":
        embed.description = t(
            "Le staff poste la line-up de la war. Peu avant la war, Toadette vérifie que les joueurs "
            "sont en vocal et, pour chaque absent, pinge un remplaçant tiré au hasard.",
            "Staff post the war line-up. Shortly before the war, Toadette checks that the players are "
            "in voice and, for each one missing, pings a random substitute.",
        )
        add(
            "Écrire la line-up", "Writing the line-up",
            "Dans le salon de la line-up, par exemple :\n"
            "```\nce soir 21h war contre la cf\nhost eux\nLU @A @B @C @D @E @F\nSUB @G @H\n```"
            "• **LU** (ou `Line-up`) : les joueurs. **SUB** : les remplaçants. Ils doivent être "
            "**mentionnés** (@pseudo) : un nom écrit en texte est ignoré. Une liste peut continuer à la ligne.\n"
            "• **L'heure** : la première heure du message (`21h`, `21h30`, `21:00` ou un timestamp Discord), "
            "le jour où la line-up est postée. Sans heure, c'est l'heure par défaut. Sans heure par défaut, "
            "la line-up est ignorée.\n"
            "• Une nouvelle line-up pour la même heure remplace l'ancienne (pour corriger).",
            "In the line-up channel, for example:\n"
            "```\ntonight 21h war vs cf\nhost them\nLU @A @B @C @D @E @F\nSUB @G @H\n```"
            "• **LU** (or `Line-up`): the players. **SUB**: the substitutes. They must be "
            "**mentioned** (@name): a name typed as text is ignored. A list can continue on the next line.\n"
            "• **The time**: the first time in the message (`21h`, `21h30`, `21:00` or a Discord timestamp), "
            "on the day the line-up is posted. With no time, the default time is used. With no default "
            "time, the line-up is ignored.\n"
            "• A new line-up for the same time replaces the old one (to fix it).",
        )
        add(
            "Vérification du vocal", "Voice check",
            "**9 min avant** la war (par défaut), chaque joueur LU qui n'est dans **aucun** des vocaux "
            "réglés est absent. Pour chaque absent, un SUB est tiré au hasard et pingé dans le salon "
            "de la line-up (un message par SUB, les absents ne sont pas nommés). S'il y a moins de SUB "
            "que d'absents, tous les SUB sont pingés. Sans SUB, rien n'est envoyé.\n"
            "• Chaque war n'est vérifiée qu'une fois.\n"
            "• Une line-up postée après l'heure de vérification n'est pas vérifiée.\n"
            "• Toadette doit pouvoir **voir les vocaux**, sinon tout le monde paraît absent.",
            "**9 min before** the war (default), each LU player who is in **none** of the set voice "
            "channels is missing. For each one, a random SUB is pinged in the line-up channel (one "
            "message per SUB, missing players aren't named). With fewer SUBs than missing players, "
            "every SUB is pinged. With no SUB, nothing is sent.\n"
            "• Each war is checked only once.\n"
            "• A line-up posted after the check time isn't checked.\n"
            "• Toadette must be able to **see the voice channels**, otherwise everyone looks missing.",
        )
        add(
            "Commandes (Gérer le serveur)", "Commands (Manage Server)",
            "`/toadette war lineup-salon [salon]` : salon où le staff poste la line-up. Sans salon : désactivé.\n"
            "`/toadette war lineup-vocaux vocal1 [vocal2] [vocal3]` : vocaux de la war (remplace la liste).\n"
            "`/toadette war lineup-reglages [delai] [heure-defaut] [message]` :\n"
            "  • `delai` : vérification avant la war, ex. `9m`.\n"
            "  • `heure-defaut` : heure si la line-up n'en donne pas, ex. `21h` (`off` = aucune).\n"
            "  • `message` : `{sub}` = le SUB pingé, `{heure}` = l'heure de la war.\n"
            "Tout se règle aussi dans `/toadette config` → War → bouton **📋 Line-up** (plus de 3 vocaux possibles).",
            "`/toadette war lineup-salon [salon]`: channel where staff post the line-up. No channel: off.\n"
            "`/toadette war lineup-vocaux vocal1 [vocal2] [vocal3]`: war voice channels (replaces the list).\n"
            "`/toadette war lineup-reglages [delai] [heure-defaut] [message]`:\n"
            "  • `delai`: check before the war, e.g. `9m`.\n"
            "  • `heure-defaut`: time if the line-up has none, e.g. `21h` (`off` = none).\n"
            "  • `message`: `{sub}` = the pinged SUB, `{heure}` = the war time.\n"
            "Everything can also be set in `/toadette config` → War → **📋 Line-up** button (more than 3 voice channels possible).",
        )

    elif topic == "purge":
        embed.description = t(
            "Chaque jour à l'heure réglée (**23:30** par défaut), Toadette vide les salons choisis. "
            "Les messages **épinglés** sont gardés. Pratique pour repartir chaque jour d'un salon "
            "propre (sondages de war, line-up…).",
            "Every day at the set time (**23:30** by default), Toadette empties the chosen channels. "
            "**Pinned** messages are kept. Handy to start each day with a clean channel "
            "(war polls, line-up…).",
        )
        add(
            "Commandes (Gérer le serveur)", "Commands (Manage Server)",
            "`/toadette nettoyage ajouter salon:` : vider ce salon chaque jour.\n"
            "`/toadette nettoyage retirer salon:` : ne plus le vider.\n"
            "`/toadette nettoyage heure heure:` : ex. `23:30`, `off` = désactivé.\n"
            "Tout se règle aussi dans `/toadette config` → Nettoyage.",
            "`/toadette nettoyage ajouter salon:`: empty this channel every day.\n"
            "`/toadette nettoyage retirer salon:`: stop emptying it.\n"
            "`/toadette nettoyage heure heure:`: e.g. `23:30`, `off` = turned off.\n"
            "Everything can also be set in `/toadette config` → Cleanup.",
        )

    elif topic == "setup":
        embed.description = t(
            "Comment régler Toadette, et les formats acceptés partout.",
            "How to set Toadette up, and the formats accepted everywhere.",
        )
        add(
            "Panneau /toadette config", "/toadette config panel",
            "Un menu pour choisir la section (Général, SQ, War, Nettoyage ; la line-up est dans War), des menus pour "
            "les salons, des boutons qui ouvrent des formulaires, et des boutons verts / gris pour les "
            "options. Chaque changement est enregistré tout de suite. Le panneau n'est visible que par "
            "toi et reste utilisable 15 min.",
            "A menu to pick the section (General, SQ, War, Cleanup; the line-up is inside War), menus for channels, "
            "buttons that open forms, and green / grey buttons for options. Every change is saved right "
            "away. Only you can see the panel, and it stays usable for 15 min.",
        )
        add(
            "Qui peut faire quoi", "Who can do what",
            "`/toadette help` est ouvert à tous. `/toadette config` et les commandes de réglage demandent "
            "la permission **Gérer le serveur**. Pour cacher `/toadette` à certains rôles : *Paramètres du "
            "serveur → Intégrations → Toadette*. Toutes les réponses ne sont visibles que par toi.",
            "`/toadette help` is open to everyone. `/toadette config` and the setting commands need the "
            "**Manage Server** permission. To hide `/toadette` from some roles: *Server Settings → "
            "Integrations → Toadette*. Every answer is visible only to you.",
        )
        add(
            "Messages d'allumage et d'arrêt", "Start and stop messages",
            "Toadette peut écrire dans un salon quand il s'allume (« ✅ Toadette est en ligne. ») et quand "
            "il s'éteint (« 💤 Toadette se désactive. »). Après une coupure brutale (panne, coupure de "
            "courant), le message d'arrêt est envoyé au redémarrage, juste avant celui d'allumage.\n"
            "`/toadette general statut [salon] [allumage] [arret]` : sans salon, plus aucun message. "
            "Aussi dans `/toadette config` → Général.",
            "Toadette can post in a channel when it starts (\"✅ Toadette est en ligne.\") and when it "
            "stops (\"💤 Toadette se désactive.\"). After a sudden stop (failure, power cut), the stop "
            "message is sent on restart, right before the start message.\n"
            "`/toadette general statut [salon] [allumage] [arret]`: with no channel, no message at all. "
            "Also in `/toadette config` → General.",
        )
        add(
            "Annonces de mise à jour", "Update announcements",
            "Quand Toadette est mis à jour, il l'annonce dans le salon choisi (« 🆕 Toadette a été mis "
            "à jour ! ») avec la liste des nouveautés, dans la langue choisie.\n"
            "`/toadette general mises-a-jour [salon] [langue]` : sans salon, plus d'annonce. "
            "Aussi dans `/toadette config` → Général.",
            "When Toadette is updated, it announces it in the chosen channel (\"🆕 Toadette has been "
            "updated!\") with the list of new features, in the chosen language.\n"
            "`/toadette general mises-a-jour [salon] [langue]`: with no channel, no announcement. "
            "Also in `/toadette config` → General.",
        )
        add(
            "Heures et durées", "Times and durations",
            "Toutes les heures sont celles du **fuseau du serveur** (`/toadette general fuseau fuseau:`, "
            "Europe/Paris par défaut).\n"
            "• Heures : `20`, `20h`, `20h30`, `23:35`. `off` à la place d'une heure désactive.\n"
            "• Durées : `24h`, `1h30`, `90m`, `1j`. Un nombre seul est en minutes.",
            "All times use the **server's time zone** (`/toadette general fuseau`, Europe/Paris by default).\n"
            "• Times: `20`, `20h`, `20h30`, `23:35`. `off` instead of a time turns it off.\n"
            "• Durations: `24h`, `1h30`, `90m`, `1d`. A number alone is in minutes.",
        )
        add(
            "Messages", "Messages",
            "• `@Nom du rôle` devient une vraie mention.\n"
            "• Dans une commande, `\\n` fait un retour à la ligne.\n"
            "• Dans les formulaires de rappels et de pings, chaque message commence par une ligne avec "
            "l'heure seule :\n```\n09:00\nOubliez pas de voter\n@Membres\n\n13:00\n…\n```",
            "• `@Role name` becomes a real mention.\n"
            "• In a command, `\\n` makes a line break.\n"
            "• In the reminder and ping forms, each message starts with a line holding only the time:\n"
            "```\n09:00\nDon't forget to vote\n@Members\n\n13:00\n…\n```",
        )
        add(
            "Tout désactiver", "Turning things off",
            "SQ, wars ou line-up : la commande `salon` (ou `lineup-salon`) sans salon, ou le bouton rouge du panneau.\n"
            "Lobbies : `/toadette sq delais lobby:0`. Dropped : `/toadette war dropped 0`. Joueurs manquants : "
            "`/toadette war manquants heure:off`. Nettoyage : `/toadette nettoyage heure off`. "
            "Bouton Copier, vidage du salon SQ, suppression des pings : boutons verts / gris du panneau.",
            "SQ, wars or line-up: the `salon` (or `lineup-salon`) command with no channel, or the panel's red button.\n"
            "Lobbies: `/toadette sq delais lobby:0`. Dropped: `/toadette war dropped 0`. Missing players: "
            "`/toadette war manquants heure:off`. Cleanup: `/toadette nettoyage heure off`. "
            "Copy button, SQ channel emptying, ping deletion: the panel's green / grey buttons.",
        )

    else:  # Accueil
        embed.description = t(
            "Toadette organise les events du serveur. **Choisis une partie dans le menu ci-dessous** "
            "pour avoir le détail et toutes les commandes.",
            "Toadette runs the server's events. **Pick a part in the menu below** for the details "
            "and every command.",
        )
        add(
            "🎮 SQ", "🎮 SQ",
            "Planning → sondage de dispo → lobby privé pour les ✅ → tout est supprimé après l'event.",
            "Schedule → availability poll → private lobby for the ✅ → everything deleted after the event.",
        )
        add(
            "⚔️ War", "⚔️ War",
            "Un sondage par horaire de war chaque jour, Dropped, bouton Copier, rappels et joueurs manquants.\n"
            "**📋 Line-up** : 9 min avant la war, un SUB est pingé pour chaque joueur de la line-up absent du vocal.",
            "One poll per war time every day, Dropped, Copy button, reminders and missing players.\n"
            "**📋 Line-up**: 9 min before the war, a SUB is pinged for each line-up player missing from voice.",
        )
        add(
            "🧹 Nettoyage", "🧹 Cleanup",
            "Les salons choisis sont vidés chaque jour (épinglés gardés).",
            "The chosen channels are emptied every day (pinned messages kept).",
        )
        add(
            "⚙️ Réglages et astuces", "⚙️ Settings & tips",
            "`/toadette config` (réservé à **Gérer le serveur**), messages d'allumage et d'arrêt, annonces de mise à jour, "
            "formats des heures et des messages, comment tout désactiver.",
            "`/toadette config` (needs **Manage Server**), start and stop messages, update announcements, time and message "
            "formats, how to turn things off.",
        )
    embed.set_footer(text=t(
        "Les valeurs « par défaut » peuvent avoir été changées sur ce serveur : /toadette config les affiche.",
        "\"Default\" values may have been changed on this server: /toadette config shows them.",
    ))
    return embed


class HelpView(discord.ui.View):
    """Menu des pages d'aide (le message n'est visible que par la personne)."""

    def __init__(self, lang: str, topic: str = "home") -> None:
        super().__init__(timeout=15 * 60)
        self.add_item(HelpSelect(lang, topic))
        # La line-up fait partie de War : on passe de l'une à l'autre par un bouton
        if topic == "war":
            self.add_item(HelpPageButton(lang, "lineup", "📋 Line-up"))
        elif topic == "lineup":
            self.add_item(HelpPageButton(lang, "war", tr(lang, "⚔️ Retour à War", "⚔️ Back to War")))


class HelpSelect(discord.ui.Select):
    """Choix de la page affichée."""

    def __init__(self, lang: str, topic: str) -> None:
        self.lang = lang
        super().__init__(
            placeholder=tr(lang, "Que veux-tu savoir ?", "What do you want to know?"),
            options=[
                discord.SelectOption(
                    label=tr(lang, french, english),
                    value=key,
                    emoji=emoji,
                    description=tr(lang, summary_fr, summary_en)[:100],
                    default=key == SUBPAGES.get(topic, (topic,))[0],
                )
                for key, emoji, french, english, summary_fr, summary_en in TOPICS
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        topic = self.values[0]
        await interaction.response.edit_message(
            embed=help_page(topic, self.lang), view=HelpView(self.lang, topic)
        )


class HelpPageButton(discord.ui.Button):
    """Ouvre une page liée (War <-> line-up)."""

    def __init__(self, lang: str, page: str, label: str) -> None:
        super().__init__(label=label, style=discord.ButtonStyle.secondary, row=1)
        self.lang = lang
        self.page = page

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(
            embed=help_page(self.page, self.lang), view=HelpView(self.lang, self.page)
        )
