"""
Conversation and message serializers.
FIX LOW-3: serialize_conversation_list accepts pre-fetched members and
a pre-computed unread count, so the caller (ConversationListView) can
batch all per-item queries before the loop begins.
"""
from __future__ import annotations


def serialize_conversation_list(membership, viewer, unread_count: int = 0) -> dict:
    """
    Build a conversation list-item dict.

    FIX LOW-3: Uses `conversation.prefetched_members` (set by the view's
    Prefetch) instead of running a fresh SELECT per conversation.
    Accepts the pre-computed `unread_count` to avoid an extra COUNT query.
    """
    conv     = membership.conversation
    last_msg = conv.last_message

    # Resolve other participant for private conversations from prefetched data.
    other_user  = None
    group_info  = None
    all_members = getattr(conv, "prefetched_members", None)

    if conv.type == "private":
        if all_members is not None:
            others = [m for m in all_members if str(m.user_id) != str(viewer.id)]
        else:
            from apps.conversations.models import ConversationMembership
            others = list(
                ConversationMembership.objects.select_related("user__profile")
                .filter(conversation=conv, is_active=True)
                .exclude(user=viewer)
            )
        if others:
            u = others[0].user
            other_user = {
                "id":              str(u.id),
                "full_name":       u.full_name,
                "username":        u.username,
                "avatar_thumb_url":getattr(getattr(u, "profile", None), "avatar_thumb_url", None),
            }

    if conv.type == "group":
        try:
            g           = conv.group
            member_count = len(all_members) if all_members is not None else conv.memberships.filter(is_active=True).count()
            group_info  = {
                "name":             g.name,
                "avatar_thumb_url": g.avatar_thumb_url,
                "member_count":     member_count,
            }
        except Exception:
            pass

    return {
        "id":                str(conv.id),
        "type":              conv.type,
        "other_user":        other_user,
        "group":             group_info,
        "last_message":      _preview(last_msg) if last_msg else None,
        "unread_count":      unread_count,
        "updated_at":        conv.updated_at.isoformat(),
        "is_muted":          membership.is_muted,
        "is_archived":       membership.is_archived,
        "is_pinned":         membership.is_pinned,
        "notification_level":membership.notification_level,
    }


def _preview(msg) -> dict:
    return {
        "id":              str(msg.id),
        "type":            msg.type,
        "content":         None if msg.deleted_for_all else (msg.content or ""),
        "sender_id":       str(msg.sender_id),
        "created_at":      msg.created_at.isoformat(),
        "deleted_for_all": msg.deleted_for_all,
    }


def serialize_message(msg, viewer) -> dict:
    """Full message serialization with delivery status and attachments."""
    from apps.messaging.models import MessageDelivery

    delivery_status = None
    if str(msg.sender_id) == str(viewer.id):
        deliveries = list(msg.deliveries.all())
        statuses   = {d.status for d in deliveries}
        if MessageDelivery.Status.READ      in statuses: delivery_status = "read"
        elif MessageDelivery.Status.DELIVERED in statuses: delivery_status = "delivered"
        elif MessageDelivery.Status.SENT    in statuses: delivery_status = "sent"
        else:                                             delivery_status = "pending"
    else:
        try:
            d = msg.deliveries.get(recipient=viewer)
            delivery_status = d.status
        except MessageDelivery.DoesNotExist:
            delivery_status = None

    reactions: dict[str, list[str]] = {}
    for r in msg.reactions.all():
        reactions.setdefault(r.emoji, []).append(str(r.user_id))

    attachments = [
        {
            "id":                str(a.id),
            "file_name":         a.file_name,
            "mime_type":         a.mime_type,
            "file_size":         a.file_size,
            "cdn_url":           a.cdn_url,
            "thumb_url":         a.thumb_url,
            "width":             a.width,
            "height":            a.height,
            "duration_ms":       a.duration_ms,
            "processing_status": a.processing_status,
        }
        for a in msg.media_attachments.all()
    ]

    return {
        "id":              str(msg.id),
        "conversation_id": str(msg.conversation_id),
        "sender_id":       str(msg.sender_id),
        "type":            msg.type,
        "content":         None if msg.deleted_for_all else msg.content,
        "is_deleted":      msg.deleted_for_all,
        "is_edited":       msg.is_edited,
        "edited_at":       msg.edited_at.isoformat() if msg.edited_at else None,
        "reply_to_id":     str(msg.reply_to_id) if msg.reply_to_id else None,
        "is_forwarded":    msg.is_forwarded,
        "created_at":      msg.created_at.isoformat(),
        "expires_at":      msg.expires_at.isoformat() if msg.expires_at else None,
        "lamport_clock":   msg.lamport_clock,
        "delivery_status": delivery_status,
        "reactions":       reactions,
        "attachments":     attachments,
        "metadata":        msg.metadata,
    }
