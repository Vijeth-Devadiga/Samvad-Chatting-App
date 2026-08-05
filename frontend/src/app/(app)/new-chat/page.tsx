"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Search, Users, ArrowLeft, X } from "lucide-react";
import { discoverContact } from "@/lib/api/contacts";
import { createOrResolveConversation } from "@/lib/api/conversations";
import { createGroup } from "@/lib/api/groups";
import { getContacts } from "@/lib/api/contacts";
import { Avatar } from "@/components/ui/Avatar";
import { toast } from "@/components/ui/Toast";
import type { components } from "@/types/api.gen";

type UserProfile = components["schemas"]["UserProfile"];

type FilterMode = "contacts" | "discover" | "group";

export default function NewChatPage() {
  const router = useRouter();
  const [search, setSearch] = useState("");
  const [mode, setMode] = useState<FilterMode>("contacts");
  const [groupMembers, setGroupMembers] = useState<UserProfile[]>([]);
  const [groupName, setGroupName] = useState("");
  const [discoveredUser, setDiscoveredUser] = useState<UserProfile | null>(
    null,
  );

  // contacts have shape { id, user: UserProfile, nickname, created_at }
  const { data: contactsData } = useQuery({
    queryKey: ["contacts"],
    queryFn: () => getContacts(),
  });
  const contacts = contactsData?.items ?? [];

  const filteredContacts = contacts.filter(
    (c) =>
      c.user.full_name.toLowerCase().includes(search.toLowerCase()) ||
      (c.user.username ?? "").toLowerCase().includes(search.toLowerCase()),
  );

  const discoverMutation = useMutation({
    mutationFn: (identifier: string) => discoverContact(identifier),
    onSuccess: (result) => {
      if (result.notFound || !result.data) {
        toast.info("No user found with that phone number or username.");
        setDiscoveredUser(null);
      } else {
        setDiscoveredUser(result.data);
      }
    },
    onError: () => toast.error("Search failed. Please try again."),
  });

  const startChatMutation = useMutation({
    mutationFn: (userId: string) => createOrResolveConversation(userId),
    onSuccess: (conv) => router.push(`/chat/${conv.id}`),
    onError: () => toast.error("Failed to start conversation."),
  });

  const createGroupMutation = useMutation({
    mutationFn: () =>
      createGroup({
        name: groupName.trim(),
        member_ids: groupMembers.map((m) => m.id),
      }),
    onSuccess: (group) => router.push(`/chat/${group.conversation_id}`),
    onError: () => toast.error("Failed to create group."),
  });

  function toggleGroupMember(user: UserProfile) {
    setGroupMembers((prev) => {
      if (prev.some((m) => m.id === user.id)) {
        return prev.filter((m) => m.id !== user.id);
      }
      if (prev.length >= 255) {
        toast.info("Maximum 256 members reached");
        return prev;
      }
      return [...prev, user];
    });
  }

  return (
    <div className="flex h-full flex-col bg-bg-panel">
      {/* Header */}
      <div className="flex items-center gap-3 border-b border-border px-4 py-3">
        <button
          type="button"
          aria-label="Back"
          onClick={() => router.back()}
          className="text-text-secondary hover:text-text-primary"
        >
          <ArrowLeft className="h-5 w-5" />
        </button>
        <h1 className="flex-1 text-lg font-semibold text-text-primary">
          {mode === "group" ? "New Group" : "New Chat"}
        </h1>
        {mode !== "group" && (
          <button
            type="button"
            aria-label="Create group"
            onClick={() => setMode("group")}
            className="text-text-secondary hover:text-text-primary"
          >
            <Users className="h-5 w-5" />
          </button>
        )}
      </div>

      {/* Group mode: member chips + name input */}
      {mode === "group" && (
        <div className="border-b border-border p-4">
          {groupMembers.length > 0 && (
            <div className="mb-3 flex flex-wrap gap-2">
              {groupMembers.map((m) => (
                <div
                  key={m.id}
                  className="flex items-center gap-1 rounded-full bg-primary/10 px-2 py-1 text-sm text-primary"
                >
                  <span>{m.full_name}</span>
                  <button
                    type="button"
                    aria-label={`Remove ${m.full_name}`}
                    onClick={() => toggleGroupMember(m)}
                  >
                    <X className="h-3 w-3" />
                  </button>
                </div>
              ))}
            </div>
          )}
          <input
            type="text"
            placeholder="Group name"
            value={groupName}
            onChange={(e) => setGroupName(e.target.value)}
            maxLength={100}
            className="w-full rounded-panel border border-border bg-bg-app px-3 py-2 text-sm text-text-primary placeholder:text-text-secondary focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
          />
        </div>
      )}

      {/* Search bar */}
      <div className="px-4 py-3">
        <div className="relative">
          <Search
            className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-text-secondary"
            aria-hidden="true"
          />
          <input
            type="search"
            placeholder={
              mode === "contacts" || mode === "group"
                ? "Search contacts"
                : "Enter phone (+91…) or @username"
            }
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            autoFocus
            className="w-full rounded-full border border-border bg-bg-app py-2 pl-9 pr-3 text-sm text-text-primary placeholder:text-text-secondary focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
          />
        </div>

        {mode !== "group" && (
          <div className="mt-2 flex gap-2 text-xs">
            <button
              type="button"
              onClick={() => {
                setMode("contacts");
                setDiscoveredUser(null);
              }}
              className={`rounded-full px-3 py-1 font-medium ${
                mode === "contacts"
                  ? "bg-primary text-white"
                  : "bg-bg-app text-text-secondary"
              }`}
            >
              Contacts
            </button>
            <button
              type="button"
              onClick={() => setMode("discover")}
              className={`rounded-full px-3 py-1 font-medium ${
                mode === "discover"
                  ? "bg-primary text-white"
                  : "bg-bg-app text-text-secondary"
              }`}
            >
              Find by phone / username
            </button>
          </div>
        )}
      </div>

      {/* Results */}
      <div className="flex-1 overflow-y-auto" role="list" aria-label="Users">
        {(mode === "contacts" || mode === "group") &&
          filteredContacts.map((c) => {
            const inGroup = groupMembers.some((m) => m.id === c.user.id);
            return (
              <UserRow
                key={c.user.id}
                user={c.user}
                badge={inGroup ? "✓" : undefined}
                onClick={() => {
                  if (mode === "group") toggleGroupMember(c.user);
                  else startChatMutation.mutate(c.user.id);
                }}
                isLoading={startChatMutation.isPending}
              />
            );
          })}

        {mode === "discover" && (
          <div className="px-4 py-2 space-y-3">
            <button
              type="button"
              disabled={!search.trim() || discoverMutation.isPending}
              onClick={() => discoverMutation.mutate(search.trim())}
              className="w-full rounded-panel bg-primary py-2.5 text-sm font-semibold text-white hover:bg-primary-hover disabled:opacity-50"
            >
              {discoverMutation.isPending ? "Searching…" : "Search"}
            </button>
            {discoveredUser && (
              <UserRow
                user={discoveredUser}
                onClick={() => startChatMutation.mutate(discoveredUser.id)}
                isLoading={startChatMutation.isPending}
              />
            )}
          </div>
        )}
      </div>

      {/* Group create button */}
      {mode === "group" && groupMembers.length > 0 && (
        <div className="border-t border-border p-4">
          <button
            type="button"
            disabled={
              !groupName.trim() ||
              groupMembers.length === 0 ||
              createGroupMutation.isPending
            }
            onClick={() => createGroupMutation.mutate()}
            className="w-full rounded-panel bg-primary py-2.5 text-sm font-semibold text-white hover:bg-primary-hover disabled:opacity-50"
          >
            {createGroupMutation.isPending
              ? "Creating…"
              : `Create group (${groupMembers.length + 1} members)`}
          </button>
        </div>
      )}
    </div>
  );
}

function UserRow({
  user,
  badge,
  onClick,
  isLoading,
}: {
  user: UserProfile;
  badge?: string;
  onClick: () => void;
  isLoading?: boolean;
}) {
  return (
    <button
      role="listitem"
      type="button"
      onClick={onClick}
      disabled={isLoading}
      className="flex w-full items-center gap-3 px-4 py-3 hover:bg-bg-app disabled:opacity-60"
    >
      <Avatar
        src={user.avatar_thumb_url}
        name={user.full_name}
        id={user.id}
        size="md"
      />
      <div className="min-w-0 flex-1 text-left">
        <p className="truncate text-sm font-medium text-text-primary">
          {user.full_name}
        </p>
        {user.username && (
          <p className="truncate text-xs text-text-secondary">
            @{user.username}
          </p>
        )}
      </div>
      {badge && (
        <span className="shrink-0 text-sm font-bold text-primary">{badge}</span>
      )}
      {isLoading && (
        <span className="shrink-0 text-xs text-text-secondary">…</span>
      )}
    </button>
  );
}
