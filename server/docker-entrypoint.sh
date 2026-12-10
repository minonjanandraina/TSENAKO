#!/bin/sh
# Démarrage du backend en conteneur : attend PostgreSQL (si utilisé), applique les migrations,
# amorce éventuellement la démo, puis lance gunicorn.
set -e

echo "Attente de la base de données…"
python - <<'EOF'
import os, sys, time
import psycopg
url = os.environ.get("DATABASE_URL", "")
if not url.startswith("postgres"):
    sys.exit(0)
for attempt in range(60):
    try:
        psycopg.connect(url.replace("postgres://", "postgresql://", 1), connect_timeout=2).close()
        sys.exit(0)
    except Exception:
        time.sleep(1)
print("Base de données injoignable après 60 s.", file=sys.stderr)
sys.exit(1)
EOF

python manage.py migrate --noinput

# Jeu de démonstration (société, propriétaire « owner », rôles, lieux) — idempotent.
if [ "${SEED_DEMO:-0}" = "1" ]; then
    python manage.py seed_demo
fi

exec gunicorn config.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers "${GUNICORN_WORKERS:-3}" \
    --timeout 120 \
    --access-logfile -
