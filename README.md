# Social Inbox — Next.js

> **🌐 En ligne (production) : https://social-inbox-phi.vercel.app**

Interface complète de **Social Inbox** (boîte de validation unifiée Email / WhatsApp / Telegram / Facebook)
en **Next.js (App Router) + React 19 + TypeScript**, sans backend : toutes les données vivent dans
`lib/mockApi` (la forme exacte d'une vraie API) et le store réactif `lib/store`.

## Lancer

```bash
npm install
npm run dev        # http://localhost:3000 → redirige vers /login
```

**Compte de démonstration** (pré-rempli sur l'écran de connexion) :

| Champ | Valeur |
|---|---|
| E-mail | `demo@atlas.ma` |
| Mot de passe | `inbox2026` |

L'authentification est simulée (`mockApi.login`) — la session est conservée en
`localStorage` ; la déconnexion se fait via le bouton ⏻ du rail.

Autres commandes :

```bash
npm run typecheck  # tsc --noEmit
npm run build      # build de production
npm start
```

## Écrans (8 + accueil)

| Route | Écran |
|---|---|
| `/login` | Connexion — split-screen animé, compte démo, SSO simulé |
| `/inbox` | Boîte de validation — liste, conversation, analyse risque + brouillon IA, démo animée |
| `/risk` | Risque et politiques — 4 niveaux, règles dures, distribution, qualité |
| `/spam` | Suspects et spam — KPIs, onglets, liste noire, réglages |
| `/categories` | Catégories — concepteur en langage naturel, test sur 20 messages |
| `/reclassify` | Reclassement — progression live, sûr / à vérifier / rejetés, annulation |
| `/candidates` | Candidats (CV) — filtres, détail, statuts, export CSV réel |
| `/stats` | Statistiques — KPIs, canaux, jours, distribution, qualité, délais |
| `/channels` | Canaux et équipe — webhooks, règles de validation, rôles |

`/` redirige vers `/login` (ou `/inbox` si la session est active) ; l'accès aux 8 écrans est protégé.

## Architecture

```
app/            routes App Router (chaque écran = client component)
components/     Rail, Toasts (contexte), RouteFx (barre + fondu de navigation), MotionFX (spotlight, ripple)
lib/            mockApi (données + latence réseau simulée), store réactif, types, helpers UI (icônes, pastilles)
```

- **État** : `lib/store.ts` — mutations en place + `emit()` abonnées via `useSyncExternalStore`
  (prêt à être remplacé par des appels HTTP + revalidation).
- **Design system** : `app/globals.css` — porté tel quel du prototype HTML validé
  (jetons, composants, 31 keyframes, `prefers-reduced-motion`, responsive 1100/768 px).
- **Interactions** : validation humaine (Critique → 2e validation), raccourcis `J K A E R ?`,
  démo animée en boucle (nouveau message → skeleton → count-up du risque → brouillon tapé),
  ripple + spotlight + balise de navigation.
- **Motion v3** : login split-screen (aurora à blobs, champs échelonnés, bouton shimmer,
  erreur en shake), splash de chargement, soulignés de titre animés, lifts KPI/lignes,
  scrollbar stylée, déconnexion dans le rail.

## Tests end-to-end

`tests/e2e.js` — suite Playwright (59 vérifications, zéro erreur console) : login (erreurs +
succès), hydratation, démo animée, validation, 2e validation, filtres, clavier (`?` `J`),
navigation des 8 écrans, règles, spam, catégories, reclassement, candidats + export CSV,
stats, webhooks, responsive 760 px, déconnexion.

```bash
npm i -D playwright && npx playwright install chromium
node tests/e2e.js   # le serveur doit tourner sur :3000
```

## Règles produit non négociables

- Rien n&apos;est envoyé sans validation humaine (verrou côté « serveur » ici : logique dans le store).
- Un message Critique exige deux approbateurs distincts — jamais le même deux fois.
- L&apos;auto-envoi reste désactivé quelle que soit la catégorie.
- `mockApi` est le seul point de données : brancher un vrai backend = remplacer ce module.
