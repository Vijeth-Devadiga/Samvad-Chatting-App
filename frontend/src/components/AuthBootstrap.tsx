"use client";

import { useEffect } from "react";
import { useRouter, usePathname } from "next/navigation";
import { useAuthStore } from "@/stores/authStore";
import { socket } from "@/lib/socket";
import { useQueryClient } from "@tanstack/react-query";
import { env } from "@/lib/env";

const AUTH_ROUTES = ["/login", "/verify", "/onboarding"];

/**
 * AuthBootstrap — mounts once at the root, runs on every page load.
 *
 * 1. Calls POST /api/auth/bootstrap (BFF) to exchange the HttpOnly refresh
 *    cookie for a fresh access token + user object.
 * 2. Stores the token in memory-only authStore (never localStorage).
 * 3. Resets and connects the WebSocket singleton.
 * 4. Redirects unauthenticated visitors away from protected routes.
 */
export function AuthBootstrap({ children }: { children: React.ReactNode }) {
  const { status, setStatus, setSession, clearSession, accessToken } =
    useAuthStore();
  const router = useRouter();
  const pathname = usePathname();
  const queryClient = useQueryClient();

  useEffect(() => {
    if (env.useMocks) {
      import("@/mocks/handlers").then(async () => {
        const { worker } = await import("@/mocks/browser");
        await worker.start({ onUnhandledRequest: "bypass", quiet: true });
        void bootstrap();
      });
    } else {
      void bootstrap();
    }

    async function bootstrap() {
      setStatus("loading");
      try {
        const res = await fetch("/api/auth/bootstrap", {
          method: "POST",
          credentials: "include",
        });
        if (res.ok) {
          const body = (await res.json()) as {
            access_token: string;
            user: Parameters<typeof setSession>[1];
          };
          if (!body.access_token) {
            clearSession();
            return;
          }
          setSession(body.access_token, body.user);
          // FIX #8: reset() clears the `destroyed` flag so connect() works
          // on every login — including after a previous logout in the same tab.
          socket.reset();
          socket.bind(queryClient);
          socket.connect(body.access_token);
        } else {
          clearSession();
        }
      } catch {
        clearSession();
      }
    }
    // Only run on mount — deps are intentionally omitted.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Reconnect socket when the access token is refreshed mid-session.
  useEffect(() => {
    if (accessToken) {
      socket.bind(queryClient);
    }
  }, [accessToken, queryClient]);

  // Route guard
  useEffect(() => {
    if (status === "loading" || status === "idle") return;
    const isAuthRoute = AUTH_ROUTES.some((r) => pathname.startsWith(r));
    const isJoinRoute = pathname.startsWith("/join/");

    if (status === "unauthenticated" && !isAuthRoute && !isJoinRoute) {
      router.replace("/login");
    }
    if (
      status === "authenticated" &&
      isAuthRoute &&
      pathname !== "/onboarding"
    ) {
      router.replace("/");
    }
  }, [status, pathname, router]);

  if (status === "idle" || status === "loading") {
    return (
      <div
        aria-busy="true"
        aria-label="Loading Samvad"
        className="flex min-h-screen items-center justify-center bg-bg-app"
      >
        <div className="text-2xl font-bold text-primary">Samvad</div>
      </div>
    );
  }

  return <>{children}</>;
}
