"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { Users } from "lucide-react";
import { previewGroupInvite, joinGroupByInvite } from "@/lib/api/groups";
import { Avatar } from "@/components/ui/Avatar";
import { toast } from "@/components/ui/Toast";
import type { components } from "@/types/api.gen";

type GroupDetail = components["schemas"]["GroupDetail"];

export function GroupJoinClient({ token }: { token: string }) {
  const router = useRouter();

  // previewGroupInvite returns GroupPreview directly (per OpenAPI spec schema)
  const {
    data: preview,
    isLoading,
    isError,
  } = useQuery({
    queryKey: ["group-invite", token],
    queryFn: () => previewGroupInvite(token),
  });

  // joinGroupByInvite returns GroupDetail on 201
  const joinMutation = useMutation({
    mutationFn: () => joinGroupByInvite(token),
    onSuccess: (result: GroupDetail) => {
      toast.success(`Joined ${preview?.name ?? "group"}`);
      router.replace(`/chat/${result.conversation_id}`);
    },
    onError: () =>
      toast.error("Failed to join group. The link may have expired."),
  });

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-bg-app px-4">
      <div className="w-full max-w-sm rounded-modal bg-bg-panel p-8 text-center shadow-lg">
        {isLoading && (
          <p className="text-text-secondary text-sm">Loading group info…</p>
        )}

        {isError && (
          <>
            <p className="font-medium text-danger">
              Invalid or expired invite link.
            </p>
            <button
              type="button"
              onClick={() => router.push("/")}
              className="mt-4 text-sm text-primary underline"
            >
              Go back to chats
            </button>
          </>
        )}

        {preview && (
          <>
            <Avatar
              name={preview.name ?? "Group"}
              src={preview.avatar_thumb_url}
              size="xl"
              className="mx-auto mb-4"
            />
            <h1 className="text-xl font-bold text-text-primary">
              {preview.name}
            </h1>
            {preview.member_count != null && (
              <div className="mt-2 flex items-center justify-center gap-1 text-sm text-text-secondary">
                <Users className="h-4 w-4" />
                <span>{preview.member_count} members</span>
              </div>
            )}
            {preview.requires_approval && (
              <p className="mt-2 text-xs text-text-secondary">
                Joining requires admin approval.
              </p>
            )}

            <button
              type="button"
              onClick={() => joinMutation.mutate()}
              disabled={joinMutation.isPending}
              className="mt-6 w-full rounded-panel bg-primary py-2.5 font-semibold text-white hover:bg-primary-hover disabled:opacity-50"
            >
              {joinMutation.isPending ? "Joining…" : "Join Group"}
            </button>
            <button
              type="button"
              onClick={() => router.push("/")}
              className="mt-3 w-full text-sm text-text-secondary underline"
            >
              Maybe later
            </button>
          </>
        )}
      </div>
    </div>
  );
}
