<div align="center">

# Social Inbox

**Email, WhatsApp, Telegram et Messenger dans une boîte de réception avec validation humaine.**

[Installation](#installation) · [Fonctionnalités](#fonctionnalités) · [Configuration](#configuration) · [Développement](#développement) · [Déploiement](#déploiement)

</div>

---

Social Inbox aide une équipe à traiter ses messages depuis une interface en français :
classement, pièces jointes, niveaux de risque, brouillons et suivi des validations.
Le backend FastAPI gère les accès, les traitements asynchrones et les envois sur le canal d’origine.
Les modèles et le traitement des fichiers fonctionnent sur votre infrastructure.

![Boîte de validation Social Inbox](./assets/inbox-preview.png)

*Interface avec des données de démonstration et des canaux désactivés.*

## Installation

```powershell
python scripts/init_env.py
docker compose up --build -d
docker compose ps
```

Depuis la racine du dépôt, avec Docker Compose **2.24.4 ou plus récent** et Python pour
l’initialisation des secrets. Prévoyez environ **16 Go de mémoire** et plusieurs Go de disque
pour les images et les modèles. Le premier lancement compile Whisper.cpp et MinIO, télécharge
les modèles Ollama et Whisper, puis initialise les définitions antivirus.

L’application est disponible sur **http://localhost:3000**. La documentation interactive de
l’API est accessible sur **http://localhost:3000/docs** en développement.

### Créer le premier compte

```powershell
$adminSecret = Read-Host 'Mot de passe administrateur — 12 caractères minimum' -AsSecureString
$env:ADMIN_PASSWORD = [System.Net.NetworkCredential]::new('', $adminSecret).Password
docker compose run --rm -e ADMIN_PASSWORD api python -m app.seed --email admin@example.test --organization 'Mon équipe'
Remove-Item Env:ADMIN_PASSWORD
```

Connectez-vous avec l’adresse choisie et ce mot de passe. Aucun compte ni mot de passe par
défaut n’est activé. Le script ne réinitialise pas un compte existant.

<details>
<summary>Créer le compte depuis Linux ou macOS</summary>

```bash
read -r -s -p 'Mot de passe administrateur : ' ADMIN_PASSWORD
export ADMIN_PASSWORD
docker compose run --rm -e ADMIN_PASSWORD api python -m app.seed --email admin@example.test --organization 'Mon équipe'
unset ADMIN_PASSWORD
```

</details>

Ajoutez `--demo` à la commande de création pour charger quatre conversations fictives et
les sept catégories initiales. Les canaux de démonstration restent désactivés et ne peuvent
pas envoyer de messages.

Pour mettre à jour une installation existante sans remplacer ses secrets :

```powershell
python scripts/init_env.py --add-missing
docker compose up --build -d
```

## Fonctionnalités

- **Boîte unifiée** : conversations, recherche, filtres, pagination et mises à jour par SSE.
- **Traitement des fichiers** : contrôle antivirus, quarantaine, stockage privé, liens signés,
  extraction PDF/DOCX, OCR et transcription audio.
- **Classement et risque** : catégories personnalisées, exemples positifs et négatifs,
  règles métier, détection des engagements et suivi des délais.
- **Brouillons et validation** : réponses fondées sur des documents approuvés, sources visibles,
  informations manquantes et versions distinctes après modification.
- **Historique et candidatures** : reclassement avec progression et annulation, extraction de CV,
  détection des doublons, recherche et export Excel.
- **Administration** : comptes de messagerie, équipe, rôles, alertes internes et journal d’audit.

### Règles de validation

| Risque | Validation requise |
|---|---|
| Faible ou moyen | Un agent autorisé |
| Élevé | Un agent senior ou un administrateur |
| Critique | Deux personnes distinctes ; un administrateur valide en second |

Chaque envoi exige une validation humaine. Modifier un brouillon invalide ses validations.
Le serveur revérifie les droits, le risque, la version, le destinataire et les contraintes du
canal avant livraison. Un délai d’attente ambigu devient une livraison inconnue à réconcilier ;
il ne déclenche pas un nouvel envoi automatique.

Le spam, les réponses automatiques, les adresses sans réponse et les pièces jointes non
sécurisées ne peuvent recevoir ni brouillon ni réponse. Le risque d’une conversation ne baisse
pas automatiquement.

## Architecture

```mermaid
flowchart LR
    Channels[Email · WhatsApp · Telegram · Messenger] -->|Webhooks vérifiés| API[FastAPI]
    UI[Next.js] <-->|REST · SSE| API
    API --> DB[(PostgreSQL · pgvector)]
    API --> Queue[Redis · Celery]
    Queue --> Workers[Workers]
    Workers --> DB
    Workers --> Files[ClamAV · MinIO · OCR · Whisper.cpp]
    Workers --> AI[Ollama · BGE-M3]
    Workers -->|Envoi validé| Channels
```

| Composant | Technologie |
|---|---|
| Interface | Next.js 15, React 19, TypeScript |
| API et migrations | Python 3.12, FastAPI, SQLAlchemy, Alembic |
| Données et recherche vectorielle | PostgreSQL 16, pgvector |
| Tâches asynchrones | Redis, Celery |
| Fichiers | MinIO, ClamAV, PyMuPDF, Tesseract, Whisper.cpp |
| Modèles locaux | Ollama, BGE-M3, Qwen configurable |
| Proxy | Caddy |

Les workers spécialisés consomment des files distinctes : ingestion (`attachments`),
classification (`classification`), extraction historique de CV (`documents`), synchronisation
Gmail (`connectors`), livraison (`sending`), notifications (`notifications`) et maintenance
(`celery`). Ils partagent encore le code, l'image Docker et la base : ce sont des **processus
isolés**, pas encore des microservices autonomes. Le traitement `process` conserve notamment
les étapes de fichiers, spam, risque et classification dans la même tâche.

Les anciennes files `attachments`, `classification`, `sending` et `celery` restent consommées
pour ne pas abandonner les tâches déjà publiées. Lors d'une mise à jour, arrêter les anciens
workers, déployer l'ensemble des nouveaux workers et beat ensemble, puis vérifier les tâches en
base et les files Redis avant d'activer les canaux. Un retour arrière nécessite de laisser les
nouvelles files `documents`, `connectors` et `notifications` se vider avant de revenir à l'ancien
worker. Ne pas purger Redis. Les services de risque et antispam expérimentaux peuvent aussi fonctionner en observation, sans modifier les décisions. L’extraction documentaire peut être déplacée vers un service interne optionnel qui rescane chaque fichier et échoue en mode fermé. Voir `docs/MICROSERVICES.md`.

Les tâches et la file d’envoi sont enregistrées en base. Redis assure leur distribution aux
workers. Les comptes de migration et d’exécution PostgreSQL sont séparés ; le compte
d’exécution ne peut pas modifier le schéma ni altérer les historiques immuables.

## Configuration

Les options disponibles figurent dans [`.env.example`](./.env.example). Le script
d’initialisation génère les secrets nécessaires dans `.env`, qui reste exclu de Git.

| Variables | Usage |
|---|---|
| `SECRET_KEY` | Chiffrement des identifiants et des clés applicatives |
| `POSTGRES_PASSWORD`, `POSTGRES_MIGRATION_PASSWORD`, `POSTGRES_RUNTIME_PASSWORD` | Comptes PostgreSQL séparés |
| `MINIO_ROOT_PASSWORD`, `MINIO_KMS_SECRET_KEY` | Accès au stockage et chiffrement des objets |
| `PUBLIC_URL`, `COOKIE_SECURE`, `ENVIRONMENT` | Origine publique et paramètres de session |
| `S3_PUBLIC_ENDPOINT` | Adresse accessible au navigateur pour les liens signés |
| `OLLAMA_MODEL`, `EMBEDDING_MODEL` | Modèles de génération et d’embeddings |
| `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_PUSH_AUDIENCE`, `GMAIL_PUSH_SERVICE_ACCOUNT` | OAuth et notifications Gmail |
| `META_WEBHOOK_APPS` | Registre facultatif des callbacks partagés entre comptes Meta |
| `SMTP_*`, `SMS_GATEWAY_*` | Alertes internes facultatives |

Conservez une sauvegarde sécurisée des clés : perdre `SECRET_KEY` ou la clé KMS empêche
de déchiffrer les données correspondantes.

### Connecter les canaux

La gestion des comptes se trouve dans **Canaux et équipe**. Les identifiants sont chiffrés
côté serveur ; utilisez les actions de test, connexion et synchronisation pour vérifier
chaque compte.

| Canal | Identifiants et configuration du compte |
|---|---|
| Gmail | Adresse de boîte, `refresh_token`, configuration `pubsub_topic` et variables Google ci-dessus |
| Telegram | Identifiant du bot, `bot_token`, `webhook_secret` de 24 caractères minimum |
| WhatsApp | Identifiant du numéro, `access_token`, `app_secret`, `verify_token`, configuration `waba_id` et `app_id` |
| Messenger | Identifiant de Page, jeton de Page `access_token`, `app_secret`, `verify_token` et configuration `app_id` pour un callback partagé |

Les webhooks réels nécessitent une URL HTTPS publique et les autorisations du fournisseur.
Gmail utilise des notifications Pub/Sub authentifiées ; Meta exige les permissions et revues
applicables. Ces accès ne sont pas fournis par le dépôt.

WhatsApp prend en charge les modèles texte approuvés, leurs variables positionnelles et les
en-têtes/pieds de page texte. Le texte complet est présenté avant validation. Les composants
média, les boutons et les variables nommées sont exclus. Telegram est limité aux conversations
privées. Messenger refuse les réponses libres hors de sa fenêtre de service.

Pour partager une application Meta entre plusieurs Pages ou numéros, configurez
`META_WEBHOOK_APPS` côté serveur, puis utilisez `/api/v1/webhooks/meta/{app_id}` comme callback.
Chaque compte doit avoir un `app_id` correspondant et réussir la vérification de son identité.
Une même identité Meta ne peut pas être active et vérifiée dans deux organisations.

## Développement

Pour travailler sur le frontend, démarrez les services Docker puis lancez Next.js sur un autre port :

```powershell
npm ci
$env:PUBLIC_URL = 'http://localhost:3100'
docker compose up -d api worker worker-ingest worker-intelligence worker-documents worker-connectors worker-delivery worker-notifications beat
$env:API_INTERNAL_URL = 'http://localhost:3000'
npm run dev -- -p 3100
```

Le frontend de développement est accessible sur `http://localhost:3100` et utilise le backend
derrière le proxy Docker. `PUBLIC_URL` doit correspondre à l’origine du navigateur pour les
contrôles de session et de CSRF. Pour revenir à l’interface conteneurisée, rétablissez
`PUBLIC_URL=http://localhost:3000` puis relancez ces services. Sans `API_INTERNAL_URL`, le
serveur de développement cible une API sur `127.0.0.1:8000`.

### Tests

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -r backend/requirements.lock
backend/.venv/Scripts/python -m pip install --no-deps -e backend
docker compose -f compose.test.yaml up -d --wait
$env:TEST_POSTGRES_URL = 'postgresql+psycopg://inbox_test:fixture-only-password@127.0.0.1:55439/inbox_test'
backend/.venv/Scripts/python -m pytest backend/tests --cov=app.services --cov-fail-under=80
npm ci
npx playwright install chromium
npm run typecheck
npm run build
npm run test:integration
```

Utilisez Python 3.12 et Node.js 22 pour le développement. Sous Linux/macOS, le chemin du
Python du venv est `backend/.venv/bin/python` ; exportez `TEST_POSTGRES_URL` dans votre shell.
Le mot de passe du service PostgreSQL de test sert uniquement à cette base jetable.

Les tests couvrent les droits, l’isolation des organisations, les signatures, les envois
concurrents, les reprises après panne, les paramètres de modèles et les workflows de validation.
Les parcours navigateur démarrent une API avec une base temporaire et vérifient les huit écrans,
les mutations, l’export Excel et l’accessibilité. Les tests fournisseurs utilisent des événements
et transports explicitement contrôlés ; les essais avec des comptes réels restent nécessaires.

La [CI](./.github/workflows/ci.yml) vérifie le backend avec PostgreSQL, le frontend, les parcours
navigateur et la construction des images.

### Évaluation des modèles

```bash
docker compose run --rm --no-deps api python -m app.evaluation --help
```

Le module `app.evaluation` accepte un corpus, `--org-id` et `--report`. Exécutez-le dans un
environnement ayant accès à la base, au modèle et à votre fichier. Le corpus JSONL contient
les champs `id`, `conversation_id`, `date`, `split`, `language`, `text`, `spam`, `risk` et
`categories`. Il faut au moins 50 messages de test, séparés des jeux d’apprentissage et de
validation par conversation, contenu et date. `novel_categories` permet de mesurer les
catégories inédites.

Le corpus fourni dans `backend/evaluation/smoke.jsonl` est synthétique et sert aux vérifications
de fonctionnement. Il ne démontre pas la qualité sur vos messages. L’évaluation distingue les
critères mesurés de ceux qui restent à valider ; des données synthétiques ou des critères non
mesurés ne permettent pas de déclarer une validation de production.

## Déploiement

```bash
docker compose -f compose.yaml -f compose.production.yaml up --build -d
```

Configurez d’abord `ENVIRONMENT=production`, `COOKIE_SECURE=true`, un `PUBLIC_URL` HTTPS,
`INBOX_HOST`, `FILES_HOST` et `S3_PUBLIC_ENDPOINT`. Le proxy expose les ports 80/443, conserve
le stockage derrière son adresse dédiée et réserve les routes d’administration aux adresses
privées/VPN. Vérifiez le routage avec votre réseau avant d’ouvrir le service.

Le [workflow de livraison](./.github/workflows/release.yml) construit des images identifiées
par commit et les déploie par SSH après un déclenchement manuel. Il nécessite un environnement
GitHub protégé et les secrets `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_KEY` et `DEPLOY_KNOWN_HOSTS`.

Les sauvegardes doivent associer PostgreSQL, les objets MinIO et les clés de chiffrement.
[`scripts/backup.sh`](./scripts/backup.sh) exporte PostgreSQL ; coordonnez séparément la copie
du stockage et la conservation des clés. Le contrôle local
`python scripts/restore_drill.py --local-demo` vérifie une restauration dans des cibles
temporaires, avec les canaux désactivés et sans démarrer les workers restaurés.

Avant un usage réel, validez les connecteurs, la conservation des données personnelles,
les restaurations et les performances sur le matériel prévu. La qualité et la latence des
modèles dépendent de vos données métier et des ressources disponibles.

---

<div align="center">

**Chaque réponse reste sous le contrôle de l’équipe.**

[API locale](http://localhost:3000/docs) · [Backend](./backend/app/) · [Tests](./backend/tests/)

</div>
