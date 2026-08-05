#!/usr/bin/env bash
# Starts the backend for local (non-Docker) development:
#   1. Ensures the PostgreSQL database from .env exists (creates it if not).
#   2. Applies migrations.
#   3. Starts the ASGI dev server (Daphne, via runserver).
#
# Requires: .env present (cp .env.example .env and fill in values first),
# a reachable PostgreSQL server, and keys/jwt_private.pem + jwt_public.pem
# (generate with: python manage.py generate_keys).
#
# Usage:
#   ./scripts/start_dev.sh
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ ! -f .env ]]; then
  echo "No .env found. Run: cp .env.example .env, then edit it, then re-run this script." >&2
  exit 1
fi

echo "==> Ensuring database exists..."
python manage.py ensure_database

echo "==> Applying migrations..."
python manage.py migrate --noinput

echo "==> Starting server..."
exec python manage.py runserver
