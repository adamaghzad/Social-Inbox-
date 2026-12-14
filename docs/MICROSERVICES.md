# Découpage progressif — étape 1

## Ce qui est réellement livré

L'API, les modèles et la logique de traitement restent dans le backend existant. L'image backend est déployée sous plusieurs rôles Celery isolés au niveau des processus et files Redis. Ce n'est **pas encore** une architecture de microservices autonomes : code, base, identifiants, modèle de données et transactions sont partagés. Aucun nouveau service de génération d'images n'est ajouté.

| Processus Compose | File | Tâches actuelles |
|---|---|---|
| `worker` | `celery` | dispatch, maintenance, tâches périodiques |
| `worker-ingest` | `attachments` | tâche `process` complète : réception traitée, fichiers, spam, classification, risque et brouillon |
| `worker-intelligence` | `classification` | reclassement et découverte des catégories |
| `worker-documents` | `documents` | extraction historique de CV |
| `worker-connectors` | `connectors` | synchronisation et renouvellement Gmail |
| `worker-delivery` | `sending` | livraison client, avec protections outbox existantes |
| `worker-notifications` | `notifications` | alertes internes |
| `beat` | — | planification des tâches périodiques |

PostgreSQL reste la source de vérité pour les tâches et outbox. Le dispatch périodique récupère les publications Redis manquées. Les consommateurs conservent les anciens noms `attachments`, `classification`, `sending` et `celery`, et les tâches déjà envoyées à ces files gardent leur ancienne sémantique. Les nouvelles files ont chacune un consommateur dédié. Les verrous, contrôles d'approbation, idempotence et la gestion des livraisons ambiguës ne sont pas modifiés.

## Mise à jour et retour arrière

Déployer tous les nouveaux processus et `beat` avec la même version. Avant bascule, arrêter les anciens workers et surveiller les jobs en base ; ne pas vider Redis. L'ancien worker seul ne consomme pas `documents`, `connectors` ni `notifications` : pour revenir en arrière, arrêter le nouveau dispatch et laisser ces files se vider avec les nouveaux consommateurs, puis revenir à l'ancienne version. Vérifier les statuts des jobs/outbox et faire un essai sur des données fictives avant réactivation des canaux. Cette procédure doit être validée sur une instance de staging, avec sauvegarde et tests d'échec.

## Étapes suivantes avant de parler de microservices autonomes

1. Définir les frontières de domaine, contrats versionnés, responsabilités des données et événements ; conserver une protection contre les doubles traitements.
2. Séparer la tâche `process` en étapes durables et rejouables sans jamais contourner le scan, l'antispam, les règles de risque ou la validation humaine.
3. Extraire progressivement les composants documents/CV, classification/IA, connecteurs et livraison dans des images et déploiements indépendants, avec authentification interservices, isolation des secrets, observabilité et règles de rétention.
4. Mettre en place des tests d'intégration PostgreSQL/Redis/ClamAV et fournisseurs simulés, puis des essais réels sur comptes de test avant déploiement.

Aucun service n'est déployé par ces modifications. Les tests unitaires de routage ne prouvent pas le bon fonctionnement de Docker, du broker ou des fournisseurs.

## Étape 2 — service risque en observation

`app.microservices.risk:app` est un processus HTTP indépendant, sans base ni état et protégé par un secret partagé. Son contrat interne versionné `POST /v1/assess` reçoit le texte, les règles et le statut VIP ; il renvoie le niveau calculé et les raisons. Il réutilise pour l'instant le même code Python de règles que le backend et ne constitue pas encore un composant livré avec une base ou une image indépendantes.

Le worker d'ingestion peut comparer son calcul local avec ce service **en mode observation uniquement**. Une différence, une erreur ou une réponse invalide génère un événement d'audit sans contenu de message ; la décision et le niveau de risque local ne changent jamais. Le risque et les validations locales restent la seule autorité. Le mode observation est désactivé par défaut.

Pour un essai local isolé : exécuter `python scripts/init_env.py --add-missing`, configurer `RISK_SHADOW_URL=http://risk-service:8011` dans `.env`, puis `docker compose --profile risk-shadow up --build -d`. Le service écoute uniquement sur le réseau Compose et le secret est généré dans `.env`. Retirer `RISK_SHADOW_URL` pour désactiver les appels, puis recréer le worker. Si le service est indisponible, le traitement existant continue ; il peut toutefois subir un délai de comparaison supplémentaire.

