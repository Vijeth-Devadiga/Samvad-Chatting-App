"""
Group management views.

FIX HIGH-5: GroupAddMemberView now checks Block in both directions before
            adding a member, preventing forced-add to circumvent blocks.
"""
from __future__ import annotations
import logging
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounts.models import User
from apps.contacts.models import Block
from apps.conversations.models import Conversation, ConversationMembership
from apps.core.exceptions import (
    GroupFullError, GroupNotFoundError, InsufficientGroupPermissionsError,
    InvalidInviteLinkError, NotConversationMemberError, UserNotFoundError,
)
from apps.groups.models import Group, GroupJoinRequest
from apps.privacy.models import PrivacySettings, Visibility

logger = logging.getLogger("samvad.groups")


def _get_group_membership(group: Group, user) -> ConversationMembership:
    try:
        return ConversationMembership.objects.get(
            conversation=group.conversation, user=user, is_active=True
        )
    except ConversationMembership.DoesNotExist:
        raise NotConversationMemberError()


def _require_admin(group: Group, user) -> ConversationMembership:
    m = _get_group_membership(group, user)
    if m.role == ConversationMembership.Role.MEMBER:
        raise InsufficientGroupPermissionsError()
    return m


def _serialize_group(group: Group, viewer) -> dict:
    conv = group.conversation
    membership = ConversationMembership.objects.filter(
        conversation=conv, user=viewer, is_active=True
    ).first()
    return {
        "id":                        str(conv.id),
        "type":                      "group",
        "name":                      group.name,
        "description":               group.description,
        "avatar_url":                group.avatar_url,
        "avatar_thumb_url":          group.avatar_thumb_url,
        "member_count":              conv.memberships.filter(is_active=True).count(),
        "member_limit":              group.member_limit,
        "created_by":                str(group.created_by_id),
        "created_at":                group.created_at.isoformat(),
        "only_admins_can_send":      group.only_admins_can_send,
        "only_admins_can_edit_info": group.only_admins_can_edit_info,
        "approval_required_to_join": group.approval_required_to_join,
        "viewer_role":               membership.role if membership else None,
        "invite_link": (
            f"/join/{group.invite_link_token}"
            if group.invite_link_active and group.invite_link_token else None
        ),
    }


class GroupCreateView(APIView):
    """POST /groups — create a new group."""

    def post(self, request):
        data = request.data
        name = str(data.get("name", "")).strip()
        if not name or len(name) > 100:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "name (1–100 chars) required.", "details": {}, "request_id": request.request_id}}, status=400)

        participant_ids = data.get("participant_ids", [])
        if not isinstance(participant_ids, list):
            participant_ids = []

        with transaction.atomic():
            conv  = Conversation.objects.create(type=Conversation.Type.GROUP)
            group = Group.objects.create(
                conversation             = conv,
                name                     = name,
                description              = data.get("description"),
                created_by               = request.user,
                only_admins_can_send     = bool(data.get("only_admins_can_send", False)),
                only_admins_can_edit_info= bool(data.get("only_admins_can_edit_info", False)),
                approval_required_to_join= bool(data.get("approval_required_to_join", False)),
            )

            memberships = [ConversationMembership(
                conversation=conv,
                user=request.user,
                role=ConversationMembership.Role.OWNER,
            )]

            for pid in participant_ids[:999]:
                try:
                    u = User.objects.get(id=pid, is_active=True)
                except User.DoesNotExist:
                    continue
                if str(u.id) == str(request.user.id):
                    continue
                # FIX HIGH-5: skip blocked users at creation time too.
                if Block.objects.filter(
                    Q(blocker=u, blocked=request.user) | Q(blocker=request.user, blocked=u)
                ).exists():
                    continue
                memberships.append(ConversationMembership(
                    conversation=conv, user=u, role=ConversationMembership.Role.MEMBER
                ))

            ConversationMembership.objects.bulk_create(memberships)

        group.generate_invite_token()
        return Response(_serialize_group(group, request.user), status=status.HTTP_201_CREATED)


