import { env } from "@/lib/env";
import { useAuthStore } from "@/stores/authStore";
import type { components } from "@/types/api.gen";
import { ApiError, type ApiErrorPayload } from "@/lib/api/errors";

type UserProfile = components["schemas"]["UserProfile"];
type UpdateProfileRequest = components["schemas"]["UpdateProfileRequest"];
type PrivacySettings = components["schemas"]["PrivacySettings"];

/**
 * Authenticated raw fetch helper for endpoints not covered by the typed
 * openapi-fetch client (i.e., paths missing from the OpenAPI spec).
 *
 * Fixes applied vs. the original implementation:
 *   FIX #3a — Content-Type is only set when a body is present (GET/DELETE
 *              requests must NOT send Content-Type: application/json because
 *              some servers reject a body-less request that declares a content
 *              type, and it wastes bytes on every read request).
 *   FIX #3b — 401 responses trigger one silent-refresh attempt (same
 *              behaviour as the openapi-fetch middleware) so access-token
 *              expiry doesn't silently fail on the profile/privacy pages.
 *   FIX #3c — Validates that the stored access token is non-empty before use.
 */
async function authedFetch(
  path: string,
  method: string,
  body?: unknown,
  isRetry = false,
): Promise<Response> {
  const token = useAuthStore.getState().accessToken;

  const headers: HeadersInit = {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    // FIX #3a: only set Content-Type when there is a body to describe.
    ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
  };

  const res = await fetch(`${env.apiBaseUrl}${path}`, {
    method,
    headers,
    credentials: "include", // FIX QA-D39: see src/lib/api/client.ts for the full explanation.
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  });

  // FIX #3b: transparent silent-refresh on 401, exactly once.
  if (res.status === 401 && !isRetry) {
    const refreshed = await silentRefresh();
    if (refreshed) {
      // Recurse with isRetry=true so we never loop.
      return authedFetch(path, method, body, true);
    }
    // Refresh failed — clear session so the route guard redirects to login.
    useAuthStore.getState().clearSession();
  }

  if (!res.ok) {
    const payload = await res.json().catch((): ApiErrorPayload => ({
      code: "ERR-UNKNOWN",
      message: "An unexpected error occurred.",
      request_id: "",
    }));
    throw new ApiError(res.status, payload as ApiErrorPayload);
  }

  return res;
}

/**
 * Shared silent-refresh logic — calls the BFF bootstrap route and stores the
 * new access token in authStore if successful.
 */
async function silentRefresh(): Promise<boolean> {
  try {
    const res = await fetch("/api/auth/bootstrap", {
      method: "POST",
      credentials: "include",
    });
    if (!res.ok) return false;
    const body = (await res.json()) as {
      access_token: string;
      user: UserProfile | null;
    };
    // FIX #3c: validate the token is a non-empty string before storing.
    if (!body.access_token) return false;
    if (body.user) {
      useAuthStore.getState().setSession(body.access_token, body.user);
    } else {
      // Profile unavailable — store token only, UI will refetch profile.
      useAuthStore
        .getState()
        .setSession(body.access_token, useAuthStore.getState().user!);
    }
    return true;
  } catch {
    return false;
  }
}

/** GET /users/me — get the authenticated user's own profile. */
export async function getMyProfile(): Promise<UserProfile> {
  const res = await authedFetch("/users/me", "GET");
  return res.json() as Promise<UserProfile>;
}

/** PATCH /users/me — update own profile (name, username, about). */
export async function updateMyProfile(
  patch: UpdateProfileRequest,
): Promise<UserProfile> {
  const res = await authedFetch("/users/me", "PATCH", patch);
  return res.json() as Promise<UserProfile>;
}

/** GET /users/me/privacy — get privacy settings. */
export async function getMyPrivacySettings(): Promise<PrivacySettings> {
  const res = await authedFetch("/users/me/privacy", "GET");
  return res.json() as Promise<PrivacySettings>;
}

/** PATCH /users/me/privacy — update privacy settings. */
export async function updateMyPrivacySettings(
  patch: Partial<PrivacySettings>,
): Promise<PrivacySettings> {
  const res = await authedFetch("/users/me/privacy", "PATCH", patch);
  return res.json() as Promise<PrivacySettings>;
}

/** GET /users/{id} — get a user's public profile. */
export async function getUserProfile(userId: string): Promise<UserProfile> {
  const res = await authedFetch(`/users/${userId}`, "GET");
  return res.json() as Promise<UserProfile>;
}
