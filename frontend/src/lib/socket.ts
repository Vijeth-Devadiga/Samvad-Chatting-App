/**
 * SamvadSocket — the WebSocket gateway client.
 *
 * The reconnect/backoff schedule here is MANDATORY per Frontend Spec §7.1 and
 * implements the state machine defined in SRS §3.3.3. Do not alter it without
 * updating both specs.
 *
 * ─────────────────────────────────────────────────────────────────────────
 * INTEGRATION NOTE (frontend ⇄ backend wiring)
 * ─────────────────────────────────────────────────────────────────────────
 * This file matches the *actual* contract implemented by the Samvad
 * backend's hardened Channels consumer (`channels_consumers/consumer.py` +
 * `channels_consumers/middleware.py`):
 *
 *   1. AUTH: `JWTAuthMiddleware` authenticates the connection *before*
 *      `connect()` runs, using a short-lived, single-use opaque ticket
 *      passed as `?ticket=<...>` in the connection URL — not a
 *      `{ type: "auth" }` frame sent after the socket opens. The raw JWT
 *      access token is never put on the URL or sent as a frame in
 *      production (a raw `?token=` fallback exists server-side but is
 *      hard-disabled outside dev/`OTP_CONSOLE_OUTPUT`). Tickets are minted
 *      by `POST /auth/ws-ticket` (Bearer-authenticated) and expire in 30s,
 *      single-use (Redis GETDEL).
 *
 *   2. PATH: the backend only routes `ws/$` (see
 *      `channels_consumers/routing.py`) — not `/ws/chat/`.
 *
 *   3. EVENT SHAPE: the consumer broadcasts flat, ID-only payloads (e.g.
 *      `{ type: "new_message", conversation_id, message_id, sender_id,
 *      lamport_clock }`) rather than nesting a full serialized object under
 *      `payload.message`. Several events (`message_edited`, `reaction`, some
 *      `delivery_update` cases) don't even include `conversation_id`. Rather
 *      than guess at content that was never sent, this client treats WS
 *      frames as "something changed, go refetch" signals and invalidates
 *      the relevant React Query cache entries instead of patching in place.
 *      If the backend is extended to include full objects + conversation_id
 *      on every event, the invalidate-only calls below can be upgraded to
 *      precise cache patches — the pure helper functions at the bottom of
 *      this file are kept for exactly that purpose (and are already used by
 *      MessageInput's optimistic local echo).
 */

import { useAuthStore } from "@/stores/authStore";
import { useUiStore } from "@/stores/uiStore";
import { usePresenceStore, TYPING_TTL_MS } from "@/stores/presenceStore";
import type { QueryClient } from "@tanstack/react-query";
import type { components } from "@/types/api.gen";
import { env } from "@/lib/env";

type Message = components["schemas"]["Message"];

/** Flat event frame as actually emitted by `channels_consumers/consumer.py`. */
interface WsEvent {
  type: string;
  [key: string]: unknown;
}

export class SamvadSocket {
  private ws: WebSocket | null = null;
  private reconnectAttempts = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private heartbeatTimer: ReturnType<typeof setInterval> | null = null;
  private typingTimers: Map<string, ReturnType<typeof setTimeout>> = new Map();
  private queryClient: QueryClient | null = null;
  // FIX #8: destroyed flag is reset to false in reset() so login→logout→login works.
  private destroyed = false;
  // Guards against a slow ticket fetch racing a disconnect/reconnect.
  private connectGeneration = 0;

  private readonly backoffSchedule = [1000, 2000, 4000, 8000, 16000, 30000];

  // -------------------------------------------------------------------------
  // Public API
  // -------------------------------------------------------------------------

  bind(queryClient: QueryClient) {
    this.queryClient = queryClient;
  }

  /**
   * FIX #8: reset() clears the destroyed flag so that connect() works after a
   * previous disconnect() (e.g., when the user logs back in the same session).
   */
  reset() {
    this.destroyed = false;
    this.reconnectAttempts = 0;
  }

  /**
   * Opens the WebSocket connection.
   *
   * `accessToken` is used only to authenticate the ticket-exchange REST call
   * (`POST /auth/ws-ticket`) — it is never placed on the WebSocket URL or sent
   * as a frame. The resulting single-use ticket is what actually authenticates
   * the socket, matching `channels_consumers/middleware.py`.
   */
  connect(accessToken: string) {
    if (this.destroyed) return;
    const generation = ++this.connectGeneration;
    void this.openWithTicket(accessToken, generation);
  }

