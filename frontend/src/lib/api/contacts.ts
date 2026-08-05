import { apiClient, unwrap } from "@/lib/api/client";
import { getUserProfile } from "@/lib/api/users";

/**
 * GET /contacts — list all contacts.
 *
 * FIX QA-D1 (post-QA-pass correction): was calling "/contacts" (no trailing
 * slash). The backend's list/create routes for this resource are only
 * registered at "/contacts/" (trailing slash) -- historically this still
 * *worked* for GET because Django's APPEND_SLASH auto-redirected it, but
 * that redirect path was intentionally removed as part of an earlier
 * security fix (closing a debug-page-leak triggered by the same mechanism
 * for POST/PATCH/DELETE requests -- see config/settings/base.py). Once that
 * redirect stopped happening, this call started 404ing outright. Calling
 * the exact registered path is the correct fix on both counts.
 */
export async function getContacts(cursor?: string | null) {
  const result = await apiClient.GET("/contacts/", {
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
 * Find a user by phone or username, to add as a contact / start a chat.
 *
 * FIX QA-D7 (post-QA-pass correction): this previously called
 * `POST /contacts/discover` expecting a single-lookup-by-raw-phone-or-username
 * response -- that endpoint has never existed on the backend (only
 * `POST /contacts/discover/bulk`, a privacy-preserving *hashed*-phone-number
 * batch-matching endpoint with a completely different request/response
 * shape, does). Rather than build a new backend endpoint that re-exposes
 * raw phone-number lookup (a materially different privacy posture than the
 * hashed bulk-match design the rest of contact discovery deliberately
 * uses), this adapts the single lookup onto the endpoint that actually
 * exists: hash the candidate phone number client-side exactly like the
 * bulk contact-import flow does, and reuse the same bulk endpoint with a
 * single-item batch. Username-based lookup has no backend equivalent at
 * all and is not addressed by this fix -- see qa_report.md for the
 * decision to document that as a known gap rather than build a new
 * backend feature for it in this pass.
 */
export async function discoverContact(phoneOrUsername: string): Promise<{
  data: import("@/types/api.gen").components["schemas"]["UserProfile"] | null;
  notFound: boolean;
}> {
  if (!phoneOrUsername.startsWith("+")) {
    // Username-based single lookup has no backend equivalent (see note
    // above) -- fail closed rather than silently hitting a 404 the caller
    // can't distinguish from "not found".
    return { data: null, notFound: true };
  }

  const encoder = new TextEncoder();
  const data = encoder.encode(phoneOrUsername);
  const hashBuffer = await crypto.subtle.digest("SHA-256", data);
  const hashArray = Array.from(new Uint8Array(hashBuffer));
  const hashedPhone = hashArray
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");

  const result = await apiClient.POST("/contacts/discover/bulk", {
    body: { hashed_phone_numbers: [hashedPhone] },
  });
  const unwrapped = unwrap(result);
  const match = unwrapped.matches?.[0];
  if (!match) return { data: null, notFound: true };

  // The bulk endpoint intentionally returns only {user_id, full_name} (a
  // privacy-preserving minimal shape) rather than a full UserProfile.
  // Fetch the full profile the normal way now that we have a concrete id,
  // reusing the existing raw-fetch client in users.ts (there is no typed
  // apiClient entry for GET /users/{id} to call directly).
  try {
    const profile = await getUserProfile(match.user_id);
    return { data: profile, notFound: false };
  } catch {
    return { data: null, notFound: true };
  }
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

/**
 * POST /contacts/report — report content (message, profile, or group).
 *
 * FIX QA-D8 (post-QA-pass correction): this previously called `POST /reports`
 * (no such path -- the real backend route, apps/contacts/urls.py, is
 * `/contacts/report`). The request body shape (`content_type`, `content_id`,
 * `reason`, `description`) already matched the backend's `ReportView.post`
 * exactly -- this was a pure path mismatch, not a body/feature mismatch.
 * `also_block` has no backend-side handling (ReportView doesn't block
 * anyone itself), so it's honored client-side by calling blockUser()
 * separately, matching the backend's actual two-step design.
 */
export async function reportContent(body: {
  content_type: "message" | "profile" | "group";
  content_id: string;
  reason:
    "spam" | "harassment" | "hate_speech" | "nsfw" | "misinformation" | "other";
  description?: string | null;
  also_block: boolean;
}) {
  const { also_block, ...reportBody } = body;
  await apiClient.POST("/contacts/report", { body: reportBody });
  if (also_block && body.content_type === "profile") {
    await blockUser(body.content_id);
  }
}
