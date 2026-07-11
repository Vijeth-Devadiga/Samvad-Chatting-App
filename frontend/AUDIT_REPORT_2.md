# Samvad Frontend — Component & Logic Test Pass #2

This is a second pass on top of `AUDIT_REPORT.md` (17 issues, previously fixed).
Verification steps run: `tsc --noEmit`, `next lint`, `next build` — all clean
before **and** after these fixes; every issue below was found by reading the
component logic against how it's actually wired together at runtime, not by
the compiler or linter (these are the kinds of bugs that TypeScript can't
catch, since every piece is individually well-typed).

## Summary

| # | Severity | Component | Issue |
|---|---|---|---|
| 1 | 🔴 Critical | `ChatView` / `MessageInput` / `MessageList` | Per-conversation state leaks across chats (no remount on route param change) |
| 2 | 🟠 High | `ConversationList` | Pagination configured but never triggered — chats beyond page 1 never load |
| 3 | 🟠 High | `socket.ts` | `typing_indicator` payload read with wrong field casing — feature silently dead |
| 4 | 🟡 Medium | `parseMessage.ts` | Markdown-lite ran before linkification and corrupted URLs containing `_ * ~ \`` |
| 5 | 🟡 Medium | `MessageInput` | Typed text / reply-to context silently lost if send or edit fails |

---

### 1 · 🔴 Cross-Conversation State Leakage
**Files:** `src/app/(app)/chat/[id]/page.tsx`, `ChatView.tsx`, `MessageInput.tsx`, `MessageList.tsx`

Next.js App Router reuses the same page component instance when only a
dynamic segment changes (`/chat/A` → `/chat/B` via `router.push`) — it does
**not** remount. Nothing in this tree was keyed by `conversationId`, so all
local component state persisted across chat switches:

- `ChatView`'s `replyTo`/`editTarget`/`deleteTarget` state didn't reset, so
  the "Replying to…" or "Editing message" banner from chat A could still be
  showing (and functional) after navigating to chat B.
- `MessageInput`'s `text` state is initialized once via `useState(() => ...)`.
  Since the component never remounted, switching chats left chat A's unsent
  text sitting in the input box for chat B.
- Worse: the draft-persistence effect
  (`useEffect(() => { setDraft(conversationId, text) }, [text, conversationId, ...])`)
  re-runs whenever `conversationId` changes, using the **stale leftover
  text**. This overwrote chat B's actual saved draft with chat A's leftover
  text — real data corruption in the drafts store (and its `localStorage`
  backing).
- `MessageList`'s scroll-tracking refs (`isInitialLoadRef`,
  `prevFirstPageCountRef`) also didn't reset, so opening a new conversation
  could skip the "scroll to bottom on open" behavior or misfire the
  scroll-preservation logic meant for loading older history.

**Fix:** `ChatPage` now renders `<ChatView key={params.id} ... />`. Keying on
the id forces a full remount of `ChatView` and everything under it on every
conversation switch, so all of the above state starts fresh and reads the
correct conversation's draft from the store.

---

### 2 · 🟠 Conversation List Pagination Never Fires
**File:** `src/components/conversations/ConversationList.tsx`

The sidebar list used `useInfiniteQuery` with a correct `getNextPageParam`,
but nothing in the component ever called `fetchNextPage()` — no scroll
handler, no "load more" button, no intersection observer. Any account with
more conversations than a single API page returns would only ever see the
first page; everything past it was permanently inaccessible in the UI (the
compare-and-fix in `MessageList.tsx` for the messages pane already had this
wired up correctly — this was the same pattern missing from the sidebar).

**Fix:** Added an `onScroll` handler that calls `fetchNextPage()` when the
user scrolls within 150px of the bottom of the list, plus a small "Loading
more…" indicator, matching the pattern already used in `MessageList`.

---

### 3 · 🟠 Typing Indicators Silently Broken
**File:** `src/lib/socket.ts`

