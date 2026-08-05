import { apiClient, unwrap } from "@/lib/api/client";
import type { components } from "@/types/api.gen";

type SendMessageRequest = components["schemas"]["SendMessageRequest"];

/**
 * GET /conversations — list all conversation summaries.
 *
 * FIX QA-D1 (post-QA-pass correction): was calling "/conversations" (no
 * trailing slash) -- see the identical fix + explanation in
 * src/lib/api/contacts.ts::getContacts. Same root cause, same fix.
 */
export async function getConversations(params?: {
  cursor?: string | null;
  limit?: number;
  filter?: "active" | "archived" | "all";
}) {
  const result = await apiClient.GET("/conversations/", {
    params: {
      query: {
        ...(params?.cursor ? { cursor: params.cursor } : {}),
        ...(params?.limit ? { limit: params.limit } : {}),
        ...(params?.filter ? { filter: params.filter } : {}),
      },
    },
  });
  return unwrap(result);
}

/**
 * POST /conversations/create — initiate or resolve a private conversation.
 *
 * FIX QA-D9 (post-QA-pass correction): this previously POSTed to
 * `${apiBaseUrl}/conversations` (no trailing slash, and not `/create`) with
 * a `recipient_id` body field. The backend's actual route is
 * `POST /conversations/create` (see apps/conversations/urls.py) and its
 * view (`ConversationCreateView.post`) reads `request.data.get("participant_id")`
 * -- neither the path nor the body field name matched, so starting any new
 * 1:1 chat from the UI was completely broken end-to-end (every call 404'd
 * before the body was ever inspected). The stale comment this replaced
 * ("OpenAPI spec lists /conversations as GET-only; called via raw fetch
 * per SRS §8.1") documents *why* someone reached for a raw-fetch escape
 * hatch instead of the typed client, but the URL and body they landed on
 * were never actually correct either way. Now uses the typed client like
 * every other call in this file, since the real path is fully covered by
 * the OpenAPI spec -- no escape hatch needed.
 */
export async function createOrResolveConversation(recipientId: string) {
  const result = await apiClient.POST("/conversations/create", {
    body: { participant_id: recipientId },
  });
  return unwrap(
    result,
  ) as unknown as components["schemas"]["ConversationSummary"];
}

/** GET /conversations/{id} — get conversation detail. */
export async function getConversation(id: string) {
  const result = await apiClient.GET("/conversations/{id}", {
    params: { path: { id } },
  });
  return unwrap(result);
}

/** GET /conversations/{id}/messages — cursor-paginated messages (newest first). */
export async function getMessages(
  conversationId: string,
  params?: { cursor?: string | null; limit?: number },
) {
  const result = await apiClient.GET("/conversations/{id}/messages", {
    params: {
      path: { id: conversationId },
      query: {
        ...(params?.cursor ? { cursor: params.cursor } : {}),
        ...(params?.limit ? { limit: params.limit } : {}),
      },
    },
  });
  return unwrap(result);
}

/**
 * POST /conversations/{id}/messages/send — send a message.
 *
 * FIX QA-D10 (post-QA-pass correction): was calling
 * `POST /conversations/{id}/messages` -- the backend's send-message route
 * is `POST /conversations/{id}/messages/send` (see
 * apps/conversations/urls.py); the shorter path only has a GET handler
 * (message listing). This is, functionally, "sending a chat message
 * didn't work" -- the single most core action in the app.
 */
export async function sendMessage(
  conversationId: string,
  body: SendMessageRequest,
) {
  const result = await apiClient.POST("/conversations/{id}/messages/send", {
    params: { path: { id: conversationId } },
    body,
  });
  return unwrap(result);
}

/** PATCH /conversations/{id}/messages/{msg_id} — edit a message (within 15 min). */
export async function editMessage(
  conversationId: string,
  messageId: string,
  content: string,
) {
  const result = await apiClient.PATCH(
    "/conversations/{id}/messages/{msg_id}",
    {
      params: { path: { id: conversationId, msg_id: messageId } },
      body: { content },
    },
  );
  return unwrap(result);
}

/**
 * DELETE /conversations/{id}/messages/{msg_id} — delete a message.
 * scope: "me" = delete for self only | "all" = delete for everyone.
 */
export async function deleteMessage(
  conversationId: string,
  messageId: string,
  scope: "me" | "all",
) {
  await apiClient.DELETE("/conversations/{id}/messages/{msg_id}", {
    params: {
      path: { id: conversationId, msg_id: messageId },
      query: { scope },
    },
  });
}