  private async openWithTicket(accessToken: string, generation: number) {
    useUiStore.getState().setConnectionState("connecting");

    let ticket: string;
    try {
      const res = await fetch(`${env.apiBaseUrl}/auth/ws-ticket`, {
        method: "POST",
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (!res.ok) throw new Error(`ws-ticket request failed: ${res.status}`);
      const body = (await res.json()) as { ticket: string };
      if (!body.ticket) throw new Error("ws-ticket response missing ticket");
      ticket = body.ticket;
    } catch {
      // Couldn't get a ticket (network error, expired session, etc.) — treat
      // like any other failed connection attempt and back off.
      if (this.destroyed || generation !== this.connectGeneration) return;
      useUiStore.getState().setConnectionState("reconnecting");
      this.scheduleReconnect();
      return;
    }

    // A newer connect() call superseded this one while we awaited the ticket.
    if (this.destroyed || generation !== this.connectGeneration) return;

    this.cleanup();

    const url = `${env.wsBaseUrl}/ws/?ticket=${encodeURIComponent(ticket)}`;
    this.ws = new WebSocket(url);

    this.ws.onopen = () => {
      if (generation !== this.connectGeneration) return;
      this.reconnectAttempts = 0;
      useUiStore.getState().setConnectionState("connected");
      this.startHeartbeat();
    };

    this.ws.onmessage = (e: MessageEvent<string>) => {
      try {
        const event = JSON.parse(e.data) as WsEvent;
        this.routeEvent(event);
      } catch {
        // Malformed message — discard silently, do not crash.
      }
    };

    this.ws.onclose = (e) => {
      this.stopHeartbeat();
      if (generation !== this.connectGeneration) return;
      if (e.code === 4001) {
        // Ticket invalid/expired/already redeemed, or session unauthenticated —
        // silent refresh then reconnect with a fresh ticket.
        void this.handleTokenExpiry();
      } else if (!this.destroyed) {
        useUiStore.getState().setConnectionState("reconnecting");
        this.scheduleReconnect();
      }
    };

    this.ws.onerror = () => {
      // onerror is always followed by onclose; handle everything there.
    };
  }

  /**
   * FIX #12: disconnect() now calls back into authStore's clearSession flow.
   * Callers that want to fully log out must call this before clearSession so
   * the stale socket doesn't stay alive.
   */
  disconnect() {
    this.destroyed = true;
    this.connectGeneration++;
    this.cleanup();
    useUiStore.getState().setConnectionState("disconnected");
  }

  /**
   * The backend auto-subscribes a connection to every conversation the user
   * is a member of at connect time (`_get_user_conversation_ids` in
   * `consumer.py`) — there is no `subscribe_conversation` frame type in the
   * consumer's handler table. These methods are intentionally no-ops kept
   * only so call sites (e.g. ChatView's mount/unmount effect) don't need to
   * change. If per-conversation subscribe/unsubscribe is added to the
   * backend later, re-enable a `send()` call here.
   */
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  subscribeConversation(conversationId: string) {
    // No-op — see class-level note above.
  }

  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  unsubscribeConversation(conversationId: string) {
    // No-op — see class-level note above.
  }

  sendTyping(conversationId: string, isTyping: boolean) {
    // Backend handlers are `typing_start` / `typing_stop` with a flat
    // `conversation_id` field (see `consumer.py::_handle_typing_start/stop`).
    this.send({
      type: isTyping ? "typing_start" : "typing_stop",
      conversation_id: conversationId,
    });
  }

  markDelivered(messageId: string) {
    this.send({ type: "mark_delivered", message_id: messageId });
  }

  markRead(conversationId: string, upToMessageId: string) {
    this.send({
      type: "mark_read",
      conversation_id: conversationId,
      up_to_message_id: upToMessageId,
    });
  }

  presenceSubscribe(userId: string) {
    this.send({ type: "presence_subscribe", user_id: userId });
  }

  presenceUnsubscribe(userId: string) {
    this.send({ type: "presence_unsubscribe", user_id: userId });
  }

  // -------------------------------------------------------------------------
  // Private helpers
  // -------------------------------------------------------------------------

  private send(data: object) {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(data));
    }
  }

