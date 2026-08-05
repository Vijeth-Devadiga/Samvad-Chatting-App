"use client";

import { useRouter } from "next/navigation";
import { ArrowLeft, Phone, Video, Search, MoreVertical } from "lucide-react";
import type { components } from "@/types/api.gen";
import { Avatar } from "@/components/ui/Avatar";
import { formatLastSeen } from "@/lib/dateFormat";
import { usePresenceStore } from "@/stores/presenceStore";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuTrigger,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuDangerItem,
} from "@/components/ui/DropdownMenu";

type ConversationSummary = components["schemas"]["ConversationSummary"];

interface ChatHeaderProps {
  conversation: ConversationSummary;
  onSearchToggle: () => void;
  onViewMedia: () => void;
  onMuteToggle: () => void;
  onArchiveToggle: () => void;
  onClearHistory: () => void;
  onLeaveOrDelete: () => void;
}

export function ChatHeader({
  conversation: conv,
  onSearchToggle,
  onViewMedia,
  onMuteToggle,
  onArchiveToggle,
  onClearHistory,
  onLeaveOrDelete,
}: ChatHeaderProps) {
  const router = useRouter();
  const { onlineUsers, lastSeenByUser } = usePresenceStore();

  // For private chats, show online/last-seen status of the other user
  const otherId = conv.other_user?.id;
  const isOtherOnline = otherId ? onlineUsers.has(otherId) : false;
  const lastSeen = otherId ? (lastSeenByUser[otherId] ?? null) : null;

  function statusText(): string {
    if (conv.type === "group")
      return `${conv.group?.member_count ?? ""} members`.trim();
    if (isOtherOnline) return "Online";
    if (lastSeen) return formatLastSeen(lastSeen);
    return "";
  }

  return (
    <header className="flex items-center gap-3 border-b border-border bg-bg-panel px-4 py-2">
      {/* Back button (mobile / narrow viewports) */}
      <button
        type="button"
        aria-label="Back to conversations"
        onClick={() => router.push("/")}
        className="shrink-0 text-text-secondary hover:text-text-primary md:hidden"
      >
        <ArrowLeft className="h-5 w-5" />
      </button>

      {/* Avatar + name */}
      <button
        type="button"
        aria-label={`View ${conv.display_name} profile`}
        onClick={() =>
          router.push(
            conv.type === "group"
              ? `/group/${conv.id}/info`
              : `/contact/${conv.other_user?.id}`,
          )
        }
        className="flex flex-1 items-center gap-3 text-left"
      >
        <Avatar
          src={conv.avatar_thumb_url}
          name={conv.display_name}
          id={conv.id}
          size="sm"
          showOnlineDot={isOtherOnline}
        />
        <div className="min-w-0">
          <p className="truncate text-base font-semibold text-text-primary">
            {conv.display_name}
          </p>
          {statusText() && (
            <p
              className="truncate text-xs text-text-secondary"
              aria-live="polite"
            >
              {statusText()}
            </p>
          )}
        </div>
      </button>

      {/* Action buttons */}
      <div className="flex shrink-0 items-center gap-1">
        <button
          type="button"
          aria-label="Voice call"
          className="rounded p-2 text-text-secondary hover:text-text-primary"
        >
          <Phone className="h-5 w-5" />
        </button>
        <button
          type="button"
          aria-label="Video call"
          className="rounded p-2 text-text-secondary hover:text-text-primary"
        >
          <Video className="h-5 w-5" />
        </button>
        <button
          type="button"
          aria-label="Search in conversation"
          onClick={onSearchToggle}
          className="rounded p-2 text-text-secondary hover:text-text-primary"
        >
          <Search className="h-5 w-5" />
        </button>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              aria-label="More options"
              className="rounded p-2 text-text-secondary hover:text-text-primary"
            >
              <MoreVertical className="h-5 w-5" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem onClick={onViewMedia}>
              View media
            </DropdownMenuItem>
            <DropdownMenuItem onClick={onMuteToggle}>
              {conv.is_muted ? "Unmute notifications" : "Mute notifications"}
            </DropdownMenuItem>
            <DropdownMenuItem onClick={onArchiveToggle}>
              {conv.is_archived ? "Unarchive" : "Archive chat"}
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={onClearHistory}>
              Clear chat history
            </DropdownMenuItem>
            <DropdownMenuDangerItem onClick={onLeaveOrDelete}>
              {conv.type === "group" ? "Leave group" : "Delete conversation"}
            </DropdownMenuDangerItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  );
}
