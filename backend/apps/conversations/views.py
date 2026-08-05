"""
Conversation and messaging REST API views.

FIX LOW-5: disappearing_ttl_seconds validated against VALID_DISAPPEARING_TTLS.
FIX MED-7: delete broadcasts only for for_everyone=True.
"""
from __future__ import annotations
import logging
from django.db.models import Count, Prefetch
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounts.models import User
from apps.core.utils import InvalidQueryParamError, parse_positive_int_param
from apps.conversations.models import Conversation, ConversationMembership
from apps.conversations.serializers import serialize_conversation_list, serialize_message
from apps.conversations.services import (
    VALID_DISAPPEARING_TTLS, clear_conversation_history, delete_message, edit_message,
    get_conversation_for_user, get_or_create_private_conversation,
    mark_messages_read, pin_message, remove_reaction, send_message, toggle_reaction, unpin_message,
)
from apps.core.exceptions import (
    ConversationNotFoundError, UserNotFoundError,
)
from apps.messaging.models import Message, MessageDelivery, PinnedMessage

logger = logging.getLogger("samvad.conversations.views")


class ConversationListView(APIView):
    """GET /conversations — inbox. FIX LOW-3: uses prefetched data to avoid N+1."""

    def get(self, request):
        # FIX LOW-3: single query with annotations and prefetch for all conversation data.
        memberships = (
            ConversationMembership.objects
            .select_related(
                "conversation__last_message__sender",
                "conversation__group",
            )
            .prefetch_related(
                Prefetch(
                    "conversation__memberships",
                    queryset=ConversationMembership.objects
                        .select_related("user__profile")
                        .filter(is_active=True),
                    to_attr="prefetched_members",
                )
            )
            .filter(user=request.user, is_active=True)
            .order_by("-conversation__updated_at")
        )

        # Batch-fetch unread counts in one query.
        conv_ids = [m.conversation_id for m in memberships]
        unread_map = dict(
            MessageDelivery.objects
            .filter(
                message__conversation_id__in=conv_ids,
                recipient=request.user,
                status__in=["sent", "delivered"],
            )
            .values("message__conversation_id")
            .annotate(n=Count("id"))
            .values_list("message__conversation_id", "n")
        )

        items = [
            serialize_conversation_list(m, request.user, unread_map.get(m.conversation_id, 0))
            for m in memberships
        ]
        return Response({"items": items, "meta": {"count": len(items)}})


