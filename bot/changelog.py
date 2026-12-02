"""Journal des mises à jour, annoncé dans le salon « mises à jour » de chaque serveur.

Pour une nouvelle mise à jour, ajouter une entrée EN HAUT de la liste (identifiant
unique, puis les nouveautés en français et en anglais). Au prochain démarrage sur le
NAS, les entrées pas encore annoncées sont envoyées. Sans nouvelle entrée, une
modification du code est quand même annoncée, avec un message générique.
"""

# (identifiant, nouveautés FR, nouveautés EN) : la plus récente en premier
CHANGELOG: list[tuple[str, list[str], list[str]]] = [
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
