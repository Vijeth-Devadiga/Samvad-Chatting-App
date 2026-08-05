# Samvad Backend

Production-ready Django/Channels/Celery messaging platform backend.

## Architecture

```
samvad-backend/
├── config/                  # Project settings, ASGI/WSGI, URLs, Celery app
│   └── settings/
│       ├── base.py          # All shared settings
│       ├── development.py   # Local dev overrides
│       ├── production.py    # Production hardening
│       └── testing.py       # Pytest-optimised (in-memory channels, locmem cache)
├── apps/
│   ├── core/                # Shared utilities: JWT auth, middleware, exceptions,
│   │                        #   pagination, DB router, logging, health checks
│   ├── accounts/            # User identity, profile, device sessions
│   ├── authentication/      # OTP send/verify, token issuance & rotation
│   ├── privacy/             # Per-user visibility settings + apply_privacy_filter()
│   ├── contacts/            # Contacts, blocking, bulk discovery, abuse reports
│   ├── conversations/       # Conversation container + per-membership state
│   ├── groups/              # Group creation, membership, invite links
│   ├── messaging/           # Messages, delivery state machine, reactions, pins
│   ├── media/               # Presigned upload URLs, async processing pipeline
│   ├── notifications/       # In-app notification records + mark-read
│   └── audit/               # Immutable audit log
├── channels_consumers/      # Django Channels WebSocket consumer + JWT middleware
├── tests/                   # pytest test suite
├── docker/                  # Dockerfile + docker-compose.yml
└── requirements/            # base / development / production / test
```

## Tech Stack

| Concern | Technology |
|---|---|
| Framework | Django 5.1 + Django REST Framework 3.15 |
| Real-time | Django Channels 4 + channels_redis |
| Task queue | Celery 5 + Redis broker |
| Auth | RS256 JWT (PyJWT) + OTP via HMAC-SHA256 |
| DB | PostgreSQL 16 (primary + read replica) |
| Cache | Redis 7 (django-redis) |
| Storage | AWS S3 / MinIO (presigned PUT) |
| Server | Daphne (ASGI) + Gunicorn (WSGI fallback) |

## Quick Start (Development)

```bash
# 1 — Install system packages (macOS)
brew install postgresql@16 redis

# 1 — Install system packages (Ubuntu)
sudo apt-get install postgresql redis-server

# 2 — Create virtualenv and install Python deps
python -m venv .venv && source .venv/bin/activate
pip install -r requirements/development.txt

# 3 — Configure environment
cp .env.example .env   # then edit DB_PASSWORD, DJANGO_SECRET_KEY, OTP_SECRET

# 4 — Generate JWT key pair
python manage.py generate_keys

# 5 — Start everything (creates the database if it doesn't exist yet,
#      applies migrations, then starts the dev server)
./scripts/start_dev.sh

# — or do it step by step —
python manage.py ensure_database   # creates the DB from .env if missing
python manage.py migrate
python manage.py runserver         # or: daphne config.asgi:application

# 6 — Start Celery worker (separate terminal)
celery -A config.celery worker --loglevel=info

# 7 — Run tests
pytest
```

## Environment Variables

Copy `.env.example` to `.env` and fill in the required values.
The only values you **must** set before the server will start in production are:

- `DJANGO_SECRET_KEY` — random 50+ character string
- `OTP_SECRET` — random hex string used for HMAC signing OTPs
- `DB_PASSWORD` — PostgreSQL password

See `.env.example` for all available settings. `.env` is gitignored — never
commit it. `python manage.py ensure_database` (see Quick Start above) reads
`DB_NAME`/`DB_USER`/`DB_PASSWORD`/`DB_HOST`/`DB_PORT` from `.env` and creates
the database if it doesn't already exist, so you don't need to run `createdb`
by hand.

## API

Base URL: `https://your-domain.com/api/v1/`

| Group | Prefix |
|---|---|
| Authentication | `/api/v1/auth/` |
| Users & Profile | `/api/v1/users/` |
| Contacts | `/api/v1/contacts/` |
| Conversations | `/api/v1/conversations/` |
| Groups | `/api/v1/groups/` |
| Media | `/api/v1/media/` |
| Notifications | `/api/v1/notifications/` |
| Search | `/api/v1/search/` |
| JWKS | `/api/v1/auth/.well-known/jwks.json` |
| Health | `/health/live`, `/health/ready` |

### Authentication Flow

```
POST /api/v1/auth/register   → { request_id, expires_in_seconds }
POST /api/v1/auth/verify-otp → access_token (body) + refresh_token (HttpOnly cookie)
POST /api/v1/auth/token/refresh → rotated access_token + new refresh cookie
POST /api/v1/auth/logout     → clears session + cookie
```

All protected endpoints require: `Authorization: Bearer <access_token>`

### WebSocket

Connect to `ws://host/ws/?token=<access_token>`

**Client → Server frames:**

```json
{ "type": "ping" }
{ "type": "typing_start", "conversation_id": "<uuid>" }
{ "type": "typing_stop",  "conversation_id": "<uuid>" }
{ "type": "mark_delivered", "message_id": "<uuid>" }
{ "type": "mark_read", "conversation_id": "<uuid>", "up_to_message_id": "<uuid>" }
{ "type": "presence_subscribe",   "user_id": "<uuid>" }
{ "type": "presence_unsubscribe", "user_id": "<uuid>" }
```

**Server → Client frames:**

```json
{ "type": "new_message",    "message_id": "...", "conversation_id": "...", "sender_id": "...", "lamport_clock": 42 }
{ "type": "message_edited", "message_id": "...", "content": "...", "edited_at": "..." }
{ "type": "message_deleted","message_id": "...", "conversation_id": "..." }
{ "type": "typing",         "conversation_id": "...", "user_id": "...", "is_typing": true }
{ "type": "delivery_update","message_id": "...", "reader_id": "...", "status": "read" }
{ "type": "reaction",       "message_id": "...", "user_id": "...", "action": "added", "emoji": "👍" }
{ "type": "media_ready",    "media_id": "...", "cdn_url": "...", "thumb_url": "..." }
{ "type": "presence_update","user_id": "...", "online": true }
{ "type": "session_revoked","device_id": "..." }
{ "type": "pong" }
{ "type": "error",          "code": "...", "message": "..." }
```

## Key Design Decisions

### OTP Security
- Raw OTP is **never stored** — only HMAC-SHA256(OTP + phone + timestamp)
- Constant-time comparison on verification (prevents timing attacks)
- Rate limits at phone/hour, phone/day, and IP/10-min granularity
- Lockout after 3 failed sessions in 30 minutes

### JWT Token Rotation
- RS256 asymmetric signing (public key published at JWKS endpoint)
- Refresh tokens: single-use, rotated on every use
- Replay detection: reuse of a replaced token revokes the **entire token family**
- Access token JTI blacklisted in Redis on logout/revocation

### Message Ordering (Lamport Clock)
- Every conversation has a monotonically increasing Lamport clock
- Incremented atomically via `SELECT FOR UPDATE` inside a transaction
- Guarantees total ordering even under concurrent sends from multiple devices

### Privacy Filter
- `apply_privacy_filter(viewer, target)` is the **single source of truth** for field visibility
- Called by every endpoint that returns profile data
- Respects: blocked status, contact relationship, per-field visibility setting

### Media Pipeline
- Client requests presigned S3 PUT URL → uploads directly (no proxy overhead)
- Server: virus scan → EXIF strip → thumbnail → CDN URL → `media_ready` WS event
- Storage quota enforced before upload URL is issued
