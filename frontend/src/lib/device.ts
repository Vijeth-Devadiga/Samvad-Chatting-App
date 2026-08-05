/**
 * FIX QA-D34 (post-QA-pass correction, critical): the backend's
 * DeviceInfoSerializer has always required `stable_token` (a client-
 * generated UUID4, meant to identify the same physical device across
 * login sessions -- see apps/authentication/serializers.py and
 * services.py's `get_or_create_device`, which upserts on (user,
 * stable_token) and does `uuid.UUID(str(device_info["stable_token"]))`
 * unconditionally). The frontend's verify page has never generated or
 * sent this field at all -- confirmed live, in a real browser, via
 * Playwright: every `POST /auth/verify-otp` call failed with 400
 * regardless of whether the OTP digits were correct, because the request
 * body only ever contained `device_name` and `device_type`. This means
 * no user has ever been able to complete registration or login through
 * the actual web UI -- the single most severe defect found in this QA
 * pass, since it blocks every other feature transitively (nothing else
 * is reachable without a session).
 *
 * This generates a UUID4 once and persists it in localStorage (not
 * sessionStorage or in-memory) specifically because the backend's design
 * intent is for this token to survive across browser sessions and
 * identify "this browser" as the same device on a later visit -- using
 * sessionStorage or regenerating it per-login would defeat the device
 * upsert logic entirely (every login would silently create a new Device
 * row instead of recognizing a returning one).
 */
const STABLE_DEVICE_TOKEN_KEY = "samvad_stable_device_token";

export function getOrCreateStableDeviceToken(): string {
  if (typeof window === "undefined") {
    // SSR guard -- this should only ever be called client-side (the verify
    // page is a "use client" component), but fail loudly rather than
    // silently returning a fresh token per server render if misused.
    throw new Error(
      "getOrCreateStableDeviceToken() must only be called in the browser.",
    );
  }

  const existing = window.localStorage.getItem(STABLE_DEVICE_TOKEN_KEY);
  if (existing) return existing;

  const token = crypto.randomUUID();
  window.localStorage.setItem(STABLE_DEVICE_TOKEN_KEY, token);
  return token;
}