**Staging uniquement :** texte de client et règles traversent le réseau entre conteneurs ; HTTP interne n'est pas chiffré. Avant production, prévoir chiffrement/mTLS, authentification et isolation réseau renforcées, taille limite au proxy, surveillance des erreurs, tests de charge et tests d'intégration réels. Le port ne doit pas être publié. Docker, Redis et PostgreSQL n'ont pas été testés dans cet environnement. Aucune mise en production automatique n'est configurée.

## Étape 3 — service antispam en observation

`app.microservices.spam:app` expose `POST /v1/check` comme processus stateless interne. Il utilise les mêmes règles que l'application actuelle ; il ne possède pas de base ni de modèle autonome. La comparaison, désactivée par défaut, se déroule avant le blocage et avant tout appel IA. Le résultat local reste **toujours** l'autorité : un avis distant ne peut pas autoriser une réponse, même en cas de désaccord ou d'indisponibilité. Les désaccords et erreurs peuvent être audités sans stocker le contenu des messages.

Le contrat transmet le texte, l'expéditeur, les listes de blocage et d'autorisation, le verdict de sécurité du fichier et, si disponible, le score du modèle local. Seuls les en-têtes nécessaires à ces règles (`Auto-Submitted`, `Precedence`, `List-Unsubscribe`) sont transmis. Ne pas activer avec de vraies données tant que la sécurité et le cadre de traitement n'ont pas été validés.

Pour tester en local : `python scripts/init_env.py --add-missing`, renseigner `SPAM_SHADOW_URL=http://spam-service:8012` dans `.env`, puis lancer `docker compose --profile spam-shadow up --build -d`. Le token est généré séparément du service de risque. Le port n'est pas publié. Pour activer les deux observations, utiliser `--profile spam-shadow --profile risk-shadow` et configurer les deux URL. Supprimer l'URL et recréer le worker désactive chaque comparaison.

Même limites que pour le service risque : le réseau HTTP interne n'est pas chiffré, code et image sont encore partagés, aucune décision n'est déléguée, et les tests locaux simulent les appels. La protection réseau, le chiffrement/mTLS, les tests de charge et les tests d'intégration entre conteneurs restent nécessaires avant production.

## Étape 4 — service d'extraction documentaire (opt-in)

`app.microservices.documents:app` s'exécute dans un conteneur séparé, sans accès nécessaire à la base ni au stockage objet. Le worker télécharge et scanne toujours la pièce jointe avant de la stocker. Si `DOCUMENT_SERVICE_URL` est configurée, il transmet ensuite les octets au service interne `POST /v1/extract` plutôt que d'utiliser l'extracteur local. Le service vérifie son jeton, limite l'entrée à 20 Mo, **rescane le fichier**, contrôle sa signature et son type, puis extrait le texte et la provenance. Il ne conserve ni ne publie le fichier.

Si l'URL est vide, le comportement existant reste local. Si l'URL est configurée mais que le service, le token ou l'antivirus est indisponible, il n'y a **pas de retour silencieux vers l'extracteur local** : l'erreur est conservée et le message passe en revue manuelle selon le pipeline existant. La génération automatique de brouillon est bloquée en cas d'erreur d'extraction. La limite du service est de 20 Mo, même si une limite supérieure est configurée ailleurs.

Pour un essai : exécuter `python scripts/init_env.py --add-missing`, définir `DOCUMENT_SERVICE_URL=http://document-service:8013` dans `.env`, puis `docker compose --profile documents up --build -d`. Les données circulent en HTTP sur le réseau Compose : ne pas utiliser de CV réels avant sécurisation. Le service n'est pas exposé sur un port public, mais il réutilise encore l'image du backend et une partie de sa configuration, notamment `SECRET_KEY` pour initialiser les réglages de l'extracteur. Il faut isoler la configuration et les secrets, ajouter mTLS et un véritable sandbox des parseurs avant production. La limite de concurrence est une première mesure, pas une protection complète contre les fichiers malveillants.

Les tests remplacent ClamAV et le réseau ; la protection contre EICAR, l'extraction OCR/audio entre conteneurs, les charges importantes et les limites mémoire n'ont pas été vérifiées avec Docker dans cet environnement. La suppression/retention des copies temporaires et la gestion complète des données RH nécessitent une validation opérationnelle avant utilisation réelle.
