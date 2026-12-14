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
    ("sq", "🎮", "SQ", "SQ", "Planning, sondages du jour, lobbies, rappels", "Schedule, daily polls, lobbies, reminders"),
    ("war", "⚔️", "War", "War",
     "Sondages, drops et raisons, Copier, rappels, manquants, line-up",
     "Polls, Dropped, Copy, reminders, missing players, line-up"),
    ("reminders", "⏰", "Rappels", "Reminders",
     "Messages programmés, répétés ou non", "Scheduled messages, repeated or not"),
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
            "Toadette retient le planning posté dans le salon SQ. Chaque jour, comme pour les wars, elle "
            "vide le salon puis poste les sondages du jour, et ouvre un fil privé (lobby) avant chaque SQ.",
            "Toadette remembers the schedule posted in the SQ channel. Every day, as for wars, she empties "
            "the channel then posts the day's polls, and opens a private thread (lobby) before each SQ.",
        )
        add(
            "1. Planning", "1. Schedule",
            "Un **auteur autorisé** poste dans le salon SQ un message avec des lignes comme :\n"
            "`` `#12` **3v3:** <t:TIMESTAMP:F> - <t:TIMESTAMP:R> ``\n"
            "• Par défaut, l'auteur autorisé est le salon d'annonces suivi `MK8DX 150cc Lounge #sq-schedule`.\n"
            "• Il est retenu même une fois son message supprimé, jusqu'au prochain planning. Épingle-le pour "
            "qu'il reste visible.\n"
            "• Les autres messages (« ok »…) ne déclenchent rien.",
            "An **allowed author** posts a message in the SQ channel with lines like:\n"
            "`` `#12` **3v3:** <t:TIMESTAMP:F> - <t:TIMESTAMP:R> ``\n"
            "• By default, the allowed author is the followed announcement channel `MK8DX 150cc Lounge #sq-schedule`.\n"
            "• It is remembered even once its message is deleted, until the next schedule. Pin it to keep "
            "it visible.\n"
            "• Other messages (\"ok\"…) trigger nothing.",
        )
        add(
            "2. Chaque jour", "2. Every day",
            "• À **23:30** (par défaut), le salon SQ est **entièrement vidé**, sauf les messages épinglés.\n"
            "• À **23:35** (par défaut), un sondage est posté par SQ des 24h suivantes.\n"
            "• **Rappels** : messages envoyés à heure fixe dans le salon SQ (ex. `@Lounge` à 9h), seulement "
            "s'il reste une SQ à venir dans la journée.\n"
            "Un planning posté dans la journée a ses sondages du jour tout de suite.",
            "• At **23:30** (default), the SQ channel is **completely emptied**, except pinned messages.\n"
            "• At **23:35** (default), one poll is posted per SQ in the next 24 hours.\n"
            "• **Reminders**: messages sent at a fixed time in the SQ channel (e.g. `@Lounge` at 9:00), only "
            "if an SQ is still to come that day.\n"
            "A schedule posted during the day gets that day's polls right away.",
        )
        add(
            "3. Sondages", "3. Polls",
            "Les mêmes que pour les wars : votes par boutons, un seul par personne, bouton Copier. "
            "**❕ Can sub** et **✖️ Dropped** sont désactivés par défaut pour les SQ, et s'activent "
            "indépendamment de ceux des wars (voir la page War pour leur fonctionnement).",
            "Same as for wars: votes with buttons, one per person, Copy button. **❕ Can sub** and "
            "**✖️ Dropped** are off by default for SQs, and are turned on separately from the war ones "
            "(see the War page for how they work).",
        )
        add(
            "4. Lobby", "4. Lobby",
            "**1h avant** (par défaut) : fil privé `… - #12 - Lobby` avec tous les ✅, qui y sont pingés. "
            "Pas de lobby (ni de ping) tant qu'il n'y a pas assez de ✅ pour une squad : 3 en 3v3, 2 en 2v2… Qui passe à ✅ plus tard rejoint le lobby, qui quitte "
            "✅ en sort. Si un lien d'inscription est réglé, le message explique comment inscrire les squads "
            "avec `!c`. Le lobby est supprimé **4h après le début** (par défaut).",
            "**1h before** (default): private thread `… - #12 - Lobby` with every ✅, who are pinged. "
            "No lobby (and no ping) until there are enough ✅ for one squad: 3 in 3v3, 2 in 2v2… Anyone switching to ✅ later joins the lobby, anyone leaving ✅ is "
            "removed. If a registration link is set, the message explains how to register squads with `!c`. "
            "The lobby is deleted **4h after the start** (default).",
        )
        add(
            "Commandes (Gérer le serveur)", "Commands (Manage Server)",
            "`/toadette sq salon [salon]` : sans salon, SQ désactivées.\n"
            "`/toadette sq langue` · `auteurs` · `inscription [lien]`\n"
            "`/toadette sq heure-nettoyage heure:` : `off` = jamais vidé.\n"
            "`/toadette sq heure-sondages heure:`\n"
            "`/toadette sq delais [lobby] [suppression]` : ex. `1h` `4h`. `lobby:0` = pas de lobby.\n"
            "`/toadette sq rappel-ajouter heure texte` / `rappel-retirer heure`\n"
            "`/toadette sq categories [sub] [dropped]` : activer / désactiver.\n"
            "`/toadette sq dropped duree:` · `dropped-salon [salon]` · `bouton-copier actif:`\n"
            "Tout se règle aussi dans `/toadette config` → SQ.",
            "`/toadette sq salon [salon]`: no channel, SQ off.\n"
            "`/toadette sq langue` · `auteurs` · `inscription [lien]`\n"
            "`/toadette sq heure-nettoyage heure:`: `off` = never emptied.\n"
            "`/toadette sq heure-sondages heure:`\n"
            "`/toadette sq delais [lobby] [suppression]`: e.g. `1h` `4h`. `lobby:0` = no lobby.\n"
            "`/toadette sq rappel-ajouter heure texte` / `rappel-retirer heure`\n"
            "`/toadette sq categories [sub] [dropped]`: turn on / off.\n"
            "`/toadette sq dropped duree:` · `dropped-salon [salon]` · `bouton-copier actif:`\n"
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
            "en est aussi prévenu dans ce salon.\n"
            "**❕ Can sub** et **✖️ Dropped** peuvent être désactivés (séparément des SQ).",
            "Vote with the **buttons** under the poll: ✅ Can / ❕ Can sub / ❔ Not sure / ❌ Can't. "
            "One vote per person. You can change your vote, but not remove it.\n"
            "**Drop**: a ✅ or ❕ who clicks ❌ **less than 2h** before the war (default) becomes "
            "**✖️ Dropped**. If the staff chose a drops channel, a **popup first asks why**: the "
            "reason is required, and the drop only happens once the popup is confirmed (closing it "
            "changes nothing). The staff then get who dropped, which war, when and why in their "
            "channel. A Dropped player voting ✅, ❕ or ❔ again leaves Dropped, and the staff are told "
            "in that channel too.\n"
            "**❕ Can sub** and **✖️ Dropped** can be turned off (separately from SQs).",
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
            "`/toadette war categories [sub] [dropped]` : activer / désactiver.\n"
            "`/toadette war dropped duree:` : délai, ex. `2h`.\n"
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
            "`/toadette war categories [sub] [dropped]`: turn on / off.\n"
            "`/toadette war dropped duree:`: window, e.g. `2h`.\n"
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

    elif topic == "reminders":
        embed.description = t(
            "Un message de ton choix, dans le salon de ton choix, au jour et à l'heure de ton choix, "
            "envoyé une seule fois ou répété.",
            "Any message, in any channel, on any day and time, sent once or repeated.",
        )
        add(
            "Jour et répétition", "Day and repeat",
            "• **Jour** : `25/12`, `25/12/2027`, `demain`, `lundi`… Vide : la prochaine fois qu'il est cette heure.\n"
            "• **Répétition** : `non`, `1 jour`, `3 jours`, `2 semaines`, `1 mois`, `6h`… "
            "Elle part de la première date : un rappel mensuel du 31 tombe le dernier jour des mois plus courts.\n"
            "• Un rappel non répété disparaît de la liste une fois envoyé.\n"
            "• Si Toadette était éteinte à l'heure prévue, le rappel part au redémarrage s'il a moins d'une heure "
            "de retard. Sinon, il est sauté.\n"
            "• 25 rappels au maximum par serveur.",
            "• **Day**: `25/12` (day/month), `25/12/2027`, `tomorrow`, `monday`… Empty: the next time it is that hour.\n"
            "• **Repeat**: `no`, `1 day`, `3 days`, `2 weeks`, `1 month`, `6h`… "
            "It counts from the first date: a monthly reminder on the 31st falls on the last day of shorter months.\n"
            "• A non-repeated reminder leaves the list once sent.\n"
            "• If Toadette was off at the set time, the reminder is sent on restart if it is less than an hour "
            "late. Otherwise, it is skipped.\n"
            "• 25 reminders at most per server.",
        )
        add(
            "Commandes (Gérer le serveur)", "Commands (Manage Server)",
            "`/toadette rappel ajouter salon heure texte [jour] [repetition]`\n"
            "`/toadette rappel retirer rappel:` · `/toadette rappel liste`\n"
            "Pour **modifier** un rappel : `/toadette config` → Rappels.\n"
            "Les rappels quotidiens des SQ et des wars se règlent dans leurs propres sections.",
            "`/toadette rappel ajouter salon heure texte [jour] [repetition]`\n"
            "`/toadette rappel retirer rappel:` · `/toadette rappel liste`\n"
            "To **edit** a reminder: `/toadette config` → Reminders.\n"
            "The daily SQ and war reminders are set in their own sections.",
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
            "Un menu pour choisir la section (Général, SQ, War, Rappels, Nettoyage ; la line-up est dans War), des menus pour "
            "les salons, des boutons qui ouvrent des formulaires, et des boutons verts / gris pour les "
            "options. Chaque changement est enregistré tout de suite. Le panneau n'est visible que par "
            "toi et reste utilisable 15 min.",
            "A menu to pick the section (General, SQ, War, Reminders, Cleanup; the line-up is inside War), menus for channels, "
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
            "• Dans les formulaires de rappels SQ et War, chaque message commence par une ligne avec "
            "l'heure seule :\n```\n09:00\nOubliez pas de voter\n@Membres\n\n13:00\n…\n```",
            "• `@Role name` becomes a real mention.\n"
            "• In a command, `\\n` makes a line break.\n"
            "• In the SQ and War reminder forms, each message starts with a line holding only the time:\n"
            "```\n09:00\nDon't forget to vote\n@Members\n\n13:00\n…\n```",
        )
        add(
            "Tout désactiver", "Turning things off",
            "SQ, wars ou line-up : la commande `salon` (ou `lineup-salon`) sans salon, ou le bouton rouge du panneau.\n"
            "Lobbies : `/toadette sq delais lobby:0`. Vidage du salon SQ : `/toadette sq heure-nettoyage off`. Joueurs manquants : "
            "`/toadette war manquants heure:off`. Nettoyage : `/toadette nettoyage heure off`. "
            "Bouton Copier, Can sub, Dropped : boutons verts / gris du panneau.",
            "SQ, wars or line-up: the `salon` (or `lineup-salon`) command with no channel, or the panel's red button.\n"
            "Lobbies: `/toadette sq delais lobby:0`. SQ channel emptying: `/toadette sq heure-nettoyage off`. Missing players: "
            "`/toadette war manquants heure:off`. Cleanup: `/toadette nettoyage heure off`. "
            "Copy button, Can sub, Dropped: the panel's green / grey buttons.",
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
            "Planning → salon vidé et sondages du jour postés chaque jour → lobby privé pour les ✅.",
            "Schedule → channel emptied and day's polls posted every day → private lobby for the ✅.",
        )
        add(
            "⚔️ War", "⚔️ War",
            "Un sondage par horaire de war chaque jour, Dropped, bouton Copier, rappels et joueurs manquants.\n"
            "**📋 Line-up** : 9 min avant la war, un SUB est pingé pour chaque joueur de la line-up absent du vocal.",
            "One poll per war time every day, Dropped, Copy button, reminders and missing players.\n"
            "**📋 Line-up**: 9 min before the war, a SUB is pinged for each line-up player missing from voice.",
        )
        add(
            "⏰ Rappels", "⏰ Reminders",
            "Un message au jour et à l'heure de ton choix, répété ou non.",
            "A message on the day and time of your choice, repeated or not.",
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
