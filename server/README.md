# Tsenako — Backend (Django + DRF)

Squelette du sprint 0. Schéma métier (49 tables) à générer depuis `conception/MCD.dbs` — pas encore présent ici.

## Prérequis

- Python 3.12 (via le lanceur Windows `py -3.12`)
- Le venv est dans `.venv/` (non versionné).

## Installation

```sh
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
cp .env.example .env   # ajuster si besoin
```

## Lancer

```sh
.venv/Scripts/python.exe manage.py migrate      # SQLite dev.sqlite3 en dev
.venv/Scripts/python.exe manage.py runserver     # http://127.0.0.1:8000
```

Vérifier : `GET http://127.0.0.1:8000/api/v1/health` → `{"status":"ok","database":true}`.

## Tester

```sh
.venv/Scripts/python.exe -m pytest           # toute la suite
.venv/Scripts/python.exe -m pytest core/tests/test_money_vectors.py   # un fichier
.venv/Scripts/python.exe -m pytest -k cmup   # par mot-clé
```

## Règles de calcul partagées

`core/money.py` et `core/cmup.py` sont l'**implémentation de référence** des règles
de montants (RG-M1…M8) et du CMUP (RG-S9). Elles sont vérifiées contre
`../shared/fixtures/*.json` — les **mêmes** vecteurs que le mobile (Kotlin) devra
passer. Toute modification d'une règle se fait d'abord dans la spec
(`../shared/spec/money-and-cmup.md`) et les vecteurs, puis dans les deux implémentations.

## Base de données

- **Dev** : SQLite (`dev.sqlite3`), aucune install.
- **Prod** : PostgreSQL via `DATABASE_URL` (voir `.env.example` et §11 des notes).
  Décommenter `psycopg[binary]` dans `requirements.txt`.
