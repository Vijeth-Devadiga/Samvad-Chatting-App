"use client";

import { useRef, useState, useCallback, useEffect, KeyboardEvent } from "react";
import {
  Paperclip,
  SendHorizontal,
  Smile,
  X,
  Pencil,
  Reply,
} from "lucide-react";
import {
  useMutation,
  useQueryClient,
  type InfiniteData,
} from "@tanstack/react-query";
import { v4 as uuidv4 } from "uuid";
import type { components } from "@/types/api.gen";
import { sendMessage, editMessage } from "@/lib/api/conversations";
import { useConversationStore } from "@/stores/conversationStore";
import { useAuthStore } from "@/stores/authStore";
import { socket } from "@/lib/socket";
import { toast } from "@/components/ui/Toast";
import { cn } from "@/lib/utils";
import { prependMessageToCache } from "@/lib/socket";

type Message = components["schemas"]["Message"];
type CacheData = InfiniteData<{ items: Message[]; meta: unknown }>;

interface MessageInputProps {
  conversationId: string;
  replyTo: Message | null;
  editTarget: Message | null;
  onClearReply: () => void;
  onClearEdit: () => void;
}

const TYPING_DEBOUNCE_MS = 1500;

/**
 * The send flow uses a single idempotency key per message that is shared
 * between mutationFn (sent to the server) and onMutate (stored as the
 * optimistic placeholder ID). Both MUST use the same key so the WS
 * `message_ack` handler can swap the placeholder for the real message.
 *
 * Pattern: generate the key in onMutate, return it as context, then read it
 * in mutationFn via the variables. We pass { content, idempotencyKey } as
 * the mutation variable rather than a bare string so the key is shared.
 */
interface SendVariables {
  content: string;
  idempotencyKey: string;
  replyToId?: string;
}

