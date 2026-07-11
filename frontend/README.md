# Samvad Frontend

Next.js 14 (App Router) client for the Samvad real-time messaging platform.

## Stack

- Next.js 14 + React 18 + TypeScript
- TanStack Query for server state / cache
- Zustand for client state (auth session, presence, UI)
- `openapi-fetch`, typed against `openapi.yaml` (the binding REST contract with the backend)
- Native `WebSocket` client (`src/lib/socket.ts`) for real-time events
- MSW (Mock Service Worker) for running the UI without a live backend

## Environment variables

Copy `.env.example` to `.env.local` and fill in values:

| Variable | Used by | Notes |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | Browser | REST API base, e.g. `http://localhost:8000/api/v1` |
| `API_BASE_URL` | Server (Next.js route handlers) | Internal/private backend URL for BFF routes. Falls back to the public var. |
| `NEXT_PUBLIC_WS_BASE_URL` | Browser | WebSocket origin, e.g. `ws://localhost:8000` (no path — `/ws/` is appended in code) |
| `NEXT_PUBLIC_CDN_HOSTNAME` | Browser + build | Scopes `next/image` and CSP `img-src`/`connect-src` to a known origin |
| `NEXT_PUBLIC_VAPID_PUBLIC_KEY` | Browser | Optional, for Web Push |
| `NEXT_PUBLIC_USE_MOCKS` | Browser | `"true"` runs entirely against MSW fixtures; `"false"` talks to a real backend |

## Running against the real backend

1. Start the backend (see `../backend/README.md` or the root `docker-compose.yml`).
2. Set `NEXT_PUBLIC_USE_MOCKS=false` in `.env.local` (already the default here).
3. `npm install && npm run dev`, then open http://localhost:3000.

## Running against mocks only (no backend needed)

Set `NEXT_PUBLIC_USE_MOCKS=true` in `.env.local`. `AuthBootstrap` starts the MSW
service worker before doing anything else, and all `apiClient` calls are
intercepted by the handlers in `src/mocks/`.

## How auth is wired to the backend

- Login/OTP verification returns a short-lived JWT **access token**, kept
  **only in memory** (`src/stores/authStore.ts` — never localStorage/sessionStorage),
  plus an HttpOnly `samvad_refresh` cookie set directly by the backend.
- On every full page load, `AuthBootstrap` calls `POST /api/auth/bootstrap`
  (a Next.js route handler acting as a BFF), which forwards the HttpOnly
  cookie to the backend's `POST /auth/token/refresh`, gets a new access
  token, fetches `GET /users/me`, and returns both to the browser in one
  round trip. The refresh cookie itself never reaches client JS.
- `src/lib/api/client.ts` attaches `Authorization: Bearer <token>` to every
  REST call and transparently retries once via the same bootstrap route on
  a 401.

## How the WebSocket is wired to the backend

The backend (`channels_consumers/`) authenticates WebSocket connections
**before** accepting them, using a short-lived, single-use ticket — not a
raw JWT and not a post-connect auth frame:

1. `src/lib/socket.ts` calls `POST /auth/ws-ticket` (Bearer-authenticated)
   to mint a 30-second, single-use ticket.
2. It opens `ws://<host>/ws/?ticket=<ticket>`. The ticket is redeemed
   exactly once server-side; a stolen/replayed ticket doesn't work twice.
3. On a `4001` close code (ticket expired/invalid), the client transparently
   refreshes the access token via the bootstrap route and retries with a
   fresh ticket.

See the large comment block at the top of `src/lib/socket.ts` for the full
list of wire-format details (event names, payload shapes) this client was
adapted to match, and the known gaps between what the backend currently
sends and what a fully "optimistic" real-time UI would want.

## Scripts

```bash
npm run dev      # start dev server on :3000
npm run build    # production build
npm run start    # run a production build
npm run lint     # eslint
```

## Docker

```bash
docker build -t samvad-frontend \
  --build-arg NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1 \
  --build-arg NEXT_PUBLIC_WS_BASE_URL=ws://localhost:8000 \
  .
docker run -p 3000:3000 -e API_BASE_URL=http://api:8000/api/v1 samvad-frontend
```

Or just use the root-level `docker-compose.yml`, which builds and wires this
together with the backend, Postgres, and Redis in one command.
