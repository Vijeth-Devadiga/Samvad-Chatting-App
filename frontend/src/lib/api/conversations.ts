import { apiClient, unwrap } from "@/lib/api/client";
import { env } from "@/lib/env";
import { useAuthStore } from "@/stores/authStore";
import type { components } from "@/types/api.gen";

type SendMessageRequest = components["schemas"]["SendMessageRequest"];

/** GET /conversations — list all conversation summaries. */
export async function getConversations(params?: {
  cursor?: string | null;
  limit?: number;
  filter?: "active" | "archived" | "all";
}) {
  const result = await apiClient.GET("/conversations", {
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
 * POST /conversations — initiate or resolve a private conversation.
 * NOTE: The OpenAPI spec lists /conversations as GET-only; this endpoint is
 * called via raw fetch per Implementation Notes in SRS §8.1.
 */
export async function createOrResolveConversation(recipientId: string) {
  const token = useAuthStore.getState().accessToken;
  const res = await fetch(`${env.apiBaseUrl}/conversations`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ recipient_id: recipientId }),
  });
  if (!res.ok) throw new Error(`Failed to start conversation: ${res.status}`);
  return res.json() as Promise<components["schemas"]["ConversationSummary"]>;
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

/** POST /conversations/{id}/messages — send a message. */
export async function sendMessage(
  conversationId: string,
  body: SendMessageRequest,
) {
  const result = await apiClient.POST("/conversations/{id}/messages", {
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

/** POST /conversations/{id}/messages/{msg_id}/react — add/replace a reaction. */
export async function reactToMessage(
  conversationId: string,
  messageId: string,
  emoji: string,
) {
  const result = await apiClient.POST(
    "/conversations/{id}/messages/{msg_id}/react",
    {
      params: { path: { id: conversationId, msg_id: messageId } },
      body: { emoji },
    },
  );
  return unwrap(result);
}

/** DELETE /conversations/{id}/messages/{msg_id}/react — remove own reaction. */
export async function removeReaction(conversationId: string, messageId: string) {
  await apiClient.DELETE("/conversations/{id}/messages/{msg_id}/react", {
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

/** POST /conversations/{id}/messages/{msg_id}/forward — forward to up to 5 conversations. */
export async function forwardMessage(
  conversationId: string,
  messageId: string,
  targetConversationIds: string[],
) {
  await apiClient.POST("/conversations/{id}/messages/{msg_id}/forward", {
    params: { path: { id: conversationId, msg_id: messageId } },
    body: { target_conversation_ids: targetConversationIds },
  });
}

/** POST /conversations/{id}/read — mark messages as read up to given message. */
export async function markRead(conversationId: string, lastMessageId: string) {
  await apiClient.POST("/conversations/{id}/read", {
    params: { path: { id: conversationId } },
    body: { last_read_message_id: lastMessageId },
  });
}

/** PATCH /conversations/{id}/membership — mute / archive / pin / notification level. */
export async function updateMembership(
  conversationId: string,
  body: components["schemas"]["UpdateMembershipRequest"],
) {
  const result = await apiClient.PATCH("/conversations/{id}/membership", {
    params: { path: { id: conversationId } },
    body,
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

/** GET /conversations/{id}/media — media gallery. */
export async function getConversationMedia(
  conversationId: string,
  params?: { cursor?: string | null; limit?: number },
) {
  const result = await apiClient.GET("/conversations/{id}/media", {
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

/** GET /conversations/{id}/search — full-text search within a conversation. */
export async function searchInConversation(
  conversationId: string,
  query: string,
  cursor?: string | null,
) {
  const result = await apiClient.GET("/conversations/{id}/search", {
    params: {
      path: { id: conversationId },
      query: {
        q: query,
        ...(cursor ? { cursor } : {}),
      },
    },
  });
  return unwrap(result);
}
