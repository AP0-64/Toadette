"""Journal des mises à jour, annoncé dans le salon « mises à jour » de chaque serveur.

Pour une nouvelle mise à jour, ajouter un identifiant unique EN HAUT de la liste, et ses
nouveautés sous la clé « changelog.<identifiant> » dans chaque fichier de bot/locales. Au
prochain démarrage sur le NAS, les entrées pas encore annoncées sont envoyées. Sans nouvelle
entrée, une modification du code est quand même annoncée, avec un message générique.
"""

# La plus récente en premier
CHANGELOG: list[str] = [
    "2026-12-29-langues",
    "2026-12-14-panneau",
    "2026-12-14",
    "2026-12-02",
]
