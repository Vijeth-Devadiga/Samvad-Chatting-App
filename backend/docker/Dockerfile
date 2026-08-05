FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# System dependencies (Pillow, psycopg2, python-magic)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev gcc libmagic1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements/production.txt /app/requirements/production.txt
RUN pip install -r requirements/production.txt

COPY . /app/

# FIX LOW-4 (post-audit correction): this image previously ran as root with
# no USER directive — the frontend's Dockerfile already follows the
# least-privilege pattern below; this backend image didn't. Create a
# dedicated, unprivileged user and own the app directory (and the keys
# mount point, populated at runtime) before switching to it.
RUN groupadd -r django && useradd -r -g django -d /app -s /usr/sbin/nologin django \
    && mkdir -p /app/media_storage /app/keys \
    && chown -R django:django /app

# Collect static files (as root, before dropping privileges, since it needs
# to write into /app/staticfiles which the django user then owns).
RUN python manage.py collectstatic --noinput --settings=config.settings.production || true \
    && chown -R django:django /app/staticfiles 2>/dev/null || true

USER django

EXPOSE 8000
