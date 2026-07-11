import { apiClient, unwrap } from "@/lib/api/client";

/** POST /groups — create a new group. */
export async function createGroup(body: {
  name: string;
  description?: string | null;
  member_ids: string[];
}) {
  const result = await apiClient.POST("/groups", { body });
  return unwrap(result);
}

/** GET /groups/{id} — get group detail. */
export async function getGroup(id: string) {
  const result = await apiClient.GET("/groups/{id}", {
    params: { path: { id } },
  });
  return unwrap(result);
}

/** PATCH /groups/{id} — update group info (name, description, avatar). Admin required. */
export async function updateGroup(
  id: string,
  body: {
    name?: string;
    description?: string | null;
    avatar_media_id?: string | null;
  },
) {
  const result = await apiClient.PATCH("/groups/{id}", {
    params: { path: { id } },
    body,
  });
  return unwrap(result);
}

/** DELETE /groups/{id} — dissolve group. Owner only. */
export async function deleteGroup(id: string) {
  await apiClient.DELETE("/groups/{id}", { params: { path: { id } } });
}

/** GET /groups/{id}/members — list group members. */
export async function getGroupMembers(id: string) {
  const result = await apiClient.GET("/groups/{id}/members", {
    params: { path: { id } },
  });
  return unwrap(result);
}

/** POST /groups/{id}/members — add members (field: member_ids). Admin required. */
export async function addGroupMembers(id: string, memberIds: string[]) {
  const result = await apiClient.POST("/groups/{id}/members", {
    params: { path: { id } },
    body: { member_ids: memberIds },
  });
  return unwrap(result);
}

/** DELETE /groups/{id}/members/{user_id} — remove member. Admin required. */
export async function removeGroupMember(groupId: string, userId: string) {
  await apiClient.DELETE("/groups/{id}/members/{user_id}", {
    params: { path: { id: groupId, user_id: userId } },
  });
}

/** PATCH /groups/{id}/members/{user_id}/role — promote/demote member. Owner required. */
export async function setGroupMemberRole(
  groupId: string,
  userId: string,
  role: "admin" | "member",
) {
  await apiClient.PATCH("/groups/{id}/members/{user_id}/role", {
    params: { path: { id: groupId, user_id: userId } },
    body: { role },
  });
}

/** GET /groups/{id}/invite-link — get or generate invite link. */
export async function getInviteLink(groupId: string) {
  const result = await apiClient.GET("/groups/{id}/invite-link", {
    params: { path: { id: groupId } },
  });
  return unwrap(result);
}

/** POST /groups/{id}/invite-link/reset — reset invite link token. */
export async function resetInviteLink(groupId: string) {
  const result = await apiClient.POST("/groups/{id}/invite-link/reset", {
    params: { path: { id: groupId } },
  });
  return unwrap(result);
}

/** GET /groups/join/{token} — preview group by invite token. */
export async function previewGroupInvite(token: string) {
  const result = await apiClient.GET("/groups/join/{token}", {
    params: { path: { token } },
  });
  return unwrap(result);
}

/** POST /groups/join/{token} — join a group via invite link. */
export async function joinGroupByInvite(token: string) {
  const result = await apiClient.POST("/groups/join/{token}", {
    params: { path: { token } },
  });
  return unwrap(result);
}

/** PATCH /groups/{id}/settings — update group settings. Admin required. */
export async function updateGroupSettings(
  groupId: string,
  body: {
    only_admins_can_send?: boolean;
    only_admins_can_edit_info?: boolean;
    join_approval_required?: boolean;
    link_enabled?: boolean;
  },
) {
  const result = await apiClient.PATCH("/groups/{id}/settings", {
    params: { path: { id: groupId } },
    body,
  });
  return unwrap(result);
}
