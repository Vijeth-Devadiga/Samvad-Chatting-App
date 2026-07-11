# Samvad Frontend — Security & Bug Audit Report

## Summary

| Severity | Count | Fixed |
|---|---|---|
| 🔴 Critical | 3 | 3 |
| 🟠 High | 8 | 8 |
| 🟡 Medium | 6 | 6 |
| **Total** | **17** | **17** |

---

## 🔴 Critical

### C-1 · Idempotency Key Mismatch — Optimistic Updates Never Resolve
**File:** `src/components/chat/MessageInput.tsx`

`mutationFn` and `onMutate` each called `uuidv4()` independently, producing two
different keys per send. The optimistic placeholder was created with `temp-{keyA}`
while the server ACK referenced `temp-{keyB}`, so the placeholder was never swapped
for the real message. Every sent message appeared twice — once as a permanent "pending"
ghost and once as the real message from the server's `new_message` WS event.

**Fix:** Generate the idempotency key once in `handleSend`, pass it as part of the
mutation variable (`{ content, idempotencyKey }`) so both `onMutate` and `mutationFn`
share the same key.

---

### C-2 · WebSocket Access Token Exposed in URL Query String
**File:** `src/lib/socket.ts`

The access token was placed in the WebSocket URL:
```
ws://host/ws/chat/?token=eyJ...
```
This exposes the token in server access logs, browser history, and `Referer` headers
sent to any third-party resource loaded on the page — a permanent credential leak.

**Fix:** Open the WebSocket connection without a token. Send a `{ type: "auth", payload: { token } }`
frame as the first message after `onopen`, which is never logged by HTTP servers.

---

### C-3 · clearHistory and leaveOrDelete Were UI-Only (No API Calls)
**File:** `src/components/chat/ChatView.tsx`

Both "Clear chat history" and "Leave group / Delete conversation" confirm handlers
only mutated the local React Query cache. No API call was made, so the changes were
lost on every page refresh and were invisible to the backend.

**Fix:** Added `clearHistoryMutation` (POST `/conversations/{id}/clear`) and
`leaveOrDeleteMutation` (DELETE `/conversations/{id}/membership`) backed by the
typed API client. Cache is cleared via `queryClient.removeQueries` after confirmed
server success, then the user is navigated to `/`.

---

## 🟠 High

### H-1 · BFF Route Dropped Multiple Set-Cookie Headers
**File:** `src/app/api/auth/bootstrap/route.ts`

`headers.get("set-cookie")` concatenates multiple `Set-Cookie` values with `", "`
which corrupts them (commas are valid inside `expires=` date values). If the backend
rotated two cookies simultaneously (e.g., `refresh_token` and `__Host-session`),
only a malformed combined value was forwarded to the browser. Subsequent requests
would fail authentication.

**Fix:** Use `headers.getSetCookie()` (Node 18 / WinterCG) which returns an array
of intact, individual `Set-Cookie` strings. Each is forwarded with `headers.append()`.
Also: validate the returned `access_token` is non-empty before using it; use the
server-only `API_BASE_URL` env var (not `NEXT_PUBLIC_`) for backend calls.

---

### H-2 · authedFetch Bypassed Silent-Refresh Middleware
**File:** `src/lib/api/users.ts`

Profile and privacy API calls used a raw `fetch()` wrapper that did not go through
the `openapi-fetch` middleware chain. When the access token expired, the 401 response
was thrown immediately with no retry, leaving the profile and privacy settings pages
broken until the user refreshed the browser.

Additionally, `Content-Type: application/json` was unconditionally sent on all
requests, including GET and DELETE requests that carry no body — violating HTTP
semantics and potentially causing rejections on strict servers.

**Fix:** Added 401 detection + one silent-refresh attempt to `authedFetch`. Token
validation (`if (!body.access_token) return false`) added to the refresh path.
`Content-Type` is now conditional on the presence of a request body.

---

### H-3 · Scroll-to-Bottom Fired on Old-Page Loads
**File:** `src/components/chat/MessageList.tsx`

