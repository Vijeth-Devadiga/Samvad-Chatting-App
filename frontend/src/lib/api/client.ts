import createClient, { type Middleware } from "openapi-fetch";
import type { paths } from "@/types/api.gen";
import { env } from "@/lib/env";
import { useAuthStore } from "@/stores/authStore";
import { ApiError, type ApiErrorPayload } from "@/lib/api/errors";

/**
 * One in-flight refresh promise shared by every concurrent 401 so a burst of
 * simultaneous requests doesn't fire a burst of refresh calls (which would
 * trip the backend's refresh-token rotation/reuse detection).
 */
let refreshInFlight: Promise<boolean> | null = null;

async function silentRefresh(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const res = await fetch("/api/auth/bootstrap", {
          method: "POST",
          credentials: "include",
        });
        if (!res.ok) return false;
        // The bootstrap route returns { access_token, user } on success.
        const body = (await res.json()) as {
          access_token: string;
          user: ReturnType<typeof useAuthStore.getState>["user"];
        };
        if (!body.user) return false;
        useAuthStore.getState().setSession(body.access_token, body.user);
        return true;
      } catch {
        return false;
      } finally {
        refreshInFlight = null;
      }
    })();
  }
  return refreshInFlight;
}

const authMiddleware: Middleware = {
  async onRequest({ request }) {
    const token = useAuthStore.getState().accessToken;
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    return request;
  },
  async onResponse({ request, response }) {
    if (response.status !== 401) return response;

    // Never attempt silent refresh on the refresh/login endpoints themselves —
    // that would loop forever if the refresh cookie is genuinely invalid.
    if (request.url.includes("/auth/")) return response;

    const refreshed = await silentRefresh();
    if (!refreshed) {
      useAuthStore.getState().clearSession();
      return response;
    }

    const token = useAuthStore.getState().accessToken;
    const retryRequest = new Request(request, {
      headers: new Headers(request.headers),
    });
    if (token) retryRequest.headers.set("Authorization", `Bearer ${token}`);
    return fetch(retryRequest);
  },
};

/**
 * FIX QA-D39 (post-QA-pass correction, critical): `credentials: "include"`
 * was never passed to createClient() -- fetch's default credentials mode is
 * "same-origin", and this client's baseUrl (env.apiBaseUrl) points at the
 * backend's own origin, which is a *different* origin than the frontend in
 * every real deployment (different port in dev, typically a different
 * subdomain in production). Confirmed live via Playwright: immediately
 * after a fully successful registration -- whose response demonstrably
 * included a valid `Set-Cookie: samvad_refresh=...` header with correct
 * attributes -- the browser's cookie jar was completely empty for both the
 * frontend and backend origins. The browser was silently discarding the
 * cookie because the request that received it wasn't opted into
 * cross-origin credentials.
 *
 * Practical impact: the HttpOnly refresh cookie was *never* actually
 * stored, for any user, ever. This didn't block first use of the app
 * (the access token from the login/register response is still held
 * in-memory), but it meant every page reload, new tab, or browser restart
 * logged the user out completely -- the elaborate silent-refresh machinery
 * this codebase clearly intends to have (AuthBootstrap.tsx, the
 * /api/auth/bootstrap BFF route, silentRefresh() below) could never
 * actually work, because the cookie it depends on was never stored in the
 * first place.
 */
export const apiClient = createClient<paths>({
  baseUrl: env.apiBaseUrl,
  credentials: "include",
});
apiClient.use(authMiddleware);

/**
 * Unwraps an openapi-fetch result into `data`, throwing a typed `ApiError` on
 * failure. Use this in React Query `queryFn`/`mutationFn` so callers always
 * get either valid data or a thrown ApiError — never a silent `undefined`.
 */
export function unwrap<T>(result: {
  data?: T;
  error?: unknown;
  response: Response;
}): T {
  if (result.error !== undefined) {
    const payload = (result.error as { error?: ApiErrorPayload })?.error;
    if (payload) throw new ApiError(result.response.status, payload);
    throw new ApiError(result.response.status, {
      code: "ERR-UNKNOWN",
      message: "An unexpected error occurred.",
      request_id: "",
    });
  }
  if (result.data === undefined) {
    throw new ApiError(result.response.status, {
      code: "ERR-EMPTY-RESPONSE",
      message: "The server returned an empty response.",
      request_id: "",
    });
  }
  return result.data;
}
