#!/usr/bin/env bash
# Generates the RS256 keypair the backend uses to sign/verify JWTs
# (see config/settings/base.py: JWT_PRIVATE_KEY_PATH / JWT_PUBLIC_KEY_PATH).
#
# Usage:
#   ./scripts/generate_jwt_keys.sh
#
# This writes keys/jwt_private.pem and keys/jwt_public.pem. Both are already
# excluded via .gitignore — never commit real keys to source control.
set -euo pipefail

cd "$(dirname "$0")/.."

mkdir -p keys

if [[ -f keys/jwt_private.pem || -f keys/jwt_public.pem ]]; then
  echo "keys/jwt_private.pem or keys/jwt_public.pem already exists — refusing to overwrite."
  echo "Delete the existing files first if you really want to rotate keys."
  exit 1
fi

openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out keys/jwt_private.pem
openssl rsa -pubout -in keys/jwt_private.pem -out keys/jwt_public.pem
chmod 600 keys/jwt_private.pem
chmod 644 keys/jwt_public.pem

echo "Generated keys/jwt_private.pem and keys/jwt_public.pem"
