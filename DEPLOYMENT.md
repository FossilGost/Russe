# Mettre Slovo sur Internet

Slovo dispose de comptes avec identifiant et mot de passe, de données séparées par utilisateur et d’une configuration pour **Portainer avec PostgreSQL et stockage persistant**. Aucune publication n’est effectuée automatiquement. Le domaine, le serveur et leurs accès restent à fournir.

## Ce qui est enregistré

- Préférences : pseudo, thème, voix, vitesse, objectif, durée, son, orthographe, volume et clavier.
- Apprentissage : réponses, XP, niveaux, séries, favoris, maîtrise, révisions, historique et session en cours.
- Cours : bouton « Marquer ce cours comme terminé », conservé par compte.

Les bonnes réponses et les préférences du formulaire sont sauvegardées à leur validation. Volume et clavier sont synchronisés après une courte pause ; une alerte apparaît si la connexion échoue. Les changements ne sont pas synchronisés instantanément entre deux onglets déjà ouverts : recharger la page pour retrouver les derniers réglages du compte.

Les mots de passe sont hachés avec scrypt. L’accès nécessite une connexion, les formulaires utilisent un jeton CSRF et les essais de connexion sont limités dans la base de données, y compris après un redémarrage. Une session dure au maximum sept jours. Changer le mot de passe ou se déconnecter invalide les autres sessions du compte également.

## Garder ton ancien profil local

Au premier démarrage de cette version, la base historique est copiée dans `instance/slovo.pre-accounts-<date>.sqlite3`, puis migrée dans une transaction. Les identifiants des mots, les réponses et les XP restent conservés. L’ancien profil n’est jamais attribué à la première personne qui s’inscrit sur le site.

Avant de publier, depuis PowerShell dans ce dossier :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -c requirements.lock
.\.venv\Scripts\python.exe -m flask --app wsgi:app claim-local monidentifiant
```

La commande demande un nouveau mot de passe (15 caractères minimum), puis sa confirmation. Aucun mot de passe par défaut n’existe. Connecte-toi ensuite avec cet identifiant pour retrouver ton ancien profil. La commande refuse de réattribuer un profil déjà rattaché. Les comptes créés par inscription démarrent avec une progression vide.

Pour utiliser le site localement : `demarrer.bat`, puis connexion ou inscription. Pour tester le serveur WSGI local : `python serve.py`, adresse `http://127.0.0.1:8080`.

## Déployer ou mettre à jour dans Portainer

Utilise le stack Git existant sur **Docker Standalone** pour conserver les volumes de Slovo. Pour une première installation, crée un stack **Git repository**, choisis ta branche et indique `compose.yaml`. Le DNS de `SLOVO_DOMAIN` doit pointer vers le serveur et Caddy doit pouvoir ouvrir les ports 80 et 443.

Dans **Environment variables**, renseigne ces valeurs :

| Variable | Valeur |
| --- | --- |
| `SLOVO_DOMAIN` | Le domaine seul, sans `https://`. |
| `SECRET_KEY` | La clé du stack existant ou une nouvelle clé aléatoire d’au moins 32 caractères. |
| `POSTGRES_ADMIN_PASSWORD` | Mot de passe du compte PostgreSQL `postgres`. |
| `SLOVO_POSTGRES_PASSWORD` | Mot de passe distinct de l’utilisateur `slovo`, propriétaire de la base de l’application. |
| `ADMINER_PORT` | Port local du serveur pour Adminer, `8081` par défaut. |
| `ALLOW_REGISTRATION` | `0` pour fermer les nouvelles inscriptions. |

Génère chaque secret avec `python -c 'import secrets; print(secrets.token_hex(32))'`. Garde les mots de passe PostgreSQL stables entre redéploiements. Sur un volume existant, changer une variable seule ne modifie pas le mot de passe dans PostgreSQL. Hors Portainer, place les mêmes variables dans `.env` et lance `docker compose up -d --build`.

### Reprendre les données SQLite

1. Avant le premier redéploiement, arrête l’ancien conteneur `app` et garde une copie privée de sa base SQLite ou une sauvegarde cohérente du service `backup`.
2. Redéploie **le même stack**, avec son volume `slovo_data`. Il doit contenir `/data/slovo.sqlite3` au démarrage initial de la nouvelle application. Pour transférer une base d’une autre machine, copie sa sauvegarde dans ce volume **avant** le premier démarrage de `app`. Le fichier doit être lisible par l’UID `10001`.
3. Au démarrage, Slovo copie SQLite et transfère les comptes, les préférences, les parties, les réponses et les résultats des leçons dans une transaction PostgreSQL. Les identifiants et les mots de passe hachés sont conservés. Le fichier SQLite d’origine reste disponible. Si PostgreSQL contient déjà des données et découvre une SQLite jamais importée, Slovo stoppe l’import pour éviter un écrasement.
4. Ouvre `https://ton-domaine/health`, reconnecte-toi et vérifie l’XP, les favoris et les résultats des leçons. Dans Adminer, la ligne `sqlite-import-v1` de `slovo_migrations` confirme le transfert. Si l’ancien profil était encore sans compte, exécute `docker compose exec app python -m flask --app wsgi:app claim-local monidentifiant`.

