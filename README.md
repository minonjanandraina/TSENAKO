# Tsenako

Refonte **synchronisée client/serveur** d'une gestion pour petits commerçants de Madagascar :
stock multi-dépôts, achats, ventes, caisse/trésorerie, comptabilité (PCG 2005). Trois clients du
même backend Django/DRF : le **backoffice web** (ce dépôt), l'**app mobile** (Kotlin/Compose, hors
ligne, à venir) et les scripts de synchro.

> La **conception est la source de vérité**. À lire avant de coder : `conception/NOTES_CONCEPTION.md`
> (métier, règles `RG-*`, API §13) et `conception/conception_front.md` (web). Schéma : `conception/MCD.dbs`.

## Organisation

| Dossier | Rôle |
|---|---|
| `server/` | Backend **Django + DRF** — API REST + JWT + OpenAPI sur `/api/v1` (voir `server/README.md`) |
| `web/` | Backoffice **React + TypeScript** (Vite), client en ligne de l'API (voir `web/README.md`) |
| `shared/` | Vecteurs d'or partagés serveur/mobile (`spec/`, `fixtures/`) |
| `conception/` | Conception (notes, MCD, maquette) — **source de vérité** |
| `legacy/` | Ancienne app Android autonome — **référence fonctionnelle uniquement** |
| `SPRINTS.md` / `sprints_front.md` | Suivi des sprints (serveur / web) |

## Démarrage rapide (développement local)

Deux services à lancer en parallèle, dans **deux terminaux**, depuis la racine du dépôt. **Lancer le
backend en premier** : le frontend proxifie `/api` vers lui.

### 1. Backend — Django (http://127.0.0.1:8000)

```powershell
cd server
.\.venv\Scripts\Activate.ps1          # active le venv (ou préfixer les commandes par .\.venv\Scripts\python.exe)
python manage.py migrate              # 1re fois / après mise à jour — SQLite dev.sqlite3
python manage.py seed_demo            # jeu de démo (idempotent)
python manage.py runserver 127.0.0.1:8000
```

Première installation du venv : voir `server/README.md`.
Vérifier : `GET http://127.0.0.1:8000/api/v1/health` → `{"status":"ok","database":true}`.

### 2. Frontend — Vite + React (http://localhost:5173)

```powershell
cd web
npm install          # 1re fois / après changement de dépendances
npm run dev
```

### Accès

- **Application** : http://localhost:5173
- **API** : http://127.0.0.1:8000/api/v1
- **Connexion de démo** : `owner` / `owner12345`

Arrêt : `Ctrl+C` dans chaque terminal (ordre indifférent).

## Bon à savoir

- **Toujours démarrer le frontend via `npm run dev`** (pas en ouvrant un fichier) : Vite proxifie
  `/api` → `http://127.0.0.1:8000`, ce qui évite tout problème de CORS en dev.
- **Base de données** : SQLite locale (`server/dev.sqlite3`) par défaut — aucune installation de
  PostgreSQL requise en dev. PostgreSQL en prod via `DATABASE_URL` (voir `server/README.md`).
- **Contrat API** : le client typé du web se régénère depuis l'OpenAPI du backend, backend lancé :
  `cd web && npm run gen:api`. On ne réécrit jamais la forme d'une réponse à la main.

## Tests

```powershell
cd server; .\.venv\Scripts\python.exe -m pytest     # backend
cd web;    npm test                                 # frontend (Vitest + Testing Library + MSW)
```

Le dépôt est un monorepo git (`main`), avec un commit par sprint.
