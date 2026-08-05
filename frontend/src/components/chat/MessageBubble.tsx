"use client";

import { useState } from "react";
import {
  MoreVertical,
  Reply,
  Pencil,
  Trash2,
  Forward,
  Pin,
  Smile,
} from "lucide-react";
import type { components } from "@/types/api.gen";
import { Avatar } from "@/components/ui/Avatar";
import { DeliveryTick } from "@/components/ui/DeliveryTick";
import { messageHtml } from "@/lib/parseMessage";
import { formatMessageTime } from "@/lib/dateFormat";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/stores/authStore";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuTrigger,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuDangerItem,
} from "@/components/ui/DropdownMenu";

type Message = components["schemas"]["Message"];
type MediaAttachment = components["schemas"]["MediaAttachment"];
type DeliveryStatus = "pending" | "sent" | "delivered" | "read" | "failed";

/**
 * Derive media_type from mime_type since the schema stores mime_type not a
 * separate type enum on MediaAttachment.
 */
function getMediaKind(
  media: MediaAttachment,
): "image" | "video" | "audio" | "document" | "sticker" {
  const mime = media.mime_type ?? "";
  if (mime.startsWith("image/")) return "image";
  if (mime.startsWith("video/")) return "video";
  if (mime.startsWith("audio/")) return "audio";
  return "document";
}

interface MessageBubbleProps {
  message: Message;
  showSenderInfo: boolean;
  isGroup: boolean;
  onReply: (message: Message) => void;
  onEdit: (message: Message) => void;
  onDelete: (message: Message) => void;
  onReact: (message: Message) => void;
  onForward: (message: Message) => void;
  onPin: (message: Message) => void;
}

