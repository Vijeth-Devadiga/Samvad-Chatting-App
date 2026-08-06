import { apiClient, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/types/api.gen";
import { env } from "@/lib/env";

type RegisterRequest = components["schemas"]["RegisterRequest"];
type LoginRequest = components["schemas"]["LoginRequest"];
type VerifyOtpRequest = components["schemas"]["VerifyOtpRequest"];

/** POST /auth/register — send OTP to phone number (new account). */
export async function register(body: RegisterRequest) {
  const result = await apiClient.POST("/auth/register", { body });
  return unwrap(result);
}

/**
 * TEMP DEV: POST /auth/register-direct — create account WITHOUT OTP.
 * Only works when DEV_SKIP_OTP=True on the backend (development only).
 */
export async function registerDirect(body: RegisterRequest) {
  const res = await fetch(`${env.apiBaseUrl}/auth/register-direct`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  if (!res.ok) {
    const payload = json?.error ?? {
      code: "ERR-UNKNOWN",
      message: json?.detail ?? "Registration failed.",
      request_id: "",
    };
    throw new ApiError(res.status, payload);
  }
  return json as {
    access_token: string;
    expires_in: number;
    token_type: string;
    user: components["schemas"]["UserProfile"];
  };
}

/** POST /auth/login — send OTP to phone number (existing account). */
export async function login(body: LoginRequest) {
  const result = await apiClient.POST("/auth/login", { body });
  return unwrap(result);
}

/** POST /auth/verify-otp — submit OTP, receive access token + user. */
export async function verifyOtp(body: VerifyOtpRequest) {
  const result = await apiClient.POST("/auth/verify-otp", { body });
  return unwrap(result);
}

/** POST /auth/token/refresh — exchange refresh cookie for a new access token. */
export async function refreshToken() {
  const result = await apiClient.POST("/auth/token/refresh", {});
  return unwrap(result);
}

/** POST /auth/logout — revoke current device session. */
export async function logout() {
  await apiClient.POST("/auth/logout", {});
}

/** POST /auth/logout-all — revoke all device sessions. */
export async function logoutAll() {
  await apiClient.POST("/auth/logout-all", {});
}

/** GET /auth/sessions — list active device sessions. */
export async function getSessions() {
  const result = await apiClient.GET("/auth/sessions");
  return unwrap(result);
}

/** DELETE /auth/sessions/{device_id} — revoke a specific session. */
export async function revokeSession(deviceId: string) {
  await apiClient.DELETE("/auth/sessions/{device_id}", {
    params: { path: { device_id: deviceId } },
  });
}