  private scheduleReconnect() {
    if (this.reconnectAttempts >= 10) {
      useUiStore.getState().setConnectionState("failed");
      return;
    }
    const delay =
      this.backoffSchedule[
        Math.min(this.reconnectAttempts, this.backoffSchedule.length - 1)
      ];
    this.reconnectTimer = setTimeout(() => {
      if (this.destroyed) return;
      const token = useAuthStore.getState().accessToken;
      if (token) this.connect(token);
    }, delay);
    this.reconnectAttempts++;
  }

  private async handleTokenExpiry() {
    try {
      const res = await fetch("/api/auth/bootstrap", {
        method: "POST",
        credentials: "include",
      });
      // FIX #11: Check destroyed AFTER the async call returns. The user might
      // have logged out while we were waiting for the refresh response.
      if (this.destroyed) return;

      if (res.ok) {
        const body = (await res.json()) as {
          access_token: string;
          user: unknown;
        };
        // Validate the token is a non-empty string before storing it.
        if (!body.access_token) {
          useAuthStore.getState().clearSession();
          return;
        }
        const { setSession } = useAuthStore.getState();
        setSession(
          body.access_token,
          body.user as Parameters<typeof setSession>[1],
        );
        this.connect(body.access_token);
      } else {
        useAuthStore.getState().clearSession();
      }
    } catch {
      if (!this.destroyed) {
        useAuthStore.getState().clearSession();
      }
    }
  }

  private startHeartbeat() {
    this.heartbeatTimer = setInterval(() => {
      this.send({ type: "ping" });
    }, 25_000);
  }

  private stopHeartbeat() {
    if (this.heartbeatTimer) {
      clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = null;
    }
  }

  private cleanup() {
    this.stopHeartbeat();
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    // Clear all pending typing timers to prevent stale state
    this.typingTimers.forEach((timer) => clearTimeout(timer));
    this.typingTimers.clear();

    if (this.ws) {
      this.ws.onopen = null;
      this.ws.onmessage = null;
      this.ws.onclose = null;
      this.ws.onerror = null;
      if (
        this.ws.readyState === WebSocket.OPEN ||
        this.ws.readyState === WebSocket.CONNECTING
      ) {
        this.ws.close();
      }
      this.ws = null;
    }
  }

  // -------------------------------------------------------------------------
  // Event routing — matches the flat frames actually sent by consumer.py
  // -------------------------------------------------------------------------

  private routeEvent(event: WsEvent) {
    const qc = this.queryClient;
    if (!qc) return;

    switch (event.type) {
      case "new_message": {
        // Payload: { conversation_id, message_id, sender_id, lamport_clock }
        // No full Message object is sent, so refetch rather than patch.
        const conversationId = event.conversation_id as string | undefined;
        if (conversationId) {
          qc.invalidateQueries({ queryKey: ["messages", conversationId] });
        }
        qc.invalidateQueries({ queryKey: ["conversations", "list"] });
        break;
      }

      case "message_edited": {
        // Payload: { message_id, content, edited_at } — no conversation_id,
        // so we can't target a single conversation's cache; invalidate all
        // open message threads and let React Query refetch active ones.
        qc.invalidateQueries({
          predicate: (q) => q.queryKey[0] === "messages",
        });
        break;
      }

      case "message_deleted": {
        // Payload: { message_id, conversation_id }
        const p = event as unknown as {
          message_id: string;
          conversation_id: string;
        };
        this.patchMessageById(p.conversation_id, p.message_id, {
          is_deleted: true,
          content: null,
        });
        qc.invalidateQueries({ queryKey: ["messages", p.conversation_id] });
        break;
      }

      case "reaction": {
        // Payload: { message_id, user_id, ...reaction fields } — no
        // conversation_id either; broad-invalidate for the same reason as above.
        qc.invalidateQueries({
          predicate: (q) => q.queryKey[0] === "messages",
        });
        break;
      }

      case "delivery_update": {
        // Payload varies by origin:
        //  - from mark_read:      { conversation_id, reader_id, up_to_message_id, status }
        //  - from mark_delivered: { message_id, reader_id, status } (no conversation_id)
        const conversationId = event.conversation_id as string | undefined;
        if (conversationId) {
          qc.invalidateQueries({
            queryKey: ["conversations", "detail", conversationId],
          });
        } else {
          qc.invalidateQueries({
            predicate: (q) => q.queryKey[0] === "messages",
          });
        }
        break;
      }

      case "media_ready": {
        // Payload: { media_id, message_id, cdn_url, thumb_url } — no
        // conversation_id; broad-invalidate.
        qc.invalidateQueries({
          predicate: (q) => q.queryKey[0] === "messages",
        });
        break;
      }

      case "typing": {
        // Payload: { conversation_id, user_id, is_typing } — matches
        // presenceStore's fields exactly except there is no user display name.
        const p = event as unknown as {
          conversation_id: string;
          user_id: string;
          is_typing: boolean;
        };
        const presenceStore = usePresenceStore.getState();
        // No user_name on the wire; fall back to the id so the UI still has
        // *something* to render rather than silently dropping the event.
        presenceStore.setTyping(
          p.conversation_id,
          p.user_id,
          p.user_id,
          p.is_typing,
        );
        const timerKey = `${p.conversation_id}:${p.user_id}`;
        const existing = this.typingTimers.get(timerKey);
        if (existing) clearTimeout(existing);
        if (p.is_typing) {
          const timer = setTimeout(() => {
            usePresenceStore
              .getState()
              .setTyping(p.conversation_id, p.user_id, p.user_id, false);
            this.typingTimers.delete(timerKey);
          }, TYPING_TTL_MS);
          this.typingTimers.set(timerKey, timer);
        } else {
          this.typingTimers.delete(timerKey);
        }
        break;
      }

      case "presence_update": {
        // Payload: { user_id, online } (field is `online`, not `is_online`).
        const p = event as unknown as { user_id: string; online: boolean };
        usePresenceStore.getState().setOnline(p.user_id, p.online);
        break;
      }

      case "session_revoked":
        // FIX #12: Disconnect socket before clearing session so the stale WS
        // connection is not left open.
        this.disconnect();
        useAuthStore.getState().clearSession();
        break;

      case "error":
        // Server-side protocol error (e.g. unknown frame type) — non-fatal.
        break;

      case "pong":
        break;

      default:
        break;
    }
  }

