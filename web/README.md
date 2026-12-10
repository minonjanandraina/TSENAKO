# Tsenako — Backoffice web

Client web **complet et en ligne** de l'API Tsenako (`/api/v1`). Couvre toutes les
fonctionnalités (ventes, dépenses, achats, stock, caisse, compta, rapports). Conception :
`../conception/conception_front.md` ; plan de dev : `../sprints_front.md`.

## Démarrer

```bash
npm install
npm run dev            # http://localhost:5173 (proxy /api → http://127.0.0.1:8000)
```

Le backend Django doit tourner (`cd ../server && python manage.py runserver`).
Compte de démo : `owner` / `owner12345` (via `python manage.py seed_demo`).

## Scripts

| Commande | Rôle |
|---|---|
| `npm run dev` | serveur de dev (Vite, HMR) |
| `npm run build` | build de production (tsc + vite) |
| `npm run test` | tests (Vitest + Testing Library + MSW) |
| `npm run lint` | ESLint |
| `npm run gen:api` | régénère `src/types/api.ts` depuis `GET /api/v1/schema` (backend lancé) |

## Principes (voir conception_front.md)

- **Le serveur tranche** : aucun calcul monétaire de référence côté web (Ariary entiers).
- **Contrat généré, pas réécrit** : types issus de l'OpenAPI du backend.
- **Online-first** : pas de hors-ligne (c'est le rôle de l'app mobile).
- camelCase / Ariary entiers / dates ISO, JWT (`Authorization: Bearer`), refresh silencieux.

## Structure (Sprint 0)

```
src/
  lib/        config, api (fetch + refresh), money, errors, uuid
  auth/       session (zustand), api (login/logout/me)
  components/ MoneyDisplay, StatusBadge, ErrorBanner, ProtectedRoute, RoleGuard, Layout
  pages/      LoginPage, DashboardPage, PlaceholderPage
  i18n/       français
  test/       serveur MSW + setup
  types/      api.ts (généré)
```