/**
 * POST /conversations/{id}/messages/{msg_id}/reactions — add/replace a reaction.
 *
 * FIX QA-D11 (post-QA-pass correction): path was singular "/react"; the
 * backend route is plural "/reactions" (see apps/conversations/urls.py).
 */
export async function reactToMessage(
  conversationId: string,
  messageId: string,
  emoji: string,
) {
  const result = await apiClient.POST(
    "/conversations/{id}/messages/{msg_id}/reactions",
    {
      params: { path: { id: conversationId, msg_id: messageId } },
      body: { emoji },
    },
  );
  return unwrap(result);
}

/**
 * DELETE /conversations/{id}/messages/{msg_id}/reactions — remove own reaction.
 * FIX QA-D11: path was singular "/react"; see reactToMessage above. The
 * backend previously had no DELETE handler on this route at all -- added
 * as part of this same fix pass (FIX QA-D3 on the backend side).
 */
export async function removeReaction(
  conversationId: string,
  messageId: string,
) {
  await apiClient.DELETE("/conversations/{id}/messages/{msg_id}/reactions", {
    params: { path: { id: conversationId, msg_id: messageId } },
  });
}

/** POST /conversations/{id}/messages/{msg_id}/pin — pin a message. */
export async function pinMessage(conversationId: string, messageId: string) {
  const result = await apiClient.POST(
    "/conversations/{id}/messages/{msg_id}/pin",
    { params: { path: { id: conversationId, msg_id: messageId } } },
  );
  return unwrap(result);
}

/** DELETE /conversations/{id}/messages/{msg_id}/pin — unpin a message. */
export async function unpinMessage(conversationId: string, messageId: string) {
  await apiClient.DELETE("/conversations/{id}/messages/{msg_id}/pin", {
    params: { path: { id: conversationId, msg_id: messageId } },
  });
}

/**
 * Forward a message to other conversations.
 *
 * FIX QA-D12 (post-QA-pass correction): the backend has no message-forward
 * endpoint at all (`POST /conversations/{id}/messages/{msg_id}/forward`
 * doesn't exist anywhere in apps/conversations/urls.py). Rather than call a
 * route that will always 404, this is implemented client-side as N
 * ordinary send-message calls against each target conversation, carrying
 * the original message's content and any attached media forward. This is a
 * strictly weaker feature than a "real" server-side forward (no
 * "Forwarded" provenance marker on the resulting messages, no atomicity
 * across targets), documented as a known gap in qa_report.md; a real
 * backend endpoint would be the better long-term fix if this feature is a
 * priority.
 *
 * Takes the message object directly (the caller already has it -- that's
 * how a "forward" button gets shown for a specific message in the first
 * place) rather than re-fetching by id: there's no single-message GET
 * endpoint on the backend, and re-deriving "the message with this id" from
 * the paginated list endpoint would mean scanning potentially many pages
 * of history for an old message.
 */
export async function forwardMessage(
  message: Pick<
    components["schemas"]["Message"],
    "type" | "content" | "attachments"
  >,
  targetConversationIds: string[],
) {
  const mediaIds = (message.attachments ?? [])
    .map((a) => a.id)
    .filter((id): id is string => Boolean(id));

  await Promise.all(
    targetConversationIds.map((targetId) =>
      sendMessage(targetId, {
        type: message.type,
        content: message.content,
        ...(mediaIds.length ? { media_ids: mediaIds } : {}),
        idempotency_key: crypto.randomUUID(),
        client_timestamp: new Date().toISOString(),
      } as SendMessageRequest),
    ),
  );
}

/**
 * POST /conversations/{id}/messages/read — mark messages as read up to given message.
 * FIX QA-D13 (post-QA-pass correction): path was "/conversations/{id}/read";
 * the backend route is "/conversations/{id}/messages/read" (see
 * apps/conversations/urls.py ReadReceiptView).
 * FIX QA-D32 (post-QA-pass correction): body field was also wrong
 * ("last_read_message_id" instead of the backend's actual
 * "up_to_message_id" -- see ReadReceiptView.post).
 */
export async function markRead(conversationId: string, lastMessageId: string) {
  await apiClient.POST("/conversations/{id}/messages/read", {
    params: { path: { id: conversationId } },
    body: { up_to_message_id: lastMessageId },
  });
}

