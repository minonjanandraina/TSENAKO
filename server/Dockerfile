# Backend Tsenako (Django/DRF) servi par gunicorn — image de test en ligne (bêta).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dépendances d'abord (couche mise en cache tant que requirements.txt ne change pas).
# Prod : PostgreSQL (psycopg) + gunicorn, en plus des dépendances communes.
COPY requirements.txt .
RUN pip install -r requirements.txt "psycopg[binary]>=3.2" "gunicorn>=23"

COPY . .
RUN chmod +x docker-entrypoint.sh \
    && useradd --create-home --uid 1000 tsenako \
    && mkdir -p /app/media \
    && chown -R tsenako:tsenako /app/media

USER tsenako
EXPOSE 8000
ENTRYPOINT ["./docker-entrypoint.sh"]
