"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useInfiniteQuery } from "@tanstack/react-query";
import { Search, PenSquare, MessageSquare } from "lucide-react";
import { getConversations } from "@/lib/api/conversations";
import { ConversationListItem } from "./ConversationListItem";
import { ConversationListSkeleton } from "@/components/ui/Skeleton";
import { useAuthStore } from "@/stores/authStore";
import { Avatar } from "@/components/ui/Avatar";
import type { components } from "@/types/api.gen";

type ConversationSummary = components["schemas"]["ConversationSummary"];
type FilterTab = "all" | "unread" | "groups";

interface ConversationListProps {
  activeConversationId?: string;
}

/**
 * Conversation list sidebar (Frontend Spec §4.1).
 * - Fetches via React Query (staleTime: 0 — WS events are the real-time layer).
 * - WS events trigger `queryClient.setQueryData` cache updates; this component
 *   re-renders reactively without a re-fetch.
 */
export function ConversationList({
  activeConversationId,
}: ConversationListProps) {
  const router = useRouter();
  const { user } = useAuthStore();
  const [search, setSearch] = useState("");
  const [showSearch, setShowSearch] = useState(false);
  const [filter, setFilter] = useState<FilterTab>("all");

  const {
    data,
    isLoading,
    isError,
    refetch,
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
  } = useInfiniteQuery({
    queryKey: ["conversations", "list"],
    queryFn: ({ pageParam }: { pageParam: string | null }) =>
      getConversations({ cursor: pageParam }),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) =>
      lastPage.meta.has_more ? (lastPage.meta.next_cursor ?? null) : null,
    staleTime: 0, // Always fresh — WS events handle mutations in cache
  });

  /**
   * BUG FIX — `fetchNextPage` was never called anywhere in this component.
   * The query was configured for pagination (`getNextPageParam`) but nothing
   * triggered loading page 2+, so any account with more conversations than a
   * single page returns would silently never see the rest of their chat list.
   * Load more conversations as the user scrolls near the bottom of the list.
   */
  const handleScroll = (e: React.UIEvent<HTMLDivElement>) => {
    if (!hasNextPage || isFetchingNextPage) return;
    const el = e.currentTarget;
    if (el.scrollHeight - el.scrollTop - el.clientHeight < 150) {
      void fetchNextPage();
    }
  };

  const allConversations =
    data?.pages.flatMap(
      (p) => (p as { items: ConversationSummary[]; meta: unknown }).items,
    ) ?? [];

  // Apply filter tabs
  const filtered = allConversations.filter((c) => {
    if (filter === "unread" && c.unread_count === 0) return false;
    if (filter === "groups" && c.type !== "group") return false;
    if (search && !c.display_name.toLowerCase().includes(search.toLowerCase()))
      return false;
    return true;
  });

  // Pinned first, then by updated_at desc
  const sorted = [...filtered].sort((a, b) => {
    if (a.is_pinned && !b.is_pinned) return -1;
    if (!a.is_pinned && b.is_pinned) return 1;
    return new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime();
  });

  return (
    <aside
      className="flex h-full w-full flex-col border-r border-border bg-bg-panel"
      aria-label="Conversations"
    >
      {/* Header */}
      <div className="flex items-center gap-2 px-4 py-3">
        <button
          type="button"
          aria-label="Your profile"
          className="shrink-0"
          onClick={() => router.push("/settings/profile")}
        >
          <Avatar
            src={user?.avatar_thumb_url}
            name={user?.full_name ?? "Me"}
            id={user?.id}
            size="sm"
          />
        </button>

        <h2 className="flex-1 text-lg font-semibold text-text-primary">
          Samvad
        </h2>

        <button
          type="button"
          aria-label="Search conversations"
          aria-pressed={showSearch}
          onClick={() => setShowSearch((v) => !v)}
          className="rounded p-1.5 text-text-secondary hover:text-text-primary"
        >
          <Search className="h-5 w-5" />
        </button>

        <button
          type="button"
          aria-label="New chat"
          onClick={() => router.push("/new-chat")}
          className="rounded p-1.5 text-text-secondary hover:text-text-primary"
        >
          <PenSquare className="h-5 w-5" />
        </button>
      </div>

      {/* Search bar (collapsible) */}
      {showSearch && (
        <div className="px-4 pb-2">
          <label htmlFor="conversation-search" className="sr-only">
            Search conversations
          </label>
          <div className="relative">
            <Search
              aria-hidden="true"
              className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-text-secondary"
            />
            <input
              id="conversation-search"
              type="search"
              placeholder="Search or start new chat"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              autoFocus
              className="w-full rounded-full border border-border bg-bg-app py-2 pl-9 pr-3 text-sm text-text-primary placeholder:text-text-secondary focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
            />
          </div>
        </div>
      )}

      {/* Filter tabs */}
      <div
        className="flex border-b border-border px-4"
        role="tablist"
        aria-label="Filter conversations"
      >
        {(["all", "unread", "groups"] as FilterTab[]).map((tab) => (
          <button
            key={tab}
            role="tab"
            aria-selected={filter === tab}
            type="button"
            onClick={() => setFilter(tab)}
            className={`mr-4 border-b-2 py-2 text-sm font-medium capitalize transition-colors ${
              filter === tab
                ? "border-primary text-primary"
                : "border-transparent text-text-secondary hover:text-text-primary"
            }`}
          >
            {tab === "all" ? "All" : tab === "unread" ? "Unread" : "Groups"}
          </button>
        ))}
      </div>

      {/* Error state */}
      {isError && (
        <div className="px-4 py-2">
          <div className="flex items-center justify-between rounded-panel bg-danger/10 px-3 py-2 text-sm text-danger">
            <span>Couldn&apos;t load chats</span>
            <button
              type="button"
              onClick={() => void refetch()}
              className="font-semibold underline"
            >
              Retry
            </button>
          </div>
        </div>
      )}

      {/* List content */}
      <div
        className="flex-1 overflow-y-auto"
        role="list"
        aria-label="Conversation list"
        onScroll={handleScroll}
      >
        {isLoading ? (
          <ConversationListSkeleton />
        ) : sorted.length === 0 ? (
          <EmptyState
            filter={filter}
            onNewChat={() => router.push("/new-chat")}
          />
        ) : (
          <>
            {sorted.map((conv) => (
              <div key={conv.id} role="listitem">
                <ConversationListItem
                  conversation={conv as ConversationSummary}
                  isActive={conv.id === activeConversationId}
                />
              </div>
            ))}
            {isFetchingNextPage && (
              <div className="py-3 text-center text-xs text-text-secondary">
                Loading more…
              </div>
            )}
          </>
        )}
      </div>
    </aside>
  );
}

function EmptyState({
  filter,
  onNewChat,
}: {
  filter: FilterTab;
  onNewChat: () => void;
}) {
  if (filter === "unread") {
    return (
      <div className="flex flex-col items-center justify-center p-8 text-center text-text-secondary">
        <MessageSquare className="mb-3 h-12 w-12 opacity-30" />
        <p className="text-sm">No unread conversations</p>
      </div>
    );
  }
  if (filter === "groups") {
    return (
      <div className="flex flex-col items-center justify-center p-8 text-center text-text-secondary">
        <MessageSquare className="mb-3 h-12 w-12 opacity-30" />
        <p className="text-sm">No groups yet</p>
      </div>
    );
  }
  return (
    <div className="flex flex-col items-center justify-center p-8 text-center">
      <MessageSquare className="mb-4 h-16 w-16 text-text-secondary/30" />
      <p className="mb-4 text-text-secondary">
        No conversations yet. Start chatting!
      </p>
      <button
        type="button"
        onClick={onNewChat}
        className="rounded-full bg-primary px-5 py-2 text-sm font-semibold text-text-on-primary hover:bg-primary-hover"
      >
        Start a conversation
      </button>
    </div>
  );
}