`useEffect(..., [data?.pages.length])` triggered on every change to the pages array,
including when the user scrolled up to load older messages. Loading page 2 of history
caused the viewport to jump to the bottom, discarding the user's reading position.

**Fix:** Track `firstPageCount` (the item count of the first/newest page only).
Scroll only when that count increases (new message arrived). Loading old pages adds
to deeper pages and does not change `firstPageCount`. Also: restore scroll position
after old pages insert above the current view using `scrollHeight` delta tracking.

---

### H-4 · socket.destroyed Flag Never Reset After Logout
**File:** `src/lib/socket.ts` and `src/components/AuthBootstrap.tsx`

`socket.disconnect()` set `this.destroyed = true`, which caused `connect()` to
return early. The flag was never reset. After a user logged out and logged back in
during the same browser session, the WebSocket never reconnected — all real-time
features silently stopped working.

**Fix:** Added `socket.reset()` which clears `destroyed` and `reconnectAttempts`.
`AuthBootstrap` calls `socket.reset()` before `socket.connect()` on every
successful bootstrap so each login starts fresh.

---

### H-5 · clearSession Never Disconnected the WebSocket
**File:** Multiple — account page, sessions page, `socket.ts`

`clearSession()` cleared in-memory auth state but left the WebSocket connection
open and actively receiving events. After logout, the stale socket continued
processing server events, potentially writing stale data to the React Query cache
for the next user.

**Fix:** Created `src/lib/signOut.ts` — a canonical logout utility that always
tears down in order: `socket.disconnect()` → API logout call → `clearSession()` →
`queryClient.clear()`. All logout call sites (account settings, sessions page,
`session_revoked` WS event) now use this utility.

---

### H-6 · handleTokenExpiry Had No Destroyed Guard After Await
**File:** `src/lib/socket.ts`

`handleTokenExpiry` called `socket.connect()` after awaiting the bootstrap fetch.
If `disconnect()` was called during that await (e.g., the user clicked "Sign out"
while the refresh was in-flight), the socket would reconnect immediately after
the session was supposed to be closed.

**Fix:** Added `if (this.destroyed) return` after the async fetch returns.

---

### H-7 · OfflineBanner Read Stale Store State in Render
**File:** `src/components/ui/OfflineBanner.tsx`

`ManualRetryButton` called `useAuthStore.getState()` at render time — the non-reactive
Zustand API. This captured the access token once when the button mounted. If the token
was refreshed while the banner was visible (very likely, since disconnection and token
expiry often coincide), the retry button would attempt to connect with the old,
expired token.

**Fix:** Changed to `useAuthStore((s) => s.accessToken)` — a reactive subscription
that re-renders the button whenever the token changes.

---

### H-8 · Query Key Collision Between Conversation List and Detail
**File:** `src/lib/socket.ts`, `src/components/chat/ChatView.tsx`, `src/components/conversations/ConversationList.tsx`

All conversation-related queries used `["conversations"]` as the root key. This meant:
- `invalidateQueries({ queryKey: ["conversations"] })` (intended for the list) also
  invalidated detail queries, causing unnecessary re-fetches of every open conversation.
- WS events that targeted a specific conversation ID would accidentally match the list
  query if they used the same prefix.

**Fix:** Established a clear key hierarchy:
- List: `["conversations", "list"]`
- Detail: `["conversations", "detail", conversationId]`
- Pinned: `["conversations", "detail", conversationId, "pinned"]`

All WS event handlers, mutations, and query definitions updated accordingly.

---

## 🟡 Medium

### M-1 · next.config.mjs Image Hostname `"**"` Allows Any Domain
**File:** `next.config.mjs`

`hostname: "**"` allowed Next.js to optimise/proxy images from any HTTPS origin.
A crafted message containing an arbitrary CDN URL could route external image traffic
through the application's domain, masking the true source and bypassing browser CSP.

**Fix:** Hostname now reads from `NEXT_PUBLIC_CDN_HOSTNAME` env var (defaults to
`localhost` for development). Image origins not matching the configured CDN return 400.

---

### M-2 · CSP `unsafe-eval` Shipped to Production
**File:** `next.config.mjs`