  // -------------------------------------------------------------------------
  // Cache mutation helpers (kept for reuse if the backend starts sending full
  // objects + conversation_id on every event)
  // -------------------------------------------------------------------------

  private patchMessageById(
    conversationId: string,
    messageId: string,
    patch: Partial<Message>,
  ) {
    this.queryClient?.setQueryData(
      ["messages", conversationId],
      patchMessageInCache(messageId, patch),
    );
  }
}

// ---------------------------------------------------------------------------
// Pure cache updater functions (no side effects — easy to unit-test)
// ---------------------------------------------------------------------------

type InfiniteMessagesCache = {
  pages: Array<{ items: Message[]; meta: unknown }>;
  pageParams: unknown[];
};

export function prependMessageToCache(message: Message) {
  return (old: InfiniteMessagesCache | undefined): InfiniteMessagesCache => {
    if (!old)
      return { pages: [{ items: [message], meta: {} }], pageParams: [null] };
    const exists = old.pages.some((p) =>
      p.items.some((m) => m.id === message.id),
    );
    if (exists) return old;
    return {
      ...old,
      pages: [
        { ...old.pages[0], items: [message, ...old.pages[0].items] },
        ...old.pages.slice(1),
      ],
    };
  };
}

export function replaceTempMessageInCache(
  tempId: string,
  serverMessage: Message,
) {
  return (old: InfiniteMessagesCache | undefined): InfiniteMessagesCache => {
    if (!old) return old as never;
    const serverExists = old.pages.some((p) =>
      p.items.some((m) => m.id === serverMessage.id),
    );
    if (serverExists) {
      return {
        ...old,
        pages: old.pages.map((p) => ({
          ...p,
          items: p.items.filter((m) => m.id !== tempId),
        })),
      };
    }
    return {
      ...old,
      pages: old.pages.map((p) => ({
        ...p,
        items: p.items.map((m) => (m.id === tempId ? serverMessage : m)),
      })),
    };
  };
}

export function patchMessageInCache(
  messageId: string,
  patch: Partial<Message>,
) {
  return (old: InfiniteMessagesCache | undefined): InfiniteMessagesCache => {
    if (!old) return old as never;
    return {
      ...old,
      pages: old.pages.map((p) => ({
        ...p,
        items: p.items.map((m) =>
          m.id === messageId ? { ...m, ...patch } : m,
        ),
      })),
    };
  };
}

/** Module-level singleton instance shared across the whole app. */
export const socket = new SamvadSocket();
