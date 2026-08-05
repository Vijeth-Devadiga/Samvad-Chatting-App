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

    # FIX QA-D36 (post-QA-pass correction): ChatHeader.tsx (and the
    # conversation list item component) have always read `conv.display_name`
    # and `conv.avatar_thumb_url` directly off this object -- confirmed live,
    # in a real browser: opening any conversation crashed with "Cannot read
    # properties of undefined (reading 'trim')" inside Avatar's initials()
    # helper, because `name={conv.display_name}` was passing `undefined`
    # (this response never had a top-level display_name or avatar_thumb_url
    # field, only the nested other_user.full_name / group.name). Computing
    # "what do we call this thread" here, once, server-side, is also just a
    # better place for that logic than duplicating it in every frontend
    # component that renders a conversation.
    if conv.type == "group":
        display_name      = group_info["name"] if group_info else "Group"
        display_avatar    = group_info["avatar_thumb_url"] if group_info else None
    else:
        display_name      = other_user["full_name"] if other_user else "Unknown"
        display_avatar    = other_user["avatar_thumb_url"] if other_user else None

    return {
        "id":                str(conv.id),
        "type":              conv.type,
        "display_name":      display_name,       # FIX QA-D36
        "avatar_thumb_url":  display_avatar,      # FIX QA-D36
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
    """
    Full message serialization with delivery status and attachments.

    FIX QA-D30 (post-QA-pass correction): this previously returned
    `sender_id` (a bare string), `attachments` (an array), and `reactions`
    (a dict keyed by emoji) -- but every frontend component that renders a
    message (MessageBubble.tsx, MessageList.tsx, MessageInput.tsx) reads
    `message.sender.id` / `.full_name` / `.avatar_thumb_url` (a nested
    object), `message.media` (a single primary attachment), and
    `message.reactions` as an array of `{emoji, count, user_reacted}`.
    None of those shapes existed on this response at all -- rendering any
    message would throw (`Cannot read properties of undefined`) trying to
    read `.full_name` off a plain ID string. This is, in effect, "the chat
    UI could not display messages." Adds the shapes the frontend actually
    needs, keeping the original raw fields too since other consumers (or
    future ones) may still want the flatter shape.
    """
    from apps.messaging.models import MessageDelivery

    delivery_status = None
    if str(msg.sender_id) == str(viewer.id):
        deliveries = list(msg.deliveries.all())
        statuses   = {d.status for d in deliveries}
        if MessageDelivery.Status.READ in statuses:
            delivery_status = "read"
        elif MessageDelivery.Status.DELIVERED in statuses:
            delivery_status = "delivered"
        elif MessageDelivery.Status.SENT in statuses:
            delivery_status = "sent"
        else:
            delivery_status = "pending"
    else:
        try:
            d = msg.deliveries.get(recipient=viewer)
            delivery_status = d.status
        except MessageDelivery.DoesNotExist:
            delivery_status = None

    reactions_by_emoji: dict[str, list[str]] = {}
    for r in msg.reactions.all():
        reactions_by_emoji.setdefault(r.emoji, []).append(str(r.user_id))

    # FIX QA-D30: array-of-objects shape the frontend actually renders.
    reactions_list = [
        {
            "emoji": emoji,
            "count": len(user_ids),
            "user_reacted": str(viewer.id) in user_ids,
        }
        for emoji, user_ids in reactions_by_emoji.items()
    ]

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

    # FIX QA-D30: nested sender object the frontend actually renders.
    sender_profile = getattr(msg.sender, "profile", None)
    sender = {
        "id":               str(msg.sender_id),
        "full_name":        msg.sender.full_name,
        "avatar_thumb_url": getattr(sender_profile, "avatar_thumb_url", None),
    }

    reply_to_preview = None
    if msg.reply_to_id:
        reply_to_preview = {
            "id": str(msg.reply_to_id),
            "sender_name": msg.reply_to.sender.full_name if msg.reply_to else None,
            "content_preview": (
                (msg.reply_to.content or "")[:100] if msg.reply_to and not msg.reply_to.deleted_for_all else None
            ),
        }

    return {
        "id":              str(msg.id),
        "conversation_id": str(msg.conversation_id),
        "sender_id":       str(msg.sender_id),
        "sender":          sender,  # FIX QA-D30
        "type":            msg.type,
        "content":         None if msg.deleted_for_all else msg.content,
        "is_deleted":      msg.deleted_for_all,
        "is_edited":       msg.is_edited,
        "edited_at":       msg.edited_at.isoformat() if msg.edited_at else None,
        "reply_to_id":     str(msg.reply_to_id) if msg.reply_to_id else None,
        "reply_to":        reply_to_preview,  # FIX QA-D30
        "is_forwarded":    msg.is_forwarded,
        "created_at":      msg.created_at.isoformat(),
        "client_timestamp": msg.created_at.isoformat(),  # FIX QA-D30: frontend type requires this field
        "expires_at":      msg.expires_at.isoformat() if msg.expires_at else None,
        "lamport_clock":   msg.lamport_clock,
        "delivery_status": delivery_status,
        "reactions":       reactions_list,  # FIX QA-D30
        "attachments":     attachments,
        "media":           attachments[0] if attachments else None,  # FIX QA-D30: primary attachment
        "metadata":        msg.metadata,
    }