class GroupDetailView(APIView):
    """GET /groups/{id}."""

    def get(self, request, group_id):
        try:
            group = Group.objects.select_related("conversation", "created_by").get(
                conversation_id=group_id
            )
        except Group.DoesNotExist:
            raise GroupNotFoundError()
        _get_group_membership(group, request.user)
        return Response(_serialize_group(group, request.user))


class GroupUpdateView(APIView):
    """PATCH /groups/{id} — update name/description/settings (admin only)."""

    def patch(self, request, group_id):
        try:
            group = Group.objects.select_related("conversation").get(conversation_id=group_id)
        except Group.DoesNotExist:
            raise GroupNotFoundError()

        m = _get_group_membership(group, request.user)
        if group.only_admins_can_edit_info and m.role == ConversationMembership.Role.MEMBER:
            raise InsufficientGroupPermissionsError()

        data = request.data
        if "name" in data:
            group.name = str(data["name"])[:100]
        if "description" in data:
            group.description = str(data["description"])[:500] if data["description"] else None
        if "only_admins_can_send" in data:
            _require_admin(group, request.user)
            group.only_admins_can_send = bool(data["only_admins_can_send"])
        if "only_admins_can_edit_info" in data:
            _require_admin(group, request.user)
            group.only_admins_can_edit_info = bool(data["only_admins_can_edit_info"])
        if "approval_required_to_join" in data:
            _require_admin(group, request.user)
            group.approval_required_to_join = bool(data["approval_required_to_join"])

        group.save()
        return Response(_serialize_group(group, request.user))


class GroupMemberListView(APIView):
    """GET /groups/{id}/members."""

    def get(self, request, group_id):
        try:
            group = Group.objects.get(conversation_id=group_id)
        except Group.DoesNotExist:
            raise GroupNotFoundError()
        _get_group_membership(group, request.user)
        members = ConversationMembership.objects.select_related(
            "user__profile"
        ).filter(conversation_id=group_id, is_active=True).order_by("joined_at")
        return Response({"members": [
            {
                "user_id":         str(m.user_id),
                "full_name":       m.user.full_name,
                "username":        m.user.username,
                "avatar_thumb_url":getattr(getattr(m.user, "profile", None), "avatar_thumb_url", None),
                "role":            m.role,
                "joined_at":       m.joined_at.isoformat(),
            }
            for m in members
        ], "count": members.count()})


class GroupAddMemberView(APIView):
    """
    POST /groups/{id}/members/add — add members.

    FIX HIGH-5: Checks Block relationship in both directions before adding.
    An admin cannot force-add a user who has blocked them (or whom they have
    blocked), preventing block circumvention via groups.
    """

    def post(self, request, group_id):
        try:
            group = Group.objects.get(conversation_id=group_id)
        except Group.DoesNotExist:
            raise GroupNotFoundError()

        _get_group_membership(group, request.user)
        user_ids = request.data.get("user_ids", [])

        current_count = ConversationMembership.objects.filter(
            conversation_id=group_id, is_active=True
        ).count()

        added = []
        for uid in user_ids:
            if current_count >= group.member_limit:
                raise GroupFullError()
            try:
                u = User.objects.get(id=uid, is_active=True)
            except User.DoesNotExist:
                continue

            # FIX HIGH-5: block check in both directions.
            if Block.objects.filter(
                Q(blocker=u, blocked=request.user) | Q(blocker=request.user, blocked=u)
            ).exists():
                continue

            # Privacy: groups_add_permission.
            try:
                ps = u.privacy_settings
                if ps.groups_add_permission == Visibility.NOBODY:
                    continue
                if ps.groups_add_permission == Visibility.CONTACTS:
                    from apps.contacts.models import Contact
                    if not Contact.objects.filter(owner=u, contact_user=request.user).exists():
                        continue
            except Exception:
                pass

            _, created = ConversationMembership.objects.get_or_create(
                conversation_id=group_id,
                user=u,
                defaults={"role": ConversationMembership.Role.MEMBER, "is_active": True},
            )
            if created:
                current_count += 1
                added.append(str(u.id))

        return Response({"added": added, "count": len(added)})