`'unsafe-eval'` was included in `script-src` unconditionally. It is only required
by MSW's service-worker code in development. In production it significantly amplifies
XSS: any injected script that reaches `eval()`, `new Function()`, or `setTimeout(str)`
gets a free path to arbitrary code execution.

**Fix:** `'unsafe-eval'` is now only added to `script-src` when
`NODE_ENV === "development"`. Production CSP uses `'self' 'unsafe-inline'` only
(inline still required by Next.js hydration bootstrap). `connect-src` and `img-src`
are also scoped to the configured API and CDN origins rather than the broad `https:`.

---

### M-3 · Hardcoded `full_name: "New User"` in Register Call
**File:** `src/app/(auth)/login/page.tsx`

New users were registered with `full_name: "New User"`. This placeholder name was
visible to contacts who searched for the user or were in a group with them during
the window between registration and onboarding completion — potentially minutes.

**Fix:** The login flow now detects new users (404 from POST `/auth/login`) and
collects their real name on the same page before calling POST `/auth/register`.
The onboarding page now only handles avatar upload and "about" text.

---

### M-4 · Route Param Not Validated as UUID
**File:** `src/app/(app)/chat/[id]/page.tsx`

`params.id` was passed directly to `ChatView` and then to the API without
validation. A crafted URL like `/chat/../../../../etc` or `/chat/<xss>` would reach
`getConversation()`, which constructs the fetch URL with template literals. While the
API would reject it, this created unnecessary network calls and potential path
traversal edge cases.

**Fix:** The page Server Component validates `params.id` against a strict UUID v4
regex before rendering. Invalid IDs return Next.js's `notFound()` (HTTP 404) with
no API call made.

---

### M-5 · parseMessageContent Returns `""` in SSR Context
**File:** `src/lib/parseMessage.ts`

The function returned an empty string when `typeof window === "undefined"`. Steps
1–3 (HTML escaping, markdown transforms, linkification) are pure string operations
with no DOM dependency and are safe to run server-side. Only step 4 (DOMPurify)
requires the browser DOM.

**Fix:** Steps 1–3 now execute unconditionally. DOMPurify (step 4) is only applied
in the browser. The SSR output of steps 1–3 is safe from raw HTML injection because
step 1 escapes all entities before any tags are ever introduced.

---

### M-6 · Duplicate JSDoc Block in parseMessage.ts
**File:** `src/lib/parseMessage.ts`

The `parseMessageContent` function had its full JSDoc comment duplicated verbatim
immediately above the function definition. While cosmetic, it indicated the file
had been edited in an inconsistent state and made the code harder to maintain.

**Fix:** Removed the duplicate. The module-level JSDoc at the top of the file now
documents the full pipeline; the function-level comment covers only SSR behaviour.

---

## Files Changed

| File | Bugs Fixed |
|---|---|
| `src/lib/socket.ts` | C-2, H-4, H-5 (session_revoked), H-6, H-8 |
| `src/components/chat/MessageInput.tsx` | C-1 |
| `src/components/chat/ChatView.tsx` | C-3, H-8 |
| `src/components/chat/MessageList.tsx` | H-3 |
| `src/app/api/auth/bootstrap/route.ts` | H-1 |
| `src/lib/api/users.ts` | H-2 |
| `src/components/ui/OfflineBanner.tsx` | H-7 |
| `src/lib/signOut.ts` *(new)* | H-5 |
| `src/components/AuthBootstrap.tsx` | H-4 |
| `src/app/(app)/settings/account/page.tsx` | H-5 |
| `src/app/(app)/settings/sessions/page.tsx` | H-5 |
| `src/components/conversations/ConversationList.tsx` | H-8 |
| `next.config.mjs` | M-1, M-2 |
| `src/app/(auth)/login/page.tsx` | M-3 |
| `src/app/(app)/chat/[id]/page.tsx` | M-4 |
| `src/lib/parseMessage.ts` | M-5, M-6 |
| `.env.example` | M-1 (CDN_HOSTNAME), H-1 (API_BASE_URL) |