class ConversationCreateView(APIView):
    """POST /conversations — start a private conversation."""

    def post(self, request):
        participant_id = request.data.get("participant_id")
        if not participant_id:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "participant_id required.", "details": {}, "request_id": request.request_id}}, status=400)
        try:
            other_user = User.objects.get(id=participant_id, is_active=True)
        except User.DoesNotExist:
            raise UserNotFoundError()

        conv, created = get_or_create_private_conversation(request.user, other_user)
        membership = ConversationMembership.objects.select_related("conversation__group").get(
            conversation=conv, user=request.user
        )
        return Response(
            serialize_conversation_list(membership, request.user, 0),
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ConversationDetailView(APIView):
    """GET /conversations/{id}."""

    def get(self, request, conv_id):
        membership = get_conversation_for_user(conv_id, request.user)
        unread = MessageDelivery.objects.filter(
            message__conversation=membership.conversation,
            recipient=request.user,
            status__in=["sent", "delivered"],
        ).count()
        return Response(serialize_conversation_list(membership, request.user, unread))


class ConversationSettingsView(APIView):
    """PATCH /conversations/{id}/settings."""

    def patch(self, request, conv_id):
        from django.utils import timezone as tz
        from datetime import timedelta
        membership = get_conversation_for_user(conv_id, request.user)
        data = request.data

        if "muted_all" in data:
            membership.muted_all = bool(data["muted_all"])
        if "muted_until_hours" in data:
            hours = int(data["muted_until_hours"])
            membership.muted_until = tz.now() + timedelta(hours=hours) if hours > 0 else None
        if "archived" in data:
            membership.archived_at = tz.now() if data["archived"] else None
        if "pinned" in data:
            membership.pinned_at = tz.now() if data["pinned"] else None
        if "notification_level" in data:
            level = data["notification_level"]
            if level not in {"all", "mentions", "none"}:
                return Response({"error": {"code": "ERR-VALIDATION", "message": "Invalid notification_level.", "details": {}, "request_id": request.request_id}}, status=400)
            membership.notification_level = level

        # FIX LOW-5: Only accept whitelisted TTL values.
        if "disappearing_ttl_seconds" in data:
            ttl = data["disappearing_ttl_seconds"]
            if ttl is None:
                membership.disappearing_ttl_seconds = None
            elif int(ttl) not in VALID_DISAPPEARING_TTLS:
                return Response({"error": {
                    "code": "ERR-VALIDATION",
                    "message": f"disappearing_ttl_seconds must be one of {sorted(VALID_DISAPPEARING_TTLS)} or null.",
                    "details": {}, "request_id": request.request_id,
                }}, status=400)
            else:
                membership.disappearing_ttl_seconds = int(ttl)

        membership.save()
        return Response({"ok": True})


class ClearHistoryView(APIView):
    """
    POST /conversations/{id}/clear — clear the caller's own message history
    for this conversation (self-only, does not affect other members).

    FIX QA-D26 (post-QA-pass correction): the frontend has had a working
    "Clear chat history" button calling this exact route since at least the
    commit tagged "FIX #9" in ChatView.tsx's own comments -- that fix made
    the button actually issue the API call instead of only clearing local
    UI state, but the route it calls has never existed on the backend at
    all until now.
    """

    def post(self, request, conv_id):
        clear_conversation_history(conv_id, request.user)
        return Response(status=204)


class MessageListView(APIView):
    """GET /conversations/{id}/messages — paginated message history."""

    PAGE_SIZE = 50

    def get(self, request, conv_id):
        membership = get_conversation_for_user(conv_id, request.user)
        before_clock = request.query_params.get("before_cursor")
        try:
            limit = parse_positive_int_param(
                request.query_params.get("limit"), default=self.PAGE_SIZE, max_value=100
            )
        except InvalidQueryParamError as exc:
            return Response({"error": {"code": "ERR-VALIDATION", "message": str(exc), "details": {}, "request_id": request.request_id}}, status=400)

        # FIX QA-D27 (post-QA-pass correction): `deleted_at` (set by
        # delete_message(for_everyone=False), a.k.a. "delete for me") was
        # previously written to the database but never checked by any
        # query or serializer -- the message remained fully visible, with
        # full content, to literally everyone including the sender who
        # invoked "delete for me". Only the message's own sender can ever
        # set deleted_at (see delete_message()'s `sender=sender` ownership
        # filter), so the correct fix is to hide it from *that same
        # sender's* own subsequent listings -- not from other members, who
        # were never supposed to be affected by a local delete in the
        # first place (see FIX MED-7 above).
        qs = (
            Message.objects
            .select_related("sender__profile", "reply_to__sender")
            .prefetch_related("media_attachments", "reactions")
            .filter(conversation_id=conv_id, deleted_for_all=False)
            .exclude(deleted_at__isnull=False, sender=request.user)
            .order_by("-lamport_clock")
        )
        # FIX QA-D26: hide everything at/before this member's "clear
        # history" watermark, if they've ever cleared their view.
        if membership.cleared_before_clock is not None:
            qs = qs.filter(lamport_clock__gt=membership.cleared_before_clock)
        if before_clock:
            try:
                qs = qs.filter(lamport_clock__lt=int(before_clock))
            except ValueError:
                pass

        messages    = list(qs[:limit])
        next_cursor = str(messages[-1].lamport_clock) if len(messages) == limit else None
        return Response({
            "items": [serialize_message(m, request.user) for m in messages],
            "meta":  {"next_cursor": next_cursor, "has_more": next_cursor is not None, "count": len(messages)},
        })


class MessageSendView(APIView):
    """POST /conversations/{id}/messages/send."""

    def post(self, request, conv_id):
        try:
            conv = Conversation.objects.get(id=conv_id)
        except Conversation.DoesNotExist:
            raise ConversationNotFoundError()

        data = request.data
        msg_type        = data.get("type", "text")
        content         = data.get("content")
        idempotency_key = data.get("idempotency_key", "")

        if not idempotency_key:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "idempotency_key required.", "details": {}, "request_id": request.request_id}}, status=400)
        if msg_type not in {c.value for c in Message.Type}:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "Invalid message type.", "details": {}, "request_id": request.request_id}}, status=400)

        msg = send_message(
            conversation    = conv,
            sender          = request.user,
            message_type    = msg_type,
            content         = content,
            idempotency_key = idempotency_key,
            reply_to_id     = data.get("reply_to_id"),
            media_ids       = data.get("media_ids", []),
            metadata        = data.get("metadata"),
        )
        _broadcast_new_message(msg)
        return Response(serialize_message(msg, request.user), status=status.HTTP_201_CREATED)


