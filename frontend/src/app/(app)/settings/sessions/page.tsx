"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Monitor, Smartphone, Tablet, Trash2, LogOut } from "lucide-react";
import { getSessions, revokeSession } from "@/lib/api/auth";
import { signOut } from "@/lib/signOut";
import { useRouter } from "next/navigation";
import { format } from "date-fns";
import { toast } from "@/components/ui/Toast";
import { ConfirmDialog } from "@/components/ui/Dialog";

export default function SessionsSettingsPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [showLogoutAllConfirm, setShowLogoutAllConfirm] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ["sessions"],
    queryFn: getSessions,
  });

  const revokeMutation = useMutation({
    mutationFn: (deviceId: string) => revokeSession(deviceId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["sessions"] });
      toast.success("Session revoked");
    },
    onError: () => toast.error("Failed to revoke session"),
  });

  /**
   * FIX #12 — use signOut() with scope "all" so the socket is torn down and
   * the React Query cache is cleared before redirecting to /login.
   */
  const logoutAllMutation = useMutation({
    mutationFn: () =>
      signOut({
        queryClient,
        scope: "all",
        onComplete: () => {
          router.replace("/login");
          toast.success("Signed out of all devices");
        },
      }),
    onError: () => toast.error("Failed to sign out of all devices"),
  });

  function deviceIcon(type: string) {
    if (type === "mobile")
      return <Smartphone className="h-5 w-5 text-text-secondary" />;
    if (type === "tablet")
      return <Tablet className="h-5 w-5 text-text-secondary" />;
    return <Monitor className="h-5 w-5 text-text-secondary" />;
  }

  const sessions = data?.sessions ?? [];

  return (
    <div className="max-w-xl space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-semibold text-text-primary">
          Linked Devices
        </h2>
        <button
          type="button"
          onClick={() => setShowLogoutAllConfirm(true)}
          className="flex items-center gap-1.5 text-sm text-danger hover:underline"
        >
          <LogOut className="h-4 w-4" />
          Sign out all
        </button>
      </div>

      {isLoading ? (
        <p className="text-sm text-text-secondary">Loading sessions…</p>
      ) : (
        <ul className="space-y-3" aria-label="Active sessions">
          {sessions.map((session) => (
            <li
              key={session.id}
              className="flex items-center gap-3 rounded-panel bg-bg-panel p-4"
            >
              {deviceIcon(session.device_type ?? "web")}
              <div className="flex-1">
                <div className="flex items-center gap-2">
                  <p className="text-sm font-medium text-text-primary">
                    {session.device_name}
                  </p>
                  {session.is_current && (
                    <span className="rounded-full bg-success/10 px-2 py-0.5 text-xs font-medium text-success">
                      This device
                    </span>
                  )}
                </div>
                <p className="text-xs text-text-secondary">
                  {session.ip_country ? `${session.ip_country} · ` : ""}
                  {session.last_seen
                    ? `Active ${format(new Date(session.last_seen), "d MMM yyyy, HH:mm")}`
                    : "Unknown last activity"}
                </p>
              </div>
              {!session.is_current && (
                <button
                  type="button"
                  aria-label={`Revoke ${session.device_name}`}
                  disabled={revokeMutation.isPending}
                  onClick={() => revokeMutation.mutate(session.id)}
                  className="text-danger hover:opacity-70 disabled:opacity-40"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              )}
            </li>
          ))}
          {sessions.length === 0 && (
            <p className="text-sm text-text-secondary">
              No active sessions found.
            </p>
          )}
        </ul>
      )}

      <ConfirmDialog
        open={showLogoutAllConfirm}
        onOpenChange={setShowLogoutAllConfirm}
        title="Sign out of all devices"
        description="You will be signed out on all devices including this one. You'll need to log in again."
        confirmLabel="Sign out all"
        dangerous
        isLoading={logoutAllMutation.isPending}
        onConfirm={() => logoutAllMutation.mutate()}
      />
    </div>
  );
}