export function MessageInput({
  conversationId,
  replyTo,
  editTarget,
  onClearReply,
  onClearEdit,
}: MessageInputProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const typingTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const isTypingRef = useRef(false);

  const { draftMessages, setDraft, clearDraft } = useConversationStore();
  const { user } = useAuthStore();
  const queryClient = useQueryClient();

  const [text, setText] = useState(() => {
    if (editTarget) return editTarget.content ?? "";
    return draftMessages[conversationId] ?? "";
  });

  useEffect(() => {
    if (editTarget) {
      setText(editTarget.content ?? "");
      textareaRef.current?.focus();
    }
  }, [editTarget]);

  // Auto-grow textarea up to 160 px
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [text]);

  // Persist draft (not in edit mode — edits are ephemeral)
  useEffect(() => {
    if (editTarget) return;
    setDraft(conversationId, text);
  }, [text, conversationId, editTarget, setDraft]);

  const stopTyping = useCallback(() => {
    if (isTypingRef.current) {
      socket.sendTyping(conversationId, false);
      isTypingRef.current = false;
    }
    if (typingTimerRef.current) {
      clearTimeout(typingTimerRef.current);
      typingTimerRef.current = null;
    }
  }, [conversationId]);

  const handleTextChange = useCallback(
    (value: string) => {
      setText(value);
      if (!isTypingRef.current && value.trim()) {
        socket.sendTyping(conversationId, true);
        isTypingRef.current = true;
      }
      if (typingTimerRef.current) clearTimeout(typingTimerRef.current);
      if (value.trim()) {
        typingTimerRef.current = setTimeout(stopTyping, TYPING_DEBOUNCE_MS);
      } else {
        stopTyping();
      }
    },
    [conversationId, stopTyping],
  );

  // Send stop-typing when the component unmounts (navigation away mid-typing)
  useEffect(() => () => stopTyping(), [stopTyping]);

  const sendMutation = useMutation<
    { msg: Message; idempotencyKey: string },
    Error,
    SendVariables,
    { tempMessage: Message }
  >({
    /**
     * FIX #7 — Idempotency key mismatch.
     *
     * Previously, mutationFn and onMutate each called uuidv4() independently,
     * producing two different keys. The optimistic placeholder used key A
     * (`temp-A`) but the server ack referenced key B, so the placeholder was
     * never replaced.
     *
     * Fix: the caller generates ONE key and passes it through variables so both
     * onMutate (placeholder id) and mutationFn (wire payload) use the SAME key.
     */
    mutationFn: async ({ content, idempotencyKey, replyToId }) => {
      const result = await sendMessage(conversationId, {
        type: "text",
        content,
        idempotency_key: idempotencyKey,
        client_timestamp: new Date().toISOString(),
        ...(replyToId ? { reply_to_id: replyToId } : {}),
      });
      return { msg: result, idempotencyKey };
    },

    onMutate: async ({ content, idempotencyKey }) => {
      // Optimistic placeholder uses the SAME key as the wire payload above.
      const tempMessage: Message = {
        id: `temp-${idempotencyKey}`,
        conversation_id: conversationId,
        sender_id: user!.id,
        sender: {
          id: user!.id,
          full_name: user!.full_name,
          avatar_thumb_url: user?.avatar_thumb_url ?? null,
        },
        type: "text",
        content,
        delivery_status: "pending",
        is_edited: false,
        is_deleted: false,
        is_forwarded: false,
        reactions: [],
        reply_to: replyTo
          ? {
              id: replyTo.id,
              sender_name: replyTo.sender.full_name,
              content_preview: replyTo.content ?? "",
              type: replyTo.type,
            }
          : undefined,
        media: undefined,
        metadata: undefined,
        lamport_clock: Date.now(),
        created_at: new Date().toISOString(),
        client_timestamp: new Date().toISOString(),
        expires_at: null,
      };

      queryClient.setQueryData(
        ["messages", conversationId],
        prependMessageToCache(tempMessage),
      );
      return { tempMessage };
    },

    onSuccess: () => {
      // Only clear the reply banner once the send actually succeeded.
      onClearReply();
    },

    /**
     * BUG FIX — data loss on send failure.
     *
     * Previously `handleSend` cleared the textarea and the reply banner the
     * instant `mutate()` was called, regardless of outcome. If the network
     * request failed, the user's typed message (and which message they were
     * replying to) was gone with no way to recover it — they had to retype
     * from scratch. The reply banner is now only cleared on success (see
     * onSuccess above), and the typed text is restored here so the user can
     * retry without retyping.
     */
    onError: (_err, vars, ctx) => {
      // Roll back the optimistic message on failure
      if (ctx?.tempMessage) {
        queryClient.setQueryData<CacheData>(
          ["messages", conversationId],
          (old) => {
            if (!old) return old;
            return {
              ...old,
              pages: old.pages.map((p) => ({
                ...p,
                items: p.items.filter((m) => m.id !== ctx.tempMessage.id),
              })),
            };
          },
        );
      }
      // Only restore into an empty box — don't clobber anything the user has
      // already started typing for their next message.
      setText((current) => (current ? current : vars.content));
      toast.error("Failed to send. Please try again.");
    },
  });

  const editMutation = useMutation({
    mutationFn: (content: string) =>
      editMessage(conversationId, editTarget!.id, content),
    onSuccess: (updated) => {
      queryClient.setQueryData<CacheData>(
        ["messages", conversationId],
        (old) => {
          if (!old) return old;
          return {
            ...old,
            pages: old.pages.map((p) => ({
              ...p,
              items: p.items.map((m) => (m.id === updated.id ? updated : m)),
            })),
          };
        },
      );
      // Only leave edit mode once the edit actually succeeded.
      onClearEdit();
    },
    // BUG FIX — see sendMutation.onError above: restore the edited text into
    // an empty box on failure instead of silently discarding it, and stay in
    // edit mode (onClearEdit is no longer called eagerly in handleSend).
    onError: (_err, content) => {
      setText((current) => (current ? current : content));
      toast.error("Failed to edit message.");
    },
  });

  const handleSend = useCallback(() => {
    const trimmed = text.trim();
    if (!trimmed) return;

    stopTyping();

    if (editTarget) {
      editMutation.mutate(trimmed);
    } else {
      // Generate the key here, once, so onMutate and mutationFn share it.
      const idempotencyKey = uuidv4();
      sendMutation.mutate({
        content: trimmed,
        idempotencyKey,
        replyToId: replyTo?.id,
      });
    }

    setText("");
    clearDraft(conversationId);
    textareaRef.current?.focus();
  }, [
    text,
    editTarget,
    replyTo,
    stopTyping,
    editMutation,
    sendMutation,
    clearDraft,
    conversationId,
  ]);

  const handleKeyDown = useCallback(
    (e: KeyboardEvent<HTMLTextAreaElement>) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        handleSend();
      }
    },
    [handleSend],
  );

  const isSubmitting = sendMutation.isPending || editMutation.isPending;
  const placeholder = editTarget
    ? "Edit message…"
    : replyTo
      ? "Reply…"
      : "Type a message";

  return (
    <div className="border-t border-border bg-bg-panel">
      {/* Reply-to banner */}
      {replyTo && !editTarget && (
        <div className="flex items-center gap-2 border-l-4 border-primary bg-bg-app px-4 py-2 text-sm">
          <Reply className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          <div className="min-w-0 flex-1">
            <p className="font-semibold text-primary">
              {replyTo.sender.full_name}
            </p>
            <p className="truncate text-text-secondary">
              {replyTo.content ?? ""}
            </p>
          </div>
          <button
            type="button"
            aria-label="Cancel reply"
            onClick={onClearReply}
            className="shrink-0 text-text-secondary hover:text-text-primary"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Edit banner */}
      {editTarget && (
        <div className="flex items-center gap-2 border-l-4 border-warning bg-bg-app px-4 py-2 text-sm">
          <Pencil
            className="h-4 w-4 shrink-0 text-warning"
            aria-hidden="true"
          />
          <p className="flex-1 font-semibold text-warning">Editing message</p>
          <button
            type="button"
            aria-label="Cancel edit"
            onClick={() => {
              onClearEdit();
              setText(draftMessages[conversationId] ?? "");
            }}
            className="shrink-0 text-text-secondary hover:text-text-primary"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Input row */}
      <div className="flex items-end gap-2 px-4 py-3">
        <button
          type="button"
          aria-label="Open emoji picker"
          disabled={isSubmitting}
          className="mb-1 shrink-0 text-text-secondary hover:text-text-primary disabled:opacity-40"
        >
          <Smile className="h-5 w-5" />
        </button>

        <button
          type="button"
          aria-label="Attach file"
          disabled={isSubmitting}
          className="mb-1 shrink-0 text-text-secondary hover:text-text-primary disabled:opacity-40"
        >
          <Paperclip className="h-5 w-5" />
        </button>

        <textarea
          ref={textareaRef}
          aria-label={placeholder}
          placeholder={placeholder}
          value={text}
          onChange={(e) => handleTextChange(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isSubmitting}
          rows={1}
          className={cn(
            "max-h-40 flex-1 resize-none rounded-panel border border-border",
            "bg-bg-app px-3 py-2 text-sm text-text-primary",
            "placeholder:text-text-secondary",
            "focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary",
            "disabled:opacity-60",
          )}
        />

        <button
          type="button"
          aria-label={editTarget ? "Save edit" : "Send message"}
          disabled={!text.trim() || isSubmitting}
          onClick={handleSend}
          className="mb-1 shrink-0 rounded-full bg-primary p-2 text-white hover:bg-primary-hover disabled:opacity-40"
        >
          {editTarget ? (
            <Pencil className="h-5 w-5" />
          ) : (
            <SendHorizontal className="h-5 w-5" />
          )}
        </button>
      </div>
    </div>
  );
}
