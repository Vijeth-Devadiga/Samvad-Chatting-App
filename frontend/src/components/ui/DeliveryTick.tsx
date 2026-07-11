import { Check, CheckCheck, Clock, AlertCircle } from "lucide-react";
import { cn } from "@/lib/utils";

type DeliveryStatus = "pending" | "sent" | "delivered" | "read" | "failed";

interface DeliveryTickProps {
  status: DeliveryStatus;
  className?: string;
}

/**
 * Delivery status indicator.
 *
 * Uses BOTH distinct icons and colors so colorblind users can distinguish
 * states by shape alone (Frontend Spec §9 accessibility requirement).
 *
 * - pending  → Clock icon (gray)
 * - sent     → single Check (gray)
 * - delivered → double Check (gray)
 * - read     → double Check (accent/blue)
 * - failed   → AlertCircle (red)
 */
export function DeliveryTick({ status, className }: DeliveryTickProps) {
  const base = "h-4 w-4 shrink-0";

  switch (status) {
    case "pending":
      return (
        <Clock
          aria-label="Sending"
          className={cn(base, "text-text-secondary", className)}
        />
      );
    case "sent":
      return (
        <Check
          aria-label="Sent"
          className={cn(base, "text-text-secondary", className)}
        />
      );
    case "delivered":
      return (
        <CheckCheck
          aria-label="Delivered"
          className={cn(base, "text-text-secondary", className)}
        />
      );
    case "read":
      return (
        <CheckCheck
          aria-label="Read"
          className={cn(base, "text-tick-read", className)}
        />
      );
    case "failed":
      return (
        <AlertCircle
          aria-label="Failed to send"
          className={cn(base, "text-danger", className)}
        />
      );
  }
}
