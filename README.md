# Samvad

A real-time messaging platform: Django/Channels backend + Next.js frontend.

```
samvad/
├── backend/           Django REST + Channels (WebSocket) API
├── frontend/          Next.js 14 client
├── docker-compose.yml Runs the whole stack together
└── .env.example       Root-level compose variables
```

Each half ships with its own README (`backend/README.md`, `frontend/README.md`)
with details specific to that codebase. This file covers how the two are
wired together.

## Quick start (Docker, recommended)

```bash
cp .env.example .env                 # adjust if needed — defaults work locally
cd backend && ./scripts/generate_jwt_keys.sh && cd ..
docker compose up --build
```

Then open http://localhost:3000.

- Backend REST API: http://localhost:8000/api/v1
- Backend WebSocket: ws://localhost:8000/ws/
- Backend health check: http://localhost:8000/health/live

The compose stack runs the backend with `config.settings.development`. That's
intentional for a one-command local demo — `config.settings.production`
enforces HTTPS redirects and HSTS, which need a real TLS-terminating reverse
proxy in front (see "Going to production" below).

## Quick start (without Docker)

**Backend** (needs Postgres 16 + Redis 7 running locally):
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements/development.txt
cp .env.example .env
./scripts/generate_jwt_keys.sh
python manage.py migrate
daphne -b 0.0.0.0 -p 8000 config.asgi:application
```

**Frontend**:
```bash
cd frontend
cp .env.example .env.local   # already points at localhost:8000 with mocks off
npm install
npm run dev
```

## How the two sides are connected

### 1. REST API

The frontend's typed API client (`frontend/src/lib/api/client.ts`) talks to
`NEXT_PUBLIC_API_BASE_URL`, which points at the backend's versioned API root
(`http://localhost:8000/api/v1`, matching `backend/config/urls.py`). This was
already consistent between the two codebases — no changes needed there.

### 2. CORS

The backend's `CORS_ALLOWED_ORIGINS` (`backend/config/settings/base.py`, read
from the `CORS_ALLOWED_ORIGINS` env var) must list the frontend's origin —
`http://localhost:3000` by default in both `backend/.env.example` and the root
`docker-compose.yml`. `CORS_ALLOW_CREDENTIALS = True` is already set so the
browser can send the `Authorization` header on cross-origin requests.
(`config.settings.development` additionally sets `CORS_ALLOW_ALL_ORIGINS =
True` for convenience — never carry that into production, and `production.py`
deliberately never sets it.)

### 3. Authentication (access token + refresh cookie)

- The backend issues a short-lived RS256 JWT **access token** plus an
  HttpOnly, backend-set `samvad_refresh` cookie.
- The frontend never stores the access token anywhere persistent — it lives
  only in a Zustand store in memory. On every page load, a Next.js route
  handler (`frontend/src/app/api/auth/bootstrap/route.ts`) acts as a
  backend-for-frontend: it forwards the HttpOnly cookie server-side to
  `POST /auth/token/refresh`, gets a fresh access token, and returns it to
  the browser — the refresh token itself never reaches client-side JS.
- This part of the integration was already correctly designed on the
  frontend side; it just needed the backend's actual URL wired in via
  `API_BASE_URL` / `NEXT_PUBLIC_API_BASE_URL`.

### 4. WebSocket auth — the main integration fix

This is where the two codebases, each independently hardened, disagreed:

- The backend's `channels_consumers/middleware.py` authenticates a WebSocket
  connection **before** `connect()` runs, using a **short-lived, single-use
  opaque ticket** passed as `?ticket=<...>` on the connection URL (minted via
  `POST /auth/ws-ticket`, Bearer-authenticated, 30s TTL, redeemed exactly
  once via Redis `GETDEL`). It does not accept a post-connect `{"type":
  "auth"}` frame at all, and only routes `ws/$` — not `/ws/chat/`.
- The frontend's original `socket.ts` assumed the opposite: connect first,
  then send the JWT in an `auth` frame, to `/ws/chat/`.

`frontend/src/lib/socket.ts` was rewritten to match the backend's actual,
more secure contract:
1. Fetch a ticket via `POST /auth/ws-ticket`.
2. Connect to `ws://<host>/ws/?ticket=<ticket>`.
3. On a `4001` close (ticket expired/rejected), silently refresh the access
   token and reconnect with a new ticket.

See the comment block at the top of that file for the full rationale.

### 5. WebSocket event payloads (known gap)

The backend's Channels consumer broadcasts flat, ID-only event payloads
(e.g. `{"type": "new_message", "conversation_id", "message_id", "sender_id",
"lamport_clock"}`) rather than a fully serialized object. Several event types
don't even include `conversation_id`. The frontend was originally written
assuming full objects nested under a `payload` key.

Rather than fabricate data the backend never sends, `socket.ts` now treats
each WS frame as a "something changed — invalidate and refetch" signal via
TanStack Query, falling back to a broader cache invalidation when an event
doesn't carry enough information to target a specific conversation. This is
functionally correct against the real wire format, though less optimistic
than in-place patching. If the backend is extended to include full
serialized objects (and `conversation_id`) on every broadcast, the precise
cache-patch helpers already in `socket.ts` (`prependMessageToCache`,
`patchMessageInCache`, etc.) can be wired back in per event type.

### 6. Subscriptions

The frontend originally sent explicit `subscribe_conversation` /
`unsubscribe_conversation` frames per open chat. The backend's consumer has
no handler for these — it auto-joins every conversation group the user is a
member of at connect time. Those two `socket.ts` methods are now no-ops
(kept only so call sites don't need to change) with a comment pointing at
`consumer.py`.

## Going to production

- Put a TLS-terminating reverse proxy (nginx, Caddy, an ALB, etc.) in front
  of the `api` service.
- Set `DJANGO_SETTINGS_MODULE=config.settings.production` for `api` and
  `celery_worker`, and provide real `DJANGO_SECRET_KEY`, `OTP_SECRET`,
  `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, and DB credentials via environment
  variables (see `backend/config/settings/production.py` — it fails fast at
  startup if any required secret is missing).
- Set the frontend's `NEXT_PUBLIC_API_BASE_URL`/`NEXT_PUBLIC_WS_BASE_URL` to
  the real `https://` / `wss://` origins, and `NEXT_PUBLIC_USE_MOCKS=false`.
- Generate a real JWT RSA keypair (`backend/scripts/generate_jwt_keys.sh`)
  and mount it read-only into the container — never commit it (already
  excluded via `.gitignore`).
