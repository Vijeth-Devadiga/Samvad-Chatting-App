/**
 * signOut — canonical logout sequence.
 *
 * Must be called from every place that terminates the user's session:
 *   - Account settings "Sign out"
 *   - Sessions page "Sign out all"
 *   - AuthBootstrap when bootstrap returns 401
 *   - WebSocket `session_revoked` event
 *
 * FIX #12 — clearSession() never disconnected the WebSocket.
 * The previous pattern called clearSession() directly from each call site,
 * leaving the socket open with a stale token. This utility enforces the
 * correct teardown order:
 *   1. Disconnect the WebSocket (stops sending and receiving events).
 *   2. Call the optional API logout endpoint (best-effort, don't block on it).
 *   3. Clear in-memory auth state (clears token + user from Zustand).
 *   4. Clear the React Query cache (prevents stale data showing after re-login).
 */

import type { QueryClient } from "@tanstack/react-query";
import { socket } from "@/lib/socket";
import { useAuthStore } from "@/stores/authStore";
import { logout as apiLogout, logoutAll as apiLogoutAll } from "@/lib/api/auth";

export type LogoutScope = "current" | "all";

interface SignOutOptions {
  queryClient: QueryClient;
  scope?: LogoutScope;
  /** Called after cleanup, before redirect — use router.replace("/login"). */
  onComplete: () => void;
}

export async function signOut({
  queryClient,
  scope = "current",
  onComplete,
}: SignOutOptions): Promise<void> {
  // Step 1: kill the WebSocket immediately so no more events arrive.
  socket.disconnect();

  // Step 2: notify the backend (best-effort — never block the UI on this).
  try {
    if (scope === "all") {
      await apiLogoutAll();
    } else {
      await apiLogout();
    }
  } catch {
    // Ignore — even if the API call fails we must clear local state.
  }

  // Step 3: clear in-memory auth state (token + user).
  useAuthStore.getState().clearSession();

  // Step 4: wipe React Query cache so stale data from the previous user
  // never appears if another account logs in the same browser session.
  queryClient.clear();

  // Step 5: hand off to caller for navigation (keeps this utility framework-agnostic).
  onComplete();
}
