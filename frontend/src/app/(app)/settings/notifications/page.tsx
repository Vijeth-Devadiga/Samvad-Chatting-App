"use client";

import { useState } from "react";
import { Switch } from "@/components/ui/Switch";
import { registerPushSubscription } from "@/lib/api/notifications";
import { toast } from "@/components/ui/Toast";

export default function NotificationsSettingsPage() {
  const [pushEnabled, setPushEnabled] = useState(false);
  const [loading, setLoading] = useState(false);

  async function handlePushToggle(enabled: boolean) {
    if (!("Notification" in window)) {
      toast.error("Your browser doesn't support push notifications.");
      return;
    }
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
      toast.error("Push notifications require a modern browser.");
      return;
    }

    setLoading(true);
    try {
      if (enabled) {
        const permission = await Notification.requestPermission();
        if (permission !== "granted") {
          toast.info(
            "Push notifications blocked. Please allow them in browser settings.",
          );
          setLoading(false);
          return;
        }
        const reg = await navigator.serviceWorker.ready;
        const sub = await reg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: process.env.NEXT_PUBLIC_VAPID_PUBLIC_KEY,
        });
        await registerPushSubscription(sub.toJSON() as PushSubscriptionJSON);
        setPushEnabled(true);
        toast.success("Push notifications enabled");
      } else {
        setPushEnabled(false);
        toast.info("Push notifications disabled");
      }
    } catch {
      toast.error("Failed to toggle notifications.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="max-w-xl space-y-6">
      <h2 className="text-xl font-semibold text-text-primary">Notifications</h2>

      <div className="rounded-panel bg-bg-panel p-4 space-y-4">
        <div className="flex items-center justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-text-primary">
              Push notifications
            </p>
            <p className="text-xs text-text-secondary">
              Receive notifications when you&apos;re not in the app.
            </p>
          </div>
          <Switch
            checked={pushEnabled}
            onCheckedChange={handlePushToggle}
            disabled={loading}
            label="Push notifications"
          />
        </div>
      </div>

      <p className="text-xs text-text-secondary">
        Per-conversation notification levels can be adjusted in each chat&apos;s
        options menu.
      </p>
    </div>
  );
}
