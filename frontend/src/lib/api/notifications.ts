import { apiClient, unwrap } from "@/lib/api/client";

/**
 * GET /notifications/ — list in-app notifications.
 * FIX QA-D1 (post-QA-pass correction): was calling "/notifications" (no
 * trailing slash) -- see src/lib/api/contacts.ts::getContacts for the full
 * explanation (same APPEND_SLASH root cause).
 */
export async function getNotifications(cursor?: string | null) {
  const result = await apiClient.GET("/notifications/", {
    params: { query: { ...(cursor ? { cursor } : {}) } },
  });
  return unwrap(result);
}

/** POST /notifications/read-all — mark all notifications read. */
export async function markAllNotificationsRead() {
  await apiClient.POST("/notifications/read-all", {});
}

/**
 * DELETE /notifications/{id} — delete a single notification.
 * The backend previously had no route here at all; added as part of this
 * fix pass (FIX QA-D6 on the backend side).
 */
export async function deleteNotification(id: string) {
  await apiClient.DELETE("/notifications/{id}", {
    params: { path: { id } },
  });
}

/**
 * Register a browser push subscription.
 *
 * FIX QA-D21 (post-QA-pass correction): `POST /notifications/push/subscribe`
 * has never existed on the backend, and there's no push-delivery provider
 * (VAPID/FCM/APNs) wired up server-side either -- this isn't a path typo,
 * it's an entire unimplemented feature. Rather than call a route that will
 * always 404, this now fails fast with a clear message. Building real push
 * delivery is out of scope for this QA pass (it needs actual provider
 * infrastructure, not just a new Django view) -- documented in
 * qa_report.md as a known gap for a dedicated follow-up.
 */
/* eslint-disable @typescript-eslint/no-unused-vars -- param documents the intended real signature once push delivery infrastructure exists */
export async function registerPushSubscription(
  subscription: PushSubscriptionJSON,
): Promise<never> {
  throw new Error(
    "Push notifications are not implemented on the backend yet -- see qa_report.md.",
  );
}
/* eslint-enable @typescript-eslint/no-unused-vars */

/**
 * Search users by name/username.
 *
 * FIX QA-D22 (post-QA-pass correction): was calling "GET /search" expecting
 * a unified cross-entity (users + messages + groups) search -- the backend
 * only implements user search, at "GET /search/users" (see
 * apps/accounts/search_urls.py). Renamed/repointed accordingly; searching
 * messages or groups from a single global search box is not implemented on
 * the backend and is documented as a known gap in qa_report.md.
 */
export async function searchUsers(query: string, params?: { limit?: number }) {
  const result = await apiClient.GET("/search/users", {
    params: {
      query: {
        q: query,
        ...(params?.limit ? { limit: params.limit } : {}),
      },
    },
  });
  return unwrap(result);
}
