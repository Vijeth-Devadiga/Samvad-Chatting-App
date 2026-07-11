"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/stores/authStore";
import { signOut } from "@/lib/signOut";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { toast } from "@/components/ui/Toast";

export default function AccountSettingsPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { user } = useAuthStore();
  const [showLogoutConfirm, setShowLogoutConfirm] = useState(false);
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);

  /**
   * FIX #12 — use signOut() which tears down the socket before clearing
   * the session, rather than calling clearSession() directly.
   */
  const logoutMutation = useMutation({
    mutationFn: () =>
      signOut({
        queryClient,
        scope: "current",
        onComplete: () => {
          router.replace("/login");
          toast.success("Signed out");
        },
      }),
    onError: () => toast.error("Failed to sign out. Please try again."),
  });

  return (
    <div className="max-w-xl space-y-8">
      <h2 className="text-xl font-semibold text-text-primary">Account</h2>

      <div className="space-y-4 rounded-panel bg-bg-panel p-4">
        <InfoRow label="Phone number" value={user?.phone_number ?? "—"} />
        <InfoRow
          label="Username"
          value={user?.username ? `@${user.username}` : "Not set"}
        />
        <InfoRow
          label="Member since"
          value={
            user?.date_joined
              ? new Date(user.date_joined).getFullYear().toString()
              : "—"
          }
        />
      </div>

      <div className="space-y-3">
        <button
          type="button"
          onClick={() => setShowLogoutConfirm(true)}
          className="w-full rounded-panel border border-border py-2.5 text-sm font-medium text-text-primary hover:bg-bg-app"
        >
          Sign out
        </button>
        <button
          type="button"
          onClick={() => setShowDeleteConfirm(true)}
          className="w-full rounded-panel border border-danger py-2.5 text-sm font-medium text-danger hover:bg-danger/5"
        >
          Delete my account
        </button>
      </div>

      <ConfirmDialog
        open={showLogoutConfirm}
        onOpenChange={setShowLogoutConfirm}
        title="Sign out"
        description="You'll be signed out of this device. Your messages will remain."
        confirmLabel="Sign out"
        isLoading={logoutMutation.isPending}
        onConfirm={() => logoutMutation.mutate()}
      />

      <ConfirmDialog
        open={showDeleteConfirm}
        onOpenChange={setShowDeleteConfirm}
        title="Delete account"
        description="This will permanently delete your account and all your messages. This action cannot be undone."
        confirmLabel="Delete account"
        dangerous
        onConfirm={() => {
          // In production: call DELETE /users/me, then sign out.
          toast.info("Account deletion — contact support to proceed.");
          setShowDeleteConfirm(false);
        }}
      />
    </div>
  );
}

function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-xs text-text-secondary">{label}</p>
      <p className="mt-0.5 text-sm text-text-primary">{value}</p>
    </div>
  );
}