class GroupRemoveMemberView(APIView):
    """DELETE /groups/{id}/members/{user_id} — remove or leave."""

    def delete(self, request, group_id, user_id):
        try:
            group = Group.objects.get(conversation_id=group_id)
        except Group.DoesNotExist:
            raise GroupNotFoundError()

        requester_m = _get_group_membership(group, request.user)
        is_self     = str(user_id) == str(request.user.id)

        if not is_self and requester_m.role == ConversationMembership.Role.MEMBER:
            raise InsufficientGroupPermissionsError()

        try:
            target_m = ConversationMembership.objects.get(
                conversation_id=group_id, user_id=user_id, is_active=True
            )
        except ConversationMembership.DoesNotExist:
            raise UserNotFoundError(detail="Member not found.")

        if (target_m.role == ConversationMembership.Role.OWNER
                and requester_m.role != ConversationMembership.Role.OWNER):
            raise InsufficientGroupPermissionsError()

        target_m.is_active = False
        target_m.left_at   = timezone.now()
        target_m.save(update_fields=["is_active", "left_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class GroupPromoteView(APIView):
    """PATCH /groups/{id}/members/{user_id}/role — change role (owner only)."""

    def patch(self, request, group_id, user_id):
        try:
            group = Group.objects.get(conversation_id=group_id)
        except Group.DoesNotExist:
            raise GroupNotFoundError()

        requester = _get_group_membership(group, request.user)
        if requester.role != ConversationMembership.Role.OWNER:
            raise InsufficientGroupPermissionsError()

        new_role = request.data.get("role")
        if new_role not in {ConversationMembership.Role.MEMBER, ConversationMembership.Role.ADMIN}:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "role must be 'member' or 'admin'.", "details": {}, "request_id": request.request_id}}, status=400)

        try:
            m = ConversationMembership.objects.get(
                conversation_id=group_id, user_id=user_id, is_active=True
            )
        except ConversationMembership.DoesNotExist:
            raise UserNotFoundError(detail="Member not found.")

        m.role = new_role
        m.save(update_fields=["role"])
        return Response({"user_id": str(user_id), "role": new_role})


class GroupInviteLinkView(APIView):
    """GET/POST /groups/{id}/invite-link."""

    def get(self, request, group_id):
        try:
            group = Group.objects.get(conversation_id=group_id)
        except Group.DoesNotExist:
            raise GroupNotFoundError()
        _require_admin(group, request.user)
        return Response({
            "invite_link": f"/join/{group.invite_link_token}" if group.invite_link_active else None,
            "active":      group.invite_link_active,
        })

    def post(self, request, group_id):
        try:
            group = Group.objects.get(conversation_id=group_id)
        except Group.DoesNotExist:
            raise GroupNotFoundError()
        _require_admin(group, request.user)
        token = group.generate_invite_token()
        return Response({"invite_link": f"/join/{token}", "token": token})


class GroupJoinByInviteView(APIView):
    """POST /groups/join/{token} — join via invite link."""

    def post(self, request, token):
        try:
            group = Group.objects.select_related("conversation").get(
                invite_link_token=token, invite_link_active=True
            )
        except Group.DoesNotExist:
            raise InvalidInviteLinkError()

        count = ConversationMembership.objects.filter(
            conversation=group.conversation, is_active=True
        ).count()
        if count >= group.member_limit:
            raise GroupFullError()

        if group.approval_required_to_join:
            req, _ = GroupJoinRequest.objects.get_or_create(
                group=group,
                user=request.user,
                defaults={"status": GroupJoinRequest.Status.PENDING},
            )
            return Response({"status": "pending_approval", "request_id": str(req.id)})

        _, created = ConversationMembership.objects.get_or_create(
            conversation=group.conversation,
            user=request.user,
            defaults={"role": ConversationMembership.Role.MEMBER, "is_active": True},
        )
        return Response({"group_id": str(group.conversation_id), "joined": created})
