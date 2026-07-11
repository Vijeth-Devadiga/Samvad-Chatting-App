import { apiClient, unwrap } from "@/lib/api/client";

/** GET /contacts — list all contacts. */
export async function getContacts(cursor?: string | null) {
  const result = await apiClient.GET("/contacts", {
    params: { query: { ...(cursor ? { cursor } : {}) } },
  });
  return unwrap(result);
}

/** PATCH /contacts/{contact_user_id} — update nickname. */
export async function updateContactNickname(
  contactUserId: string,
  nickname: string | null,
) {
  const result = await apiClient.PATCH("/contacts/{contact_user_id}", {
    params: { path: { contact_user_id: contactUserId } },
    body: { nickname },
  });
  return unwrap(result);
}

/** DELETE /contacts/{contact_user_id} — remove contact. */
export async function removeContact(contactUserId: string) {
  await apiClient.DELETE("/contacts/{contact_user_id}", {
    params: { path: { contact_user_id: contactUserId } },
  });
}

/**
 * POST /contacts/discover — find a user by phone or username (anti-enumeration).
 * Returns UserProfile directly on 200.
 */
export async function discoverContact(
  phoneOrUsername: string,
): Promise<{ data: import("@/types/api.gen").components["schemas"]["UserProfile"] | null; notFound: boolean }> {
  const body =
    phoneOrUsername.startsWith("+")
      ? { phone_number: phoneOrUsername }
      : { username: phoneOrUsername };

  const result = await apiClient.POST("/contacts/discover", { body });
  if (result.response.status === 404) return { data: null, notFound: true };
  const data = unwrap(result);
  return { data, notFound: false };
}

/** GET /contacts/blocked — list blocked users. */
export async function getBlockedUsers() {
  const result = await apiClient.GET("/contacts/blocked");
  return unwrap(result);
}

/** POST /contacts/block — block a user. */
export async function blockUser(userId: string) {
  await apiClient.POST("/contacts/block", { body: { user_id: userId } });
}

/** DELETE /contacts/block/{user_id} — unblock a user. */
export async function unblockUser(userId: string) {
  await apiClient.DELETE("/contacts/block/{user_id}", {
    params: { path: { user_id: userId } },
  });
}

/** POST /reports — report content. */
export async function reportContent(body: {
  content_type: "message" | "profile" | "group";
  content_id: string;
  reason: "spam" | "harassment" | "hate_speech" | "nsfw" | "misinformation" | "other";
  description?: string | null;
  also_block: boolean;
}) {
  await apiClient.POST("/reports", { body });
}
