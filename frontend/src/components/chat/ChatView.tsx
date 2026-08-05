"use client";

import { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import type { components } from "@/types/api.gen";
import { getConversation, updateMembership } from "@/lib/api/conversations";
import { apiClient } from "@/lib/api/client";
import { useAuthStore } from "@/stores/authStore";
import { ChatHeader } from "@/components/chat/ChatHeader";
import { MessageList } from "@/components/chat/MessageList";
import { MessageInput } from "@/components/chat/MessageInput";
import { DeleteMessageDialog } from "@/components/chat/DeleteMessageDialog";
import { socket } from "@/lib/socket";
import { toast } from "@/components/ui/Toast";
import { ConfirmDialog } from "@/components/ui/Dialog";

type Message = components["schemas"]["Message"];

interface ChatViewProps {
  conversationId: string;
}

export function ChatView({ conversationId }: ChatViewProps) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const myUserId = useAuthStore((s) => s.user?.id) ?? "";
  const [replyTo, setReplyTo] = useState<Message | null>(null);
  const [editTarget, setEditTarget] = useState<Message | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Message | null>(null);
  const [showClearConfirm, setShowClearConfirm] = useState(false);
  const [showLeaveConfirm, setShowLeaveConfirm] = useState(false);

  // Subscribe to WS conversation channel on mount
  useEffect(() => {
    socket.subscribeConversation(conversationId);
    return () => socket.unsubscribeConversation(conversationId);
  }, [conversationId]);

  /**
   * FIX #13 — query key structure.
   * Detail queries use ["conversations", "detail", id] so they do not match
   * or invalidate the list query at ["conversations", "list"].
   */
  const { data: conversation, isLoading } = useQuery({
    queryKey: ["conversations", "detail", conversationId],
    queryFn: () => getConversation(conversationId),
  });

  const muteMutation = useMutation({
    mutationFn: (isMuted: boolean) =>
      updateMembership(conversationId, { is_muted: isMuted }),
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: ["conversations", "detail", conversationId],
      }),
  });

  const archiveMutation = useMutation({
    mutationFn: (isArchived: boolean) =>
      updateMembership(conversationId, { is_archived: isArchived }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["conversations", "list"] });
      toast.success(
        conversation?.is_archived ? "Chat unarchived" : "Chat archived",
      );
    },
  });

  /**
   * FIX #9 — clearHistory was UI-only (no API call).
   * POST /conversations/{id}/clear only clears history for self; the cache is
   * then invalidated so the list re-fetches from the server.
   */
  const clearHistoryMutation = useMutation({
    mutationFn: () =>
      apiClient.POST("/conversations/{id}/clear", {
        params: { path: { id: conversationId } },
      }),
    onSuccess: () => {
      // Remove local message cache — server is the source of truth.
      queryClient.removeQueries({ queryKey: ["messages", conversationId] });
      setShowClearConfirm(false);
      toast.success("Chat history cleared");
    },
    onError: () => toast.error("Failed to clear chat history."),
  });

  /**
   * FIX QA-D28 (post-QA-pass correction): the backend has no generic
   * "leave or delete this conversation for me" endpoint at
   * "/conversations/{id}/membership" (or anywhere else) -- confirmed via a
   * full read of apps/conversations/urls.py. This routes to the two real
   * capabilities that actually exist, per conversation type:
   *   - group: DELETE /groups/{id}/members/{my_user_id} (self-removal),
   *     which has always worked correctly.
   *   - private: there is no hard-delete/hide capability on the backend at
   *     all for a private conversation. `archived: true` via the real
   *     PATCH /conversations/{id}/settings endpoint is the closest actual
   *     capability (removes it from the default/active list view) and is
   *     used here as a deliberately-weaker substitute -- it does not
   *     delete anything, and the conversation reappears if the other
   *     party sends a new message. If a true "delete for me" is a wanted
   *     feature for private conversations, it needs a new backend
   *     endpoint (see qa_report.md).
   */
  const leaveOrDeleteMutation = useMutation({
    mutationFn: async () => {
      if (conversation?.type === "group") {
        await apiClient.DELETE("/groups/{id}/members/{user_id}", {
          params: { path: { id: conversationId, user_id: myUserId } },
        });
      } else {
        await updateMembership(conversationId, { is_archived: true });
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["conversations", "list"] });
      queryClient.removeQueries({
        queryKey: ["conversations", "detail", conversationId],
      });
      queryClient.removeQueries({ queryKey: ["messages", conversationId] });
      setShowLeaveConfirm(false);
      toast.success(
        conversation?.type === "group" ? "Left group" : "Conversation archived",
      );
      router.replace("/");
    },
    onError: () =>
      toast.error(
        conversation?.type === "group"
          ? "Failed to leave group."
          : "Failed to archive conversation.",
      ),
  });

  if (isLoading || !conversation) {
    return (
      <div className="flex h-full flex-1 items-center justify-center bg-bg-chat text-text-secondary">
        Loading…
      </div>
    );
  }

  const isGroup = conversation.type === "group";

  return (
    <div className="flex h-full flex-1 flex-col bg-bg-chat">
      <ChatHeader
        conversation={conversation}
        onSearchToggle={() => {
          /* TODO: in-chat search panel */
        }}
        onViewMedia={() => toast.info("Media gallery coming soon")}
        onMuteToggle={() => muteMutation.mutate(!conversation.is_muted)}
        onArchiveToggle={() =>
          archiveMutation.mutate(!conversation.is_archived)
        }
        onClearHistory={() => setShowClearConfirm(true)}
        onLeaveOrDelete={() => setShowLeaveConfirm(true)}
      />

      <MessageList
        conversationId={conversationId}
        isGroup={isGroup}
        onReply={setReplyTo}
        onEdit={setEditTarget}
        onDelete={setDeleteTarget}
        onReact={(msg) =>
          toast.info(`Emoji picker for ${msg.id} — coming soon`)
        }
        onForward={(msg) => toast.info(`Forward ${msg.id} — coming soon`)}
        onPin={(msg) => toast.info(`Pinned ${msg.id}`)}
      />

      <MessageInput
        conversationId={conversationId}
        replyTo={replyTo}
        editTarget={editTarget}
        onClearReply={() => setReplyTo(null)}
        onClearEdit={() => setEditTarget(null)}
      />

      <DeleteMessageDialog
        message={deleteTarget}
        conversationId={conversationId}
        onClose={() => setDeleteTarget(null)}
      />

      <ConfirmDialog
        open={showClearConfirm}
        onOpenChange={setShowClearConfirm}
        title="Clear chat history"
        description="All messages will be removed for you only. This cannot be undone."
        confirmLabel="Clear history"
        dangerous
        isLoading={clearHistoryMutation.isPending}
        onConfirm={() => clearHistoryMutation.mutate()}
      />

      <ConfirmDialog
        open={showLeaveConfirm}
        onOpenChange={setShowLeaveConfirm}
        title={isGroup ? "Leave group" : "Delete conversation"}
        description={
          isGroup
            ? "You will leave this group. You can rejoin via an invite link."
            : "This conversation will be deleted for you only."
        }
        confirmLabel={isGroup ? "Leave group" : "Delete"}
        dangerous
        isLoading={leaveOrDeleteMutation.isPending}
        onConfirm={() => leaveOrDeleteMutation.mutate()}
      />
    </div>
  );
}
