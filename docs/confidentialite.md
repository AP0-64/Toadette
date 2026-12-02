# Politique de confidentialité de Toadette

*Dernière mise à jour : 2 décembre 2026* · [English version below](#privacy-policy)

Toadette est un bot Discord développé et hébergé à titre personnel par **ap0_64**. Cette page explique quelles données il utilise, pourquoi, et comment les faire supprimer.

## 1. Données enregistrées

Pour chaque serveur, Toadette enregistre **les réglages choisis par ses administrateurs** :

- l'identifiant du serveur et son fuseau horaire ;
- les identifiants des salons utilisés (SQ, war, drops, line-up, vocaux, nettoyage, messages d'allumage et d'arrêt, annonces de mise à jour) ;
- les heures, durées, titres et textes des messages (rappels, pings, appel des remplaçants, allumage et arrêt), qui peuvent contenir des mentions de rôles ;
- les noms d'utilisateur Discord autorisés à poster le planning SQ.

Il enregistre aussi **les votes aux sondages de war** : identifiant Discord, pseudo et réponse de chaque votant (Discord ne garde pas les clics sur les boutons). Ils sont effacés quand le salon des wars est nettoyé, et au plus tard 7 jours après le sondage.

Ces données sont stockées dans une base de données sur un serveur personnel situé en France. Le bot y garde aussi l'heure de son dernier signe de vie et une empreinte de son code, qui ne contiennent aucune donnée personnelle.

## 2. Données lues sans être enregistrées

- **Le contenu des messages** des salons configurés, uniquement pour y repérer le planning des events et la line-up des wars. Les messages ne sont pas copiés ni conservés.
- **Les réactions aux sondages SQ** (qui vote quoi), pour un seul vote par personne et les lobbies. Ces votes restent sur Discord. Le bot n'en garde qu'une copie temporaire en mémoire, effacée à chaque redémarrage.
- **La raison d'un drop** : quand un joueur quitte une war peu avant le début, la raison qu'il écrit est envoyée dans le salon du staff choisi par le serveur, ainsi que son nouveau vote s'il change ensuite d'avis. Le bot ne les garde pas ; ils restent dans ce salon Discord.
- **Qui est dans les vocaux** réglés pour la line-up, vérifié une seule fois peu avant chaque war pour savoir s'il faut appeler un remplaçant. Cette information n'est pas enregistrée.

## 3. Ajout du bot sur un serveur

Quand Toadette est ajouté à un serveur, il lit dans le journal d'audit qui l'a ajouté, pour envoyer à cette personne un message de présentation en privé. Le nom de cette personne et celui du serveur sont aussi signalés au développeur sur son serveur Discord privé.

## 4. Journaux techniques

Le bot écrit des journaux techniques (démarrage, erreurs). Ils peuvent contenir un nom de serveur ou d'utilisateur lié à une erreur. Ils sont limités en taille et remplacés automatiquement. Quand le bot plante ou s'arrête brutalement, une alerte avec le message d'erreur est envoyée au développeur sur son serveur Discord privé.

## 5. Partage

Aucune donnée n'est vendue, partagée avec des tiers ni utilisée à des fins publicitaires. Toadette ne fonctionne qu'à travers Discord, qui traite aussi ces données selon sa propre [politique de confidentialité](https://discord.com/privacy).

## 6. Conservation et suppression

Les réglages d'un serveur sont conservés tant que Toadette sert sur ce serveur. Les votes aux sondages de war le sont 7 jours au plus. Pour les faire supprimer, ou pour toute question sur vos données, contactez **ap0_64** sur Discord ou ouvrez une issue sur [GitHub](https://github.com/AP0-64/Toadette/issues). La demande sera traitée dans les meilleurs délais.

## 7. Modifications

Cette politique peut évoluer. La version à jour est toujours disponible sur cette page.

Voir aussi les [Conditions d'utilisation](conditions.md).

---

# Privacy Policy

*Last updated: December 2, 2026*

Toadette is a Discord bot developed and hosted privately by **ap0_64**. This page explains what data it uses, why, and how to have it deleted.

## 1. Data stored

For each server, Toadette stores **the settings chosen by its administrators**:

- the server ID and its time zone;
- the IDs of the channels it uses (SQ, war, drops, line-up, voice channels, cleanup, start and stop messages, update announcements);
- times, durations, titles and texts of messages (reminders, pings, substitute calls, start and stop), which may include role mentions;
- the Discord usernames allowed to post the SQ schedule.

It also stores **war poll votes**: each voter's Discord ID, display name and answer (Discord doesn't keep button clicks). They are deleted when the war channel is cleaned up, and at the latest 7 days after the poll.

This data is kept in a database on a private server located in France. The bot also keeps the time of its last sign of life and a fingerprint of its code there, which contain no personal data.

## 2. Data read but not stored

- **Message content** in configured channels, only to detect event schedules and war line-ups. Messages are not copied or kept.
- **SQ poll reactions** (who votes what), to allow one vote per person and to run lobbies. Votes stay on Discord. The bot only keeps a temporary copy in memory, cleared whenever it restarts.
- **The reason for a drop**: when a player leaves a war shortly before it starts, the reason they write is sent to the staff channel chosen by the server, along with their new vote if they change their mind later. The bot doesn't keep them; they stay in that Discord channel.
- **Who is in the voice channels** set for the line-up, checked only once shortly before each war to know whether a substitute must be called. This is not stored.

## 3. When the bot is added to a server

When Toadette is added to a server, it reads the audit log to find who added it and sends that person a private welcome message. That person's name and the server's name are also reported to the developer on his private Discord server.

## 4. Technical logs

The bot writes technical logs (startup, errors). They may include a server or user name tied to an error. They are size-limited and overwritten automatically. When the bot crashes or stops suddenly, an alert with the error message is sent to the developer on his private Discord server.

## 5. Sharing

No data is sold, shared with third parties, or used for advertising. Toadette only works through Discord, which also processes this data under its own [privacy policy](https://discord.com/privacy).

## 6. Retention and deletion

A server's settings are kept while Toadette is used on that server. War poll votes are kept 7 days at most. To have them deleted, or for any question about your data, contact **ap0_64** on Discord or open an issue on [GitHub](https://github.com/AP0-64/Toadette/issues). Requests are handled as soon as possible.

## 7. Changes

This policy may change. The current version is always available on this page.

See also the [Terms of Service](conditions.md#terms-of-service).
