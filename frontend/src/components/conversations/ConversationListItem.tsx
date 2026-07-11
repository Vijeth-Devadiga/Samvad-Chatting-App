"use client";

import { useRouter } from "next/navigation";
import { BellOff, Pin } from "lucide-react";
import type { components } from "@/types/api.gen";
import { Avatar } from "@/components/ui/Avatar";
import { DeliveryTick } from "@/components/ui/DeliveryTick";
import { formatConversationTime } from "@/lib/dateFormat";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/stores/authStore";

type ConversationSummary = components["schemas"]["ConversationSummary"];
type DeliveryStatus = "pending" | "sent" | "delivered" | "read" | "failed";

interface ConversationListItemProps {
  conversation: ConversationSummary;
  isActive: boolean;
}

/**
 * A single row in the conversation list sidebar.
 * Implements the full field → UI mapping from Frontend Spec §4.1.
 */
export function ConversationListItem({
  conversation: conv,
  isActive,
}: ConversationListItemProps) {
  const router = useRouter();
  const { user } = useAuthStore();

  const hasUnread = conv.unread_count > 0;
  const isSentByMe =
    conv.last_message?.sender_id === user?.id;

  return (
    <button
      type="button"
      aria-current={isActive ? "page" : undefined}
      aria-label={`Conversation with ${conv.display_name}${hasUnread ? `, ${conv.unread_count} unread` : ""}`}
      onClick={() => router.push(`/chat/${conv.id}`)}
      className={cn(
        "flex w-full items-center gap-3 px-4 py-3 text-left",
        "transition-colors hover:bg-bg-app",
        isActive && "bg-bg-app",
      )}
    >
      {/* Avatar */}
      <Avatar
        src={conv.avatar_thumb_url}
        name={conv.display_name}
        id={conv.id}
        size="md"
      />

      {/* Text content */}
      <div className="min-w-0 flex-1">
        {/* Row 1: name + time */}
        <div className="flex items-center justify-between gap-2">
          <span
            className={cn(
              "truncate text-base text-text-primary",
              hasUnread && "font-semibold",
            )}
          >
            {conv.display_name}
          </span>
          <div className="flex shrink-0 items-center gap-1">
            {conv.is_muted && (
              <BellOff
                aria-label="Muted"
                className="h-3.5 w-3.5 text-text-secondary"
              />
            )}
            {conv.last_message?.created_at && (
              <time
                dateTime={conv.last_message.created_at}
                className="text-xs text-text-secondary"
              >
                {formatConversationTime(conv.last_message.created_at)}
              </time>
            )}
          </div>
        </div>

        {/* Row 2: last message preview + unread badge */}
        <div className="flex items-center justify-between gap-2 mt-0.5">
          <div className="flex min-w-0 items-center gap-1">
            {/* Delivery tick (only for messages sent by me) */}
            {isSentByMe && conv.last_message?.delivery_status && (
              <DeliveryTick
                status={conv.last_message.delivery_status as DeliveryStatus}
                className="shrink-0"
              />
            )}
            {conv.is_pinned && !hasUnread && (
              <Pin
                aria-label="Pinned conversation"
                className="h-3.5 w-3.5 shrink-0 text-text-secondary"
              />
            )}
            <span
              className={cn(
                "truncate text-sm",
                hasUnread
                  ? "font-semibold text-text-primary"
                  : "text-text-secondary",
              )}
            >
              {conv.last_message?.preview_text ?? ""}
            </span>
          </div>

          {/* Unread badge */}
          {hasUnread && (
            <span
              aria-label={`${conv.unread_count} unread messages`}
              className="ml-1 shrink-0 rounded-full bg-primary px-1.5 py-0.5 text-xs font-semibold text-text-on-primary"
            >
              {conv.unread_count > 99 ? "99+" : conv.unread_count}
            </span>
          )}
        </div>
      </div>
    </button>
  );
}