Le volume `postgres_data` conserve les comptes et le catalogue lors des redéploiements. `slovo_data` conserve le cache audio. Garde le nom du stack et ses volumes pour les mises à jour suivantes. [Image PostgreSQL](https://hub.docker.com/_/postgres) · [Volumes Docker](https://docs.docker.com/reference/compose-file/volumes/)

### Ouvrir Adminer

Depuis ton ordinateur, ouvre un tunnel SSH vers le serveur :

```sh
ssh -N -L 8081:127.0.0.1:8081 utilisateur@ton-serveur
```

Ouvre `http://127.0.0.1:8081`. Choisis **PostgreSQL**, serveur **db**, utilisateur **slovo**, mot de passe **SLOVO_POSTGRES_PASSWORD** et base **slovo**. Adapte le deuxième `8081` dans la commande si tu changes `ADMINER_PORT`. Le port Adminer est lié à l’interface locale du serveur. PostgreSQL communique avec l’application sur le réseau interne du stack. [Image Adminer](https://hub.docker.com/_/adminer)

## Ajouter du contenu par SQL

Slovo charge son catalogue initial une fois, puis lit les tables ci-dessous à chaque nouvelle requête qui en a besoin. Dans Adminer, utilise **Commande SQL** ou **Importer** avec un fichier SQL UTF-8, puis recharge la page Slovo.

| Table | Champs à renseigner |
| --- | --- |
| `vocabulary` | `id` entier positif inédit, `ru`, `fr`, `category` et `source` avec le code de la référence. Les nouvelles catégories sont accessibles dès 0 XP. |
| `vocabulary_sources` | `code` inédit et `label` affiché aux élèves. |
| `courses` | `slug` inédit, `position` entière positive inédite, `content` JSONB. Prends une ligne existante pour modèle. Dans `examples`, référence des mots présents dans le vocabulaire. Pour un cours sans catégorie, utilise `"category": null`. |
| `book_lessons` | `slug` inédit, `position` entière positive inédite, `content` JSONB. Le contenu suit le [format des leçons](README.md#ajouter-une-leçon-progressive), avec dialogues, exercices et quiz. |

Garde les identifiants de vocabulaire, les slugs et les numéros d’exercices déjà publiés. Ils rattachent le contenu aux progrès et aux sessions en cours. Pour corriger une traduction, mets à jour la ligne existante. Regroupe les ajouts qui dépendent les uns des autres entre `BEGIN;` et `COMMIT;`.

```sql
-- Choisir un identifiant inédit dans la base.
BEGIN;
INSERT INTO vocabulary_sources (code, label)
VALUES ('phonetique', 'Complément pédagogique de phonétique')
ON CONFLICT (code) DO NOTHING;
INSERT INTO vocabulary (id, ru, fr, category, source)
VALUES (10000, 'фоне́тик', 'phonéticien', 'Les personnes', 'phonetique');
COMMIT;
```

## Sauvegardes et récupération

Le service `backup` crée une archive `pg_dump` au démarrage puis toutes les 24 heures dans `slovo_backups`. Il vérifie que le catalogue de l’archive est lisible et réessaie après cinq minutes en cas d’échec. Copie régulièrement les archives vers un stockage privé hors du serveur. Elles contiennent les données de tous les comptes et le catalogue.

```sh
docker compose exec backup sh /usr/local/bin/postgres-backup --once
```

Pour vérifier une restauration, charge une archive dans une **base de test vide** avec `pg_restore --exit-on-error --no-owner --no-acl --dbname=slovo_test sauvegarde.dump`, avec les droits de son propriétaire. En cas de restauration en production, arrête l’application et conserve une sauvegarde de l’état actuel avant de pointer Slovo vers la base restaurée. Pour une installation locale en SQLite, `python scripts/backup.py backups` reste disponible.

Dans **Préférences → Changer mon mot de passe**, l’utilisateur peut modifier son mot de passe et créer un code de récupération. Le code s’affiche une seule fois. La page **Mot de passe oublié ?** permet de le saisir avec son identifiant et son nouveau mot de passe. Une réinitialisation consomme le code et déconnecte les sessions du compte. Un changement de mot de passe annule aussi le code existant.

Si l’utilisateur a perdu son mot de passe et son code, le responsable vérifie son identité avant de réinitialiser son accès avec cette commande :

```sh
docker compose exec app python -m flask --app wsgi:app reset-password monidentifiant
```

Le nouveau mot de passe est demandé dans le terminal et les anciennes sessions sont révoquées. Pour fermer les nouvelles inscriptions, mettre `ALLOW_REGISTRATION=0` dans `.env`, puis `docker compose up -d`.

## Limites de cette préparation

L’audit du code, ses corrections, ses résultats et les points restant à vérifier sur le serveur sont consignés dans [SECURITY_AUDIT.md](SECURITY_AUDIT.md). Depuis ce renforcement, une reconnexion est nécessaire ; les données d’apprentissage restent conservées. Les nouveaux mots de passe exigent 15 caractères et les anciennes empreintes sont renforcées après une connexion réussie. Les versions d’exécution sont verrouillées par `requirements.lock`.

Cette configuration vise une petite instance sur un serveur unique. Pour une forte fréquentation, prévoir un stockage audio partagé et dimensionner les connexions PostgreSQL et la limitation du débit des demandes audio. La génération vocale dépend d’un service externe ; le navigateur reste une alternative à choisir dans les préférences. Le nom de domaine, le serveur, les sauvegardes hors site, la supervision et l’éventuel service de récupération par e-mail restent à configurer par l’exploitant.

Références : [déploiement Flask](https://flask.palletsprojects.com/en/stable/deploying/), [sécurité Flask](https://flask.palletsprojects.com/en/stable/web-security/), [Waitress](https://docs.pylonsproject.org/projects/waitress/en/stable/arguments.html), [HTTPS Caddy](https://caddyserver.com/docs/automatic-https), [volumes Docker](https://docs.docker.com/reference/compose-file/volumes/).
