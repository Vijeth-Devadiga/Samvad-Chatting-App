import { apiClient, unwrap } from "@/lib/api/client";

/**
 * POST /groups/ — create a new group.
 * FIX QA-D1 (post-QA-pass correction): was calling "/groups" (no trailing
 * slash) -- see src/lib/api/contacts.ts::getContacts for the full
 * explanation (same APPEND_SLASH root cause).
 */
export async function createGroup(body: {
  name: string;
  description?: string | null;
  member_ids: string[];
}) {
  const result = await apiClient.POST("/groups/", { body });
  return unwrap(result);
}

/** GET /groups/{id} — get group detail. */
export async function getGroup(id: string) {
  const result = await apiClient.GET("/groups/{id}", {
    params: { path: { id } },
  });
  return unwrap(result);
}

/**
 * PATCH /groups/{id}/update — update group info (name, description, avatar).
 * FIX QA-D17 (post-QA-pass correction): path was "/groups/{id}" (matching a
 * stale docstring on the backend view itself, which also says "PATCH
 * /groups/{id}" despite being registered at "/groups/{id}/update" in
 * apps/groups/urls.py). Every group name/description edit from the UI was
 * a live 404.
 */
export async function updateGroup(
  id: string,
  body: {
    name?: string;
    description?: string | null;
    avatar_media_id?: string | null;
  },
) {
  const result = await apiClient.PATCH("/groups/{id}/update", {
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

/**
 * POST /groups/{id}/members/add — add members (field: member_ids). Admin required.
 * FIX QA-D18 (post-QA-pass correction): path was "/groups/{id}/members"
 * (GET-only on the backend, for listing); the add-members route is
 * "/groups/{id}/members/add" (see apps/groups/urls.py).
 */
export async function addGroupMembers(id: string, memberIds: string[]) {
  const result = await apiClient.POST("/groups/{id}/members/add", {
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

/**
 * Reset (regenerate) a group's invite link token.
 * FIX QA-D19 (post-QA-pass correction): was calling
 * "POST /groups/{id}/invite-link/reset", which has never existed --
 * `POST /groups/{id}/invite-link` (the same path getInviteLink() GETs) IS
 * the regenerate action on the backend (see apps/groups/views.py
 * GroupInviteLinkView.post). There is no separate "/reset" sub-path.
 */
export async function resetInviteLink(groupId: string) {
  const result = await apiClient.POST("/groups/{id}/invite-link", {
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

/**
 * PATCH /groups/{id}/update — update group settings. Admin required.
 * FIX QA-D17 (post-QA-pass correction): path was "/groups/{id}/settings",
 * which has never existed as a separate route -- the backend's single
 * "/groups/{id}/update" endpoint (GroupUpdateView.patch) already accepts
 * both info fields (name/description) and these settings fields
 * (only_admins_can_send etc.) in one PATCH. Pointed at the same endpoint
 * updateGroup() uses, since that's what actually exists.
 *
 * FIX QA-D20 (post-QA-pass correction): the request body's field name was
 * also wrong -- `join_approval_required` doesn't exist on the Group model
 * or the view, which reads `approval_required_to_join` (see
 * apps/groups/models.py / GroupUpdateView.patch). Even with the path fixed,
 * this call would have silently no-op'd on that one field (unrecognized
 * keys are just ignored by the view rather than rejected) while still
 * returning 200, making the bug easy to miss in manual testing. `link_enabled`
 * has no backend equivalent at all in this endpoint -- invite links are
 * enabled/disabled via the dedicated invite-link generate/regenerate flow
 * (`invite_link_active` on the Group model), not a toggle here -- so it's
 * dropped rather than silently sent and ignored.
 */
export async function updateGroupSettings(
  groupId: string,
  body: {
    only_admins_can_send?: boolean;
    only_admins_can_edit_info?: boolean;
    join_approval_required?: boolean;
    link_enabled?: boolean;
  },
) {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars -- link_enabled is intentionally discarded here, see docstring above
  const { join_approval_required, link_enabled: _unused, ...rest } = body;
  const result = await apiClient.PATCH("/groups/{id}/update", {
    params: { path: { id: groupId } },
    body: {
      ...rest,
      ...(join_approval_required !== undefined
        ? { approval_required_to_join: join_approval_required }
        : {}),
    },
  });
  return unwrap(result);
}