Every other inbound WS event in this file destructures **snake_case**
fields (`conversation_id`, `message_id`, `user_id`, `is_online`, …), matching
the snake_case the client itself sends for typing events
(`{ conversation_id: conversationId }` in `sendTyping()`). The
`typing_indicator` handler was the one exception — it was typed and
destructured as `{ conversationId, userId, userName, isTyping }` (camelCase).
Against a server that (consistently, like every other event) sends
snake_case, every one of those fields would read as `undefined`:
`presenceStore.setTyping(undefined, undefined, undefined, undefined)` — the
typing dots would never appear, and the 5-second auto-clear timer would key
itself as `"undefined:undefined"` for every user in every conversation,
silently colliding with itself.

**Fix:** `TypingIndicator` type and the handler now use
`conversation_id` / `user_id` / `user_name` / `is_typing`, consistent with
the rest of the file and with what's actually sent over the wire.

---

### 4 · 🟡 Markdown-Lite Corrupted URLs
**File:** `src/lib/parseMessage.ts`

The pipeline ran `applyMarkdownLite()` **before** `linkify()`. The
markdown-lite regexes treat `_ * ~ \`` as formatting delimiters with no
awareness of URL boundaries. Since URLs very commonly contain underscores
(slugs like `my_page_name`), and less commonly `*`, `~`, or `` ` ``, a
message like:

```
check https://example.com/my_page_name out
```

had `_page_` matched by the italic rule and turned into
`https://example.com/my<em>page</em>name` — a broken link — *before*
linkification ever ran on it.

**Fix:** URLs are now extracted into inert placeholder tokens
(`\u0000LINK0\u0000`, etc.) immediately after HTML-escaping, so the
markdown-lite transforms can no longer see or touch them. The placeholders
are swapped back for real `<a>` tags afterward. Verified against:
`.../my_page_name`, `mailto:a_b@example.com`, and a stress case with
`* ~ \`` all inside one URL — all now render as a single intact link, and
plain `*bold*`/`_italic_`/`~strike~`/`` `code` `` elsewhere in the message
still transform normally.

---

### 5 · 🟡 Draft/Reply Context Lost on Send or Edit Failure
**File:** `src/components/chat/MessageInput.tsx`

`handleSend()` cleared the textarea and the reply-to banner immediately when
`mutate()` was *called*, not when it *succeeded*. If the network request
failed (offline, server error, etc.), the toast said "Failed to send" but
the user's typed message — and which message they were replying to — was
already gone, with no way to recover it except retyping from memory.

**Fix:**
- `onClearReply()` / `onClearEdit()` now fire in `onSuccess`, not eagerly in
  `handleSend` — the reply banner and edit mode stay in place until the
  server actually confirms the action.
- On `onError`, the typed content is restored into the textarea (only if the
  box is currently empty, so it doesn't clobber something new the user has
  since started typing) so a failed send/edit can be retried with one tap
  instead of retyping.

---

## Verification

- `npx tsc --noEmit` — clean, before and after.
- `npx next lint` — clean, before and after.
- `npx next build` — production build succeeds, all 16 routes generate.
- Manually traced every component under `src/components/` against its
  consumers (`ConversationList`, `ConversationListItem`, `ChatHeader`,
  `ChatView`, `MessageList`, `MessageBubble`, `MessageInput`,
  `DeleteMessageDialog`, `Dialog`/`ConfirmDialog`, `DropdownMenu`,
  `OfflineBanner`, `AuthBootstrap`) plus the supporting logic in
  `socket.ts`, `parseMessage.ts`, `dateFormat.ts`, and the Zustand stores.
- Isolated unit check of the new URL-protection logic in `parseMessage.ts`
  against underscore/asterisk/tilde/backtick edge cases (see §4).

## Files Changed

| File | Issue(s) Fixed |
|---|---|
| `src/app/(app)/chat/[id]/page.tsx` | #1 |
| `src/components/conversations/ConversationList.tsx` | #2 |
| `src/lib/socket.ts` | #3 |
| `src/lib/parseMessage.ts` | #4 |
| `src/components/chat/MessageInput.tsx` | #5 |
