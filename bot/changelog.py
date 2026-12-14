"""Journal des mises à jour, annoncé dans le salon « mises à jour » de chaque serveur.

Pour une nouvelle mise à jour, ajouter une entrée EN HAUT de la liste (identifiant
unique, puis les nouveautés en français et en anglais). Au prochain démarrage sur le
NAS, les entrées pas encore annoncées sont envoyées. Sans nouvelle entrée, une
modification du code est quand même annoncée, avec un message générique.
"""

# (identifiant, nouveautés FR, nouveautés EN) : la plus récente en premier
CHANGELOG: list[tuple[str, list[str], list[str]]] = [
    (
        "2026-12-14-panneau",
        [
            "**Nouveau panneau de réglages** : `/toadette config` s'ouvre sur un accueil qui montre l'état de "
            "chaque section, avec une page par thème et un bouton par réglage.",
        ],
        [
            "**New settings panel**: `/toadette config` opens on a home page showing the state of each "
            "section, with one page per theme and one button per setting.",
        ],
    ),
    (
        "2026-12-14",
        [
            "**SQ comme les wars** : chaque jour, le salon SQ est vidé (23:30 par défaut) puis les sondages "
            "des SQ des 24h suivantes sont postés (23:35). Mêmes sondages à boutons que les wars.",
            "**Lobby SQ** : créé seulement s'il y a assez de ✅ pour une squad (3 en 3v3, 2 en 2v2…).",
            "**Can sub et Dropped** s'activent ou se désactivent séparément pour les wars et les SQ "
            "(désactivés au départ pour les SQ).",
            "**Rappels libres** : n'importe quel message, au jour et à l'heure de ton choix, répété ou non "
            "(`/toadette config` → Rappels).",
        ],
        [
            "**SQs like wars**: every day, the SQ channel is emptied (23:30 by default) then the polls for "
            "the next 24 hours' SQs are posted (23:35). Same button polls as wars.",
            "**SQ lobby**: only created once there are enough ✅ for one squad (3 in 3v3, 2 in 2v2…).",
            "**Can sub and Dropped** are turned on or off separately for wars and SQs (off at first for SQs).",
            "**Custom reminders**: any message, on the day and time of your choice, repeated or not "
            "(`/toadette config` → Reminders).",
        ],
    ),
    (
        "2026-12-02",
        [
            "**Line-up de war** : 9 min avant la war, un SUB est pingé pour chaque joueur de la "
            "line-up absent du vocal (`/toadette config` → War → 📋 Line-up).",
            "**Sondages de war à boutons** : on peut changer son vote, mais plus le retirer. Un ✅/❕ "
            "qui clique ❌ peu avant la war doit donner une "
            "raison, envoyée au staff. S'il change ensuite d'avis, le staff est aussi prévenu "
            "(`/toadette config` → War → ✖️ Drops).",
            "**Aide** : `/toadette help` détaille chaque partie, à choisir dans un menu.",
            "**Messages d'allumage et d'arrêt**, et annonce des mises à jour "
            "(`/toadette config` → Général).",
        ],
        [
            "**War line-up**: 9 min before the war, a SUB is pinged for each line-up player "
            "missing from voice (`/toadette config` → War → 📋 Line-up).",
            "**War polls with buttons**: you can change your vote, but no longer remove it. A ✅/❕ "
            "who clicks ❌ shortly before the war must give a "
            "reason, sent to the staff. If they change their mind later, the staff are told too "
            "(`/toadette config` → War → ✖️ Drops).",
            "**Help**: `/toadette help` details each part, picked from a menu.",
            "**Start and stop messages**, and update announcements (`/toadette config` → General).",
        ],
    ),
]
