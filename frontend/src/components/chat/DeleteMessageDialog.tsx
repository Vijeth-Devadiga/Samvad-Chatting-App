"use client";

import {
  useMutation,
  useQueryClient,
  type InfiniteData,
} from "@tanstack/react-query";
import type { components } from "@/types/api.gen";
import { deleteMessage } from "@/lib/api/conversations";
import { Dialog, DialogContent, DialogClose } from "@/components/ui/Dialog";
import { toast } from "@/components/ui/Toast";
import { useAuthStore } from "@/stores/authStore";

type Message = components["schemas"]["Message"];
type CacheData = InfiniteData<{ items: Message[]; meta: unknown }>;

interface DeleteMessageDialogProps {
  message: Message | null;
  conversationId: string;
  onClose: () => void;
}

export function DeleteMessageDialog({
  message,
  conversationId,
  onClose,
}: DeleteMessageDialogProps) {
  const { user } = useAuthStore();
  const queryClient = useQueryClient();
  const isOwn = message?.sender.id === user?.id;

  const deleteMutation = useMutation({
    mutationFn: (scope: "me" | "all") =>
      deleteMessage(conversationId, message!.id, scope),
    onSuccess: (_data, scope) => {
      queryClient.setQueryData<CacheData>(
        ["messages", conversationId],
        (old) => {
          if (!old) return old;
          return {
            ...old,
            pages: old.pages.map((p) => ({
              ...p,
              items: p.items.map((m) =>
                m.id === message!.id
                  ? { ...m, is_deleted: true, content: null }
                  : m,
              ),
            })),
          };
        },
      );
      toast.success(
        scope === "all" ? "Deleted for everyone" : "Deleted for you",
      );
      onClose();
    },
    onError: () => toast.error("Failed to delete message."),
  });

  return (
    <Dialog open={!!message} onOpenChange={(open) => !open && onClose()}>
      <DialogContent title="Delete message">
        <p className="text-sm text-text-secondary">
          Are you sure you want to delete this message?
        </p>
        <div className="mt-4 flex flex-col gap-2">
          {isOwn && (
            <button
              type="button"
              disabled={deleteMutation.isPending}
              onClick={() => deleteMutation.mutate("all")}
              className="rounded-panel bg-danger py-2.5 text-sm font-semibold text-white hover:bg-danger/90 disabled:opacity-50"
            >
              Delete for everyone
            </button>
          )}
          <button
            type="button"
            disabled={deleteMutation.isPending}
            onClick={() => deleteMutation.mutate("me")}
            className="rounded-panel border border-border py-2.5 text-sm font-semibold text-text-primary hover:bg-bg-app disabled:opacity-50"
          >
            Delete for me
          </button>
          <DialogClose asChild>
            <button type="button" className="py-2 text-sm text-text-secondary">
              Cancel
            </button>
          </DialogClose>
        </div>
      </DialogContent>
    </Dialog>
  );
}