export function MessageBubble({
  message,
  showSenderInfo,
  isGroup,
  onReply,
  onEdit,
  onDelete,
  onReact,
  onForward,
  onPin,
}: MessageBubbleProps) {
  const { user } = useAuthStore();
  const [menuOpen, setMenuOpen] = useState(false);

  const isOwn = message.sender.id === user?.id;

  if (message.type === "system") {
    return (
      <div className="flex justify-center py-1">
        <span className="rounded-full bg-bg-panel px-3 py-1 text-xs text-text-secondary shadow-sm">
          {message.content}
        </span>
      </div>
    );
  }

  if (message.is_deleted) {
    return (
      <div
        className={cn("flex gap-2 px-4 py-0.5", isOwn && "flex-row-reverse")}
      >
        {!isOwn && showSenderInfo && (
          <Avatar
            src={message.sender.avatar_thumb_url}
            name={message.sender.full_name}
            id={message.sender.id}
            size="xs"
            className="mt-1 opacity-50"
          />
        )}
        {!isOwn && !showSenderInfo && <div className="w-6" />}
        <div
          className={cn(
            "max-w-[70%] rounded-bubble px-3 py-2 text-sm italic text-text-secondary",
            isOwn
              ? "rounded-tr-none bg-bubble-sent"
              : "rounded-tl-none bg-bubble-received",
          )}
        >
          🚫 This message was deleted
        </div>
      </div>
    );
  }

  return (
    <div
      className={cn(
        "group flex gap-2 px-4 py-0.5",
        isOwn && "flex-row-reverse",
      )}
    >
      {!isOwn &&
        isGroup &&
        (showSenderInfo ? (
          <Avatar
            src={message.sender.avatar_thumb_url}
            name={message.sender.full_name}
            id={message.sender.id}
            size="xs"
            className="mt-1 shrink-0"
          />
        ) : (
          <div className="w-6 shrink-0" />
        ))}

      <div
        className={cn(
          "flex max-w-[70%] flex-col gap-0.5",
          isOwn && "items-end",
        )}
      >
        {!isOwn && isGroup && showSenderInfo && (
          <span className="ml-1 text-xs font-semibold text-accent">
            {message.sender.full_name}
          </span>
        )}

        {/* Reply-to quote — uses ReplyToPreview fields from spec */}
        {message.reply_to && (
          <div className="mb-1 max-w-full rounded border-l-4 border-primary bg-black/5 px-2 py-1">
            <p className="text-xs font-semibold text-primary">
              {message.reply_to.sender_name ?? ""}
            </p>
            <p className="truncate text-xs text-text-secondary">
              {message.reply_to.content_preview ?? ""}
            </p>
          </div>
        )}

        <div
          className={cn(
            "relative rounded-bubble px-3 py-2 shadow-sm",
            isOwn
              ? "rounded-tr-none bg-bubble-sent"
              : "rounded-tl-none bg-bubble-received",
          )}
        >
          {message.content && message.type === "text" && (
            <p
              // Safe: DOMPurify-sanitized via parseMessageContent
              // eslint-disable-next-line react/no-danger
              dangerouslySetInnerHTML={messageHtml(message.content)}
              className="break-words text-sm text-text-primary [&_a]:text-accent [&_a]:underline [&_code]:rounded [&_code]:bg-black/10 [&_code]:px-1 [&_code]:font-mono [&_code]:text-xs"
            />
          )}

          {message.media && <MediaPreview media={message.media} />}

          <div
            className={cn(
              "mt-1 flex items-center gap-1 text-[10px] text-text-secondary",
              isOwn ? "justify-end" : "justify-start",
            )}
          >
            {message.is_edited && <span aria-label="Edited">edited</span>}
            <time dateTime={message.created_at}>
              {formatMessageTime(message.created_at)}
            </time>
            {isOwn && message.delivery_status && (
              <DeliveryTick
                status={message.delivery_status as DeliveryStatus}
                className="h-3 w-3"
              />
            )}
          </div>
        </div>

        {/* Reactions — field is `user_reacted` per spec (not `reacted_by_me`) */}
        {message.reactions && message.reactions.length > 0 && (
          <div className={cn("flex flex-wrap gap-1", isOwn && "justify-end")}>
            {message.reactions.map((r) => (
              <button
                key={r.emoji}
                type="button"
                aria-label={`${r.emoji} reaction, ${r.count} ${r.count === 1 ? "person" : "people"}`}
                className={cn(
                  "flex items-center gap-0.5 rounded-full border px-1.5 py-0.5 text-xs",
                  r.user_reacted
                    ? "border-primary bg-primary/10"
                    : "border-border bg-bg-panel",
                )}
              >
                <span aria-hidden="true">{r.emoji}</span>
                <span>{r.count}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      <div
        className={cn(
          "flex shrink-0 items-center opacity-0 transition-opacity",
          "group-hover:opacity-100 group-focus-within:opacity-100",
          menuOpen && "opacity-100",
          isOwn ? "order-first" : "order-last",
        )}
      >
        <DropdownMenu onOpenChange={setMenuOpen}>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              aria-label="Message options"
              className="rounded p-1 text-text-secondary hover:text-text-primary"
            >
              <MoreVertical className="h-4 w-4" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align={isOwn ? "end" : "start"}>
            <DropdownMenuItem onClick={() => onReact(message)}>
              <Smile className="h-4 w-4" /> React
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => onReply(message)}>
              <Reply className="h-4 w-4" /> Reply
            </DropdownMenuItem>
            {isOwn && message.type === "text" && (
              <DropdownMenuItem onClick={() => onEdit(message)}>
                <Pencil className="h-4 w-4" /> Edit
              </DropdownMenuItem>
            )}
            <DropdownMenuItem onClick={() => onForward(message)}>
              <Forward className="h-4 w-4" /> Forward
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => onPin(message)}>
              <Pin className="h-4 w-4" /> Pin
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuDangerItem onClick={() => onDelete(message)}>
              <Trash2 className="h-4 w-4" /> Delete
            </DropdownMenuDangerItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>
  );
}

function MediaPreview({ media }: { media: MediaAttachment }) {
  if (
    media.processing_status === "processing" ||
    media.processing_status === "pending"
  ) {
    return (
      <div className="flex h-32 w-48 items-center justify-center rounded bg-black/10 text-xs text-text-secondary">
        Processing…
      </div>
    );
  }

  const kind = getMediaKind(media);

  if (kind === "image") {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={media.thumb_url ?? media.cdn_url ?? ""}
        alt={media.file_name ?? "Image"}
        loading="lazy"
        className="max-h-56 max-w-xs rounded object-cover"
      />
    );
  }

  if (kind === "video") {
    return (
      <video
        src={media.cdn_url ?? ""}
        controls
        preload="metadata"
        className="max-h-56 max-w-xs rounded"
        aria-label={media.file_name ?? "Video"}
      />
    );
  }

  if (kind === "audio") {
    return (
      <audio
        src={media.cdn_url ?? ""}
        controls
        className="max-w-xs"
        aria-label={media.file_name ?? "Audio"}
      />
    );
  }

  // Document
  return (
    <a
      href={media.cdn_url ?? "#"}
      download={media.file_name ?? true}
      className="flex items-center gap-2 text-sm underline"
      aria-label={`Download ${media.file_name ?? "file"}`}
    >
      📄 {media.file_name ?? "File"}
      {media.file_size != null && (
        <span className="text-text-secondary text-xs">
          {formatBytes(media.file_size)}
        </span>
      )}
    </a>
  );
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