/**
 * PATCH /conversations/{id}/settings — mute / archive / pin / notification level.
 * FIX QA-D14 (post-QA-pass correction): path was "/conversations/{id}/membership";
 * the backend route is "/conversations/{id}/settings" (see
 * apps/conversations/urls.py ConversationSettingsView).
 *
 * FIX QA-D31 (post-QA-pass correction): the backend's actual field names
 * (muted_all, muted_until_hours, archived, pinned) don't match the more
 * conventional is_muted/mute_duration/is_archived/is_pinned names every
 * call site in ChatView.tsx already uses -- rather than touch three call
 * sites (and lose the nicer enum-based mute-duration API), this function
 * now translates the nicer shape into the real wire shape internally.
 */
export async function updateMembership(
  conversationId: string,
  body: {
    is_muted?: boolean;
    mute_duration?: "8h" | "1w" | "1y" | "always" | null;
    is_archived?: boolean;
    is_pinned?: boolean;
    notification_level?: "all" | "mentions" | "none";
    disappearing_ttl_seconds?: number | null;
  },
) {
  const wireBody: components["schemas"]["UpdateMembershipRequest"] = {};

  if (body.is_muted !== undefined) wireBody.muted_all = body.is_muted;
  if (body.mute_duration !== undefined && body.mute_duration !== null) {
    const hoursByDuration: Record<"8h" | "1w" | "1y" | "always", number> = {
      "8h": 8,
      "1w": 24 * 7,
      "1y": 24 * 365,
      always: 0, // "always" is represented as muted_all=true (no expiry), not a huge hour count
    };
    if (body.mute_duration === "always") {
      wireBody.muted_all = true;
    } else {
      wireBody.muted_until_hours = hoursByDuration[body.mute_duration];
    }
  }
  if (body.is_archived !== undefined) wireBody.archived = body.is_archived;
  if (body.is_pinned !== undefined) wireBody.pinned = body.is_pinned;
  if (body.notification_level !== undefined)
    wireBody.notification_level = body.notification_level;
  if (body.disappearing_ttl_seconds !== undefined)
    wireBody.disappearing_ttl_seconds = body.disappearing_ttl_seconds;

  const result = await apiClient.PATCH("/conversations/{id}/settings", {
    params: { path: { id: conversationId } },
    body: wireBody,
  });
  return unwrap(result);
}

/** GET /conversations/{id}/pinned — list pinned messages. */
export async function getPinnedMessages(conversationId: string) {
  const result = await apiClient.GET("/conversations/{id}/pinned", {
    params: { path: { id: conversationId } },
  });
  return unwrap(result);
}

/**
 * Media gallery for a conversation.
 *
 * FIX QA-D15 (post-QA-pass correction): the backend has no
 * `GET /conversations/{id}/media` endpoint (nothing under `/media` is
 * registered per-conversation in apps/conversations/urls.py -- media
 * attachments are only individually fetchable via `GET /media/{id}` once
 * you already know a specific media_id). There is currently no way to list
 * "all media shared in this conversation" from the backend at all. This is
 * left unimplemented (throws) rather than papered over with a fake
 * client-side aggregation, since there's no message-side index of "which
 * messages have media" to build one from efficiently without fetching and
 * scanning the entire message history. Documented as a known gap in
 * qa_report.md -- a real fix needs a backend endpoint.
 */
/* eslint-disable @typescript-eslint/no-unused-vars -- params document the intended real signature once a backend endpoint exists */
export async function getConversationMedia(
  conversationId: string,
  params?: { cursor?: string | null; limit?: number },
): Promise<never> {
  throw new Error(
    "Conversation media gallery is not implemented on the backend yet -- see qa_report.md.",
  );
}

/**
 * Full-text search within a conversation.
 *
 * FIX QA-D16 (post-QA-pass correction): the backend has no
 * `GET /conversations/{id}/search` endpoint at all. Left unimplemented
 * (throws) rather than faked -- a real implementation needs a backend
 * search index (or at minimum an ILIKE-based query endpoint), not a
 * client-side workaround. Documented as a known gap in qa_report.md.
 */
export async function searchInConversation(
  conversationId: string,
  query: string,
  cursor?: string | null,
): Promise<never> {
  throw new Error(
    "In-conversation search is not implemented on the backend yet -- see qa_report.md.",
  );
}
/* eslint-enable @typescript-eslint/no-unused-vars */