class MessageDetailView(APIView):
    """PATCH/DELETE /conversations/{conv_id}/messages/{msg_id}."""

    def patch(self, request, conv_id, msg_id):
        get_conversation_for_user(conv_id, request.user)
        new_content = request.data.get("content")
        if not new_content:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "content required.", "details": {}, "request_id": request.request_id}}, status=400)
        msg = edit_message(msg_id, request.user, new_content, conversation_id=conv_id)
        _broadcast_message_edit(msg)
        return Response(serialize_message(msg, request.user))

    def delete(self, request, conv_id, msg_id):
        get_conversation_for_user(conv_id, request.user)
        for_everyone = str(request.query_params.get("for_everyone", "false")).lower() == "true"
        delete_message(msg_id, request.user, for_everyone, conversation_id=conv_id)
        # FIX MED-7: only broadcast if visible to everyone.
        if for_everyone:
            _broadcast_message_deleted(conv_id, msg_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReactionView(APIView):
    """
    POST /conversations/{id}/messages/{msg_id}/reactions — add/toggle a reaction.
    DELETE /conversations/{id}/messages/{msg_id}/reactions — remove own reaction.

    FIX QA-D3 (post-QA-pass correction): the frontend's `removeReaction()`
    has always called DELETE on this path; only POST was ever implemented.
    POST-with-the-same-emoji already removes a reaction (see
    services.toggle_reaction), but that requires the caller to know their
    own current emoji, which `removeReaction()`'s signature doesn't take —
    so a real DELETE is added here rather than pushing that requirement
    back onto the frontend.
    """

    def post(self, request, conv_id, msg_id):
        get_conversation_for_user(conv_id, request.user)
        emoji = request.data.get("emoji", "")
        if not emoji or len(emoji) > 10:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "Valid emoji required.", "details": {}, "request_id": request.request_id}}, status=400)
        result = toggle_reaction(msg_id, request.user, emoji, conversation_id=conv_id)
        _broadcast_reaction(conv_id, msg_id, request.user, result)
        return Response(result)

    def delete(self, request, conv_id, msg_id):
        get_conversation_for_user(conv_id, request.user)
        result = remove_reaction(msg_id, request.user, conversation_id=conv_id)
        _broadcast_reaction(conv_id, msg_id, request.user, result)
        return Response(result)


class ReadReceiptView(APIView):
    """POST /conversations/{id}/messages/read."""

    def post(self, request, conv_id):
        up_to = request.data.get("up_to_message_id")
        if not up_to:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "up_to_message_id required.", "details": {}, "request_id": request.request_id}}, status=400)
        count = mark_messages_read(conv_id, request.user, up_to)
        return Response({"updated": count})


class PinnedMessageListView(APIView):
    """GET /conversations/{id}/pinned."""

    def get(self, request, conv_id):
        get_conversation_for_user(conv_id, request.user)
        pinned = PinnedMessage.objects.select_related("message__sender").filter(
            conversation_id=conv_id
        ).order_by("-pinned_at")
        return Response({"items": [
            {"id": str(p.id), "message": serialize_message(p.message, request.user),
             "pinned_by": str(p.pinned_by_id), "pinned_at": p.pinned_at.isoformat()}
            for p in pinned
        ]})


class PinMessageView(APIView):
    """POST/DELETE /conversations/{id}/messages/{msg_id}/pin."""

    def post(self, request, conv_id, msg_id):
        pinned = pin_message(conv_id, msg_id, request.user)
        return Response({"pinned_id": str(pinned.id)}, status=status.HTTP_201_CREATED)

    def delete(self, request, conv_id, msg_id):
        unpin_message(conv_id, msg_id, request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Channel layer broadcast helpers
# ---------------------------------------------------------------------------

def _broadcast_new_message(msg: Message) -> None:
    _group_send(f"conv_{msg.conversation_id}", {
        "type": "new_message",
        "message_id":      str(msg.id),
        "conversation_id": str(msg.conversation_id),
        "sender_id":       str(msg.sender_id),
        "lamport_clock":   msg.lamport_clock,
    })


def _broadcast_message_edit(msg: Message) -> None:
    _group_send(f"conv_{msg.conversation_id}", {
        "type":      "message_edited",
        "message_id": str(msg.id),
        "content":    msg.content,
        "edited_at":  msg.edited_at.isoformat() if msg.edited_at else None,
    })


def _broadcast_message_deleted(conv_id, msg_id) -> None:
    _group_send(f"conv_{conv_id}", {
        "type":            "message_deleted",
        "message_id":      str(msg_id),
        "conversation_id": str(conv_id),
    })


def _broadcast_reaction(conv_id, msg_id, user, result) -> None:
    _group_send(f"conv_{conv_id}", {
        "type":       "reaction",
        "message_id": str(msg_id),
        "user_id":    str(user.id),
        **result,
    })


def _group_send(group: str, payload: dict) -> None:
    try:
        from channels.layers import get_channel_layer
        from asgiref.sync import async_to_sync
        layer = get_channel_layer()
        if layer:
            async_to_sync(layer.group_send)(group, payload)
    except Exception as exc:
        logger.warning("Channel broadcast failed for %s: %s", group, exc)
