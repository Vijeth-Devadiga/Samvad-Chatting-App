import { apiClient, unwrap } from "@/lib/api/client";

/** GET /notifications — list in-app notifications. */
export async function getNotifications(cursor?: string | null) {
  const result = await apiClient.GET("/notifications", {
    params: { query: { ...(cursor ? { cursor } : {}) } },
  });
  return unwrap(result);
}

/** POST /notifications/read-all — mark all notifications read. */
export async function markAllNotificationsRead() {
  await apiClient.POST("/notifications/read-all", {});
}

/** DELETE /notifications/{id} — delete a single notification. */
export async function deleteNotification(id: string) {
  await apiClient.DELETE("/notifications/{id}", {
    params: { path: { id } },
  });
}

/** POST /notifications/push/subscribe — register browser push subscription. */
export async function registerPushSubscription(subscription: PushSubscriptionJSON) {
  const keys = subscription.keys as Record<string, string> | undefined;
  await apiClient.POST("/notifications/push/subscribe", {
    body: {
      platform: "web_push" as const,
      // `token` is required by schema; for web_push we use the endpoint as the token
      token: subscription.endpoint ?? "",
      endpoint: subscription.endpoint ?? null,
      keys: keys
        ? { p256dh: keys["p256dh"], auth: keys["auth"] }
        : null,
    },
  });
}

/** GET /search — global cross-entity search. */
export async function globalSearch(
  query: string,
  params?: { cursor?: string | null; limit?: number },
) {
  const result = await apiClient.GET("/search", {
    params: {
      query: {
        q: query,
        ...(params?.cursor ? { cursor: params.cursor } : {}),
        ...(params?.limit ? { limit: params.limit } : {}),
      },
    },
  });
  return unwrap(result);
}
