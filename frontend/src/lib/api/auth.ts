import { apiClient, unwrap } from "@/lib/api/client";
import type { components } from "@/types/api.gen";

type RegisterRequest = components["schemas"]["RegisterRequest"];
type LoginRequest = components["schemas"]["LoginRequest"];
type VerifyOtpRequest = components["schemas"]["VerifyOtpRequest"];

/** POST /auth/register — send OTP to phone number (new account). */
export async function register(body: RegisterRequest) {
  const result = await apiClient.POST("/auth/register", { body });
  return unwrap(result);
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
