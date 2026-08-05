"use client";

import { useEffect, useRef, useCallback } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import type { components } from "@/types/api.gen";
import { getMessages } from "@/lib/api/conversations";
import { MessageBubble } from "./MessageBubble";
import { MessageListSkeleton } from "@/components/ui/Skeleton";
import { formatDateSeparator, areMessagesGrouped } from "@/lib/dateFormat";
import { usePresenceStore, type TypingUser } from "@/stores/presenceStore";
import { cn } from "@/lib/utils";

/**
 * FIX QA-D37 (post-QA-pass correction, critical): module-level stable
 * reference for "no one is typing here" -- see its use below.
 */
const EMPTY_TYPING_USERS: TypingUser[] = [];

type Message = components["schemas"]["Message"];

interface MessageListProps {
  conversationId: string;
  isGroup: boolean;
  onReply: (message: Message) => void;
  onEdit: (message: Message) => void;
  onDelete: (message: Message) => void;
  onReact: (message: Message) => void;
  onForward: (message: Message) => void;
  onPin: (message: Message) => void;
}

export function MessageList({
  conversationId,
  isGroup,
  onReply,
  onEdit,
  onDelete,
  onReact,
  onForward,
  onPin,
}: MessageListProps) {
  const bottomRef = useRef<HTMLDivElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  /**
   * FIX #10 — scroll-to-bottom fired when loading OLDER pages.
   *
   * The previous effect depended on `data?.pages.length`, which increments
   * both when a new message arrives AND when the user scrolls up to load
   * older pages. This caused the viewport to jump to the bottom while the
   * user was reading history.
   *
   * Fix: track the total message count. A count increase on page 0 (prepend)
   * means a new message arrived → scroll. A count increase on deeper pages
   * means old messages loaded → do NOT scroll.
   */
  const prevFirstPageCountRef = useRef<number>(0);
  const isInitialLoadRef = useRef(true);

  const typingUsers = usePresenceStore(
    (s) => s.typingByConversation[conversationId] ?? EMPTY_TYPING_USERS,
  );

  const {
    data,
    isLoading,
    isError,
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
  } = useInfiniteQuery({
    queryKey: ["messages", conversationId],
    queryFn: ({ pageParam }: { pageParam: string | null }) =>
      getMessages(conversationId, { cursor: pageParam, limit: 40 }),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) =>
      lastPage.meta.has_more ? (lastPage.meta.next_cursor ?? null) : null,
    // Messages are never stale — WS events patch the cache directly.
    staleTime: Infinity,
  });

  // Messages arrive newest-first from the API; display oldest-first.
  const messages = [
    ...(data?.pages.flatMap(
      (p) => (p as { items: Message[]; meta: unknown }).items,
    ) ?? []),
  ].reverse();

  // The first page (index 0 in the original pages array) is the NEWEST page.
  // Its item count grows when WS events prepend new messages.
  const firstPageCount = data?.pages[0]?.items.length ?? 0;

  useEffect(() => {
    if (isLoading) return;

    if (isInitialLoadRef.current) {
      // Scroll instantly to bottom on first load — no animation to avoid flash.
      bottomRef.current?.scrollIntoView({
        behavior: "instant" as ScrollBehavior,
      });
      isInitialLoadRef.current = false;
      prevFirstPageCountRef.current = firstPageCount;
      return;
    }

    if (firstPageCount > prevFirstPageCountRef.current) {
      // New messages arrived on the first (newest) page → scroll smoothly.
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
    // If count decreased or stayed the same, older pages were loaded → no scroll.
    prevFirstPageCountRef.current = firstPageCount;
  }, [firstPageCount, isLoading]);

  // Preserve scroll position when old messages load above the current view.
  const scrollHeightBeforeRef = useRef<number>(0);
  const handleScrollBeforeOldLoad = useCallback(() => {
    scrollHeightBeforeRef.current = containerRef.current?.scrollHeight ?? 0;
  }, []);

  useEffect(() => {
    if (!isFetchingNextPage) return;
    handleScrollBeforeOldLoad();
  }, [isFetchingNextPage, handleScrollBeforeOldLoad]);

  useEffect(() => {
    if (isFetchingNextPage) return;
    const el = containerRef.current;
    if (!el || scrollHeightBeforeRef.current === 0) return;
    // Restore scroll position after older messages are prepended.
    const delta = el.scrollHeight - scrollHeightBeforeRef.current;
    if (delta > 0) el.scrollTop += delta;
    scrollHeightBeforeRef.current = 0;
  }, [isFetchingNextPage]);

  // Load older messages when the user scrolls near the top.
  const handleScroll = useCallback(() => {
    const el = containerRef.current;
    if (!el || !hasNextPage || isFetchingNextPage) return;
    if (el.scrollTop < 120) void fetchNextPage();
  }, [fetchNextPage, hasNextPage, isFetchingNextPage]);

  if (isLoading) return <MessageListSkeleton />;

  if (isError) {
    return (
      <div className="flex flex-1 items-center justify-center text-sm text-text-secondary">
        Failed to load messages.
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      onScroll={handleScroll}
      className="flex flex-1 flex-col overflow-y-auto px-0 py-2"
      aria-label="Messages"
      aria-live="polite"
      aria-atomic="false"
    >
      {isFetchingNextPage && (
        <div
          aria-live="polite"
          className="flex justify-center py-2 text-xs text-text-secondary"
        >
          Loading older messages…
        </div>
      )}

      {messages.map((msg, idx) => {
        const prevMsg = idx > 0 ? messages[idx - 1] : null;

        const showDateSeparator =
          !prevMsg ||
          new Date(msg.created_at).toDateString() !==
            new Date(prevMsg.created_at).toDateString();

        const showSenderInfo =
          !prevMsg ||
          prevMsg.sender.id !== msg.sender.id ||
          !areMessagesGrouped(msg.created_at, prevMsg.created_at, true);

        return (
          <div key={msg.id}>
            {showDateSeparator && <DateSeparator dateString={msg.created_at} />}
            <MessageBubble
              message={msg}
              showSenderInfo={showSenderInfo}
              isGroup={isGroup}
              onReply={onReply}
              onEdit={onEdit}
              onDelete={onDelete}
              onReact={onReact}
              onForward={onForward}
              onPin={onPin}
            />
          </div>
        );
      })}

      {typingUsers.length > 0 && <TypingIndicator users={typingUsers} />}

      {/* Scroll anchor — always at the true bottom */}
      <div ref={bottomRef} />
    </div>
  );
}

function DateSeparator({ dateString }: { dateString: string }) {
  return (
    <div
      className="flex items-center justify-center py-3"
      aria-label={`Messages from ${formatDateSeparator(dateString)}`}
    >
      <span className="rounded-full bg-bg-panel px-3 py-1 text-xs font-medium text-text-secondary shadow-sm">
        {formatDateSeparator(dateString)}
      </span>
    </div>
  );
}

function TypingIndicator({
  users,
}: {
  users: Array<{ userId: string; userName: string }>;
}) {
  const label =
    users.length === 1
      ? `${users[0].userName} is typing…`
      : users.length === 2
        ? `${users[0].userName} and ${users[1].userName} are typing…`
        : "Several people are typing…";

  return (
    <div
      role="status"
      aria-live="polite"
      aria-label={label}
      className="flex items-center gap-2 px-4 py-1"
    >
      <div className="flex gap-0.5">
        {[0, 1, 2].map((i) => (
          <span
            key={i}
            className={cn(
              "h-2 w-2 rounded-full bg-text-secondary",
              "animate-bounce",
            )}
            style={{ animationDelay: `${i * 150}ms` }}
            aria-hidden="true"
          />
        ))}
      </div>
      <span className="text-xs text-text-secondary">{label}</span>
    </div>
  );
}
