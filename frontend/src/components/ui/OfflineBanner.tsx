"use client";

import { useEffect, useState } from "react";
import { WifiOff, RefreshCw } from "lucide-react";
import { useUiStore } from "@/stores/uiStore";
import { useAuthStore } from "@/stores/authStore";
import { socket } from "@/lib/socket";
import { cn } from "@/lib/utils";

/**
 * Non-blocking persistent banner (Frontend Spec §8.3) shown when:
 * - `navigator.onLine === false`, OR
 * - WebSocket has been reconnecting/disconnected/failed for >5 seconds.
 */
export function OfflineBanner() {
  const connectionState = useUiStore((s) => s.connectionState);
  const [browserOffline, setBrowserOffline] = useState(false);
  const [showReconnecting, setShowReconnecting] = useState(false);

  useEffect(() => {
    const onOffline = () => setBrowserOffline(true);
    const onOnline = () => setBrowserOffline(false);
    window.addEventListener("offline", onOffline);
    window.addEventListener("online", onOnline);
    setBrowserOffline(!navigator.onLine);
    return () => {
      window.removeEventListener("offline", onOffline);
      window.removeEventListener("online", onOnline);
    };
  }, []);

  // Surface reconnecting state only after >5 s to avoid flicker on transient drops
  useEffect(() => {
    if (
      connectionState === "reconnecting" ||
      connectionState === "disconnected"
    ) {
      const timer = setTimeout(() => setShowReconnecting(true), 5_000);
      return () => clearTimeout(timer);
    } else {
      setShowReconnecting(false);
    }
  }, [connectionState]);

  const isVisible =
    browserOffline || showReconnecting || connectionState === "failed";

  if (!isVisible) return null;

  const isFailed = connectionState === "failed";

  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "flex items-center justify-between gap-2 px-4 py-2 text-sm text-white",
        isFailed ? "bg-danger" : "bg-warning",
      )}
    >
      <div className="flex items-center gap-2">
        <WifiOff className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span>
          {browserOffline
            ? "You're offline — messages will send when you're back online."
            : isFailed
              ? "Connection lost. Please check your internet connection."
              : "Reconnecting…"}
        </span>
      </div>
      {isFailed && <ManualRetryButton />}
    </div>
  );
}

/**
 * FIX #4 — Stale access token in manual retry.
 *
 * Previously used `useAuthStore.getState()` at render time (non-reactive),
 * which captures the token once and never updates if the token is refreshed
 * while the banner is visible. Now uses the Zustand hook for reactivity.
 */
function ManualRetryButton() {
  // Reactive subscription — re-renders when the token changes.
  const accessToken = useAuthStore((s) => s.accessToken);

  return (
    <button
      type="button"
      aria-label="Retry connection"
      disabled={!accessToken}
      onClick={() => {
        if (!accessToken) return;
        useUiStore.getState().setConnectionState("reconnecting");
        socket.reset();
        socket.connect(accessToken);
      }}
      className="flex items-center gap-1 underline disabled:opacity-50"
    >
      <RefreshCw className="h-3.5 w-3.5" />
      Retry
    </button>
  );
}
