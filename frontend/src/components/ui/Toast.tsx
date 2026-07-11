"use client";

import { Toaster, toast as _toast } from "sonner";
import { useUiStore } from "@/stores/uiStore";

/** Drop-in for the root layout — renders the Sonner toast container. */
export function ToastProvider() {
  const theme = useUiStore((s) => s.theme);
  return (
    <Toaster
      position="top-center"
      richColors
      closeButton
      theme={theme === "system" ? undefined : theme}
    />
  );
}

/** Namespaced toast helpers so call-sites don't import sonner directly. */
export const toast = {
  success: (msg: string) => _toast.success(msg),
  error: (msg: string) => _toast.error(msg),
  info: (msg: string) => _toast.info(msg),
  warning: (msg: string) => _toast.warning(msg),
  loading: (msg: string) => _toast.loading(msg),
  dismiss: _toast.dismiss,
};
