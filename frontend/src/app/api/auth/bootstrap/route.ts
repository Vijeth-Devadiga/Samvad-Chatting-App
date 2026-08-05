import { NextRequest, NextResponse } from "next/server";

/**
 * Use the server-side env var (not NEXT_PUBLIC_) for the backend base URL so
 * it is never exposed to the client bundle. Falls back to the public var for
 * local development where only one variable is set.
 */
const API_BASE =
  process.env.API_BASE_URL ?? process.env.NEXT_PUBLIC_API_BASE_URL ?? "";

const REFRESH_ENDPOINT = `${API_BASE}/auth/token/refresh`;
const PROFILE_ENDPOINT = `${API_BASE}/users/me`;

/**
 * POST /api/auth/bootstrap
 *
 * BFF (Backend For Frontend) proxy for the token refresh endpoint.
 * Browsers call this on every page load to re-hydrate the in-memory access
 * token from the HttpOnly refresh cookie (which JS cannot read).
 *
 * Security properties:
 * - The refresh cookie is forwarded server-side; the client JS never sees it.
 * - The access token is returned to the browser but never persisted to storage.
 * - All outbound requests go to a known, environment-configured backend URL,
 *   preventing SSRF from user-supplied input.
 */
export async function POST(request: NextRequest) {
  // Forward ALL cookies from the browser to the backend so the HttpOnly
  // refresh_token cookie is included.
  const cookieHeader = request.headers.get("cookie") ?? "";

  let backendResponse: Response;
  try {
    backendResponse = await fetch(REFRESH_ENDPOINT, {
      method: "POST",
      headers: {
        // Only Content-Type and Cookie — do not forward arbitrary client headers.
        "Content-Type": "application/json",
        Cookie: cookieHeader,
      },
      // Disable automatic cookie jar on the server-side fetch so we control
      // exactly which cookies flow.
      credentials: "omit",
    });
  } catch {
    return NextResponse.json(
      { error: { code: "ERR-BFF-001", message: "Backend unreachable" } },
      { status: 503 },
    );
  }

  if (!backendResponse.ok) {
    const errorBody = await backendResponse.json().catch(() => ({}));
    return NextResponse.json(errorBody, { status: backendResponse.status });
  }

  const tokenData = (await backendResponse.json()) as {
    access_token: string;
    expires_in: number;
    token_type: string;
  };

  // Validate the token before using it to fetch the profile.
  if (!tokenData.access_token) {
    return NextResponse.json(
      {
        error: { code: "ERR-BFF-002", message: "Backend returned empty token" },
      },
      { status: 502 },
    );
  }

  // Fetch the user profile with the new access token so the client can
  // populate authStore.user in a single round-trip.
  let user: unknown = null;
  try {
    const profileResponse = await fetch(PROFILE_ENDPOINT, {
      headers: { Authorization: `Bearer ${tokenData.access_token}` },
    });
    if (profileResponse.ok) {
      user = await profileResponse.json();
    }
  } catch {
    // Profile fetch is best-effort; the client will re-fetch if user is null.
  }

  const response = NextResponse.json({ ...tokenData, user }, { status: 200 });

  /**
   * FIX #2 — Multiple Set-Cookie headers dropped.
   *
   * `headers.get("set-cookie")` joins all Set-Cookie values with ", " which
   * corrupts them (a comma is valid inside cookie values like expires dates).
   * `headers.getSetCookie()` (available in Node 18+ / WinterCG fetch) returns
   * each Set-Cookie header as a separate array element, which we then append
   * individually so the browser receives intact, separate cookie directives.
   */
  const setCookies = backendResponse.headers.getSetCookie?.() ?? [];
  for (const cookie of setCookies) {
    response.headers.append("Set-Cookie", cookie);
  }

  return response;
}
