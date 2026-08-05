"""
Samvad WebSocket consumer.

FIX MED-5: presence_subscribe now checks privacy settings and block status
           before adding the subscriber to the target's presence group.
           Users cannot track online/offline status of users who have blocked
           them or whose privacy settings disallow it.
"""
from __future__ import annotations
import json
import logging
from datetime import datetime, timezone

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

logger = logging.getLogger("samvad.ws")

_TYPING_TTL   = 10    # seconds
_PRESENCE_TTL = 300   # seconds


class SamvadConsumer(AsyncWebsocketConsumer):
    """Main WebSocket consumer — one instance per connected client."""

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------

    async def connect(self):
        user = self.scope.get("user")
        if user is None or not getattr(user, "is_active", False):
            logger.warning("WS rejected — unauthenticated scope")
            await self.close(code=4001)
            return

        self.user           = user
        self.user_id        = str(user.id)
        self.ws_device_id   = self.scope.get("ws_device_id", "")

        self.user_group          = f"user_{self.user_id}"
        self.conversation_groups: set[str] = set()

        await self.channel_layer.group_add(self.user_group, self.channel_name)

        conv_ids = await _get_user_conversation_ids(user)
        for cid in conv_ids:
            group = f"conv_{cid}"
            await self.channel_layer.group_add(group, self.channel_name)
            self.conversation_groups.add(group)

        await _set_presence(self.user_id, online=True)
        await _broadcast_presence(self, self.user_id, online=True)
        await self.accept()
        logger.info("WS connected: user=%s", self.user_id)

    async def disconnect(self, close_code):
        if not hasattr(self, "user_id"):
            return
        await self.channel_layer.group_discard(self.user_group, self.channel_name)
        for group in self.conversation_groups:
            await self.channel_layer.group_discard(group, self.channel_name)
        await _set_presence(self.user_id, online=False)
        await _broadcast_presence(self, self.user_id, online=False)
        logger.info("WS disconnected: user=%s code=%s", self.user_id, close_code)

    # ------------------------------------------------------------------
    # Receive from client
    # ------------------------------------------------------------------

    async def receive(self, text_data=None, bytes_data=None):
        if not text_data:
            return
        try:
            frame = json.loads(text_data)
        except json.JSONDecodeError:
            await self._error("INVALID_JSON", "Frame must be valid JSON.")
            return

        frame_type = frame.get("type")
        if not frame_type:
            await self._error("MISSING_TYPE", "Frame must include a 'type' field.")
            return

        handlers = {
            "ping":                  self._handle_ping,
            "typing_start":          self._handle_typing_start,
            "typing_stop":           self._handle_typing_stop,
            "mark_delivered":        self._handle_mark_delivered,
            "mark_read":             self._handle_mark_read,
            "presence_subscribe":    self._handle_presence_subscribe,
            "presence_unsubscribe":  self._handle_presence_unsubscribe,
        }

        handler = handlers.get(frame_type)
        if handler is None:
            await self._error("UNKNOWN_TYPE", f"Unknown frame type: {frame_type!r}")
            return

        try:
            await handler(frame)
        except Exception as exc:
            logger.exception("WS handler error type=%s: %s", frame_type, exc)
            await self._error("SERVER_ERROR", "Internal error handling frame.")

    # ------------------------------------------------------------------
    # Client → Server handlers
    # ------------------------------------------------------------------

    async def _handle_ping(self, frame: dict):
        await self._send({"type": "pong", "ts": _utcnow_iso()})

    async def _handle_typing_start(self, frame: dict):
        conv_id = frame.get("conversation_id")
        if not conv_id or not await _is_member(self.user_id, conv_id):
            return
        from django.core.cache import cache
        cache.set(f"typing:{conv_id}:{self.user_id}", "1", timeout=_TYPING_TTL)
        await self.channel_layer.group_send(f"conv_{conv_id}", {
            "type": "typing", "conversation_id": conv_id,
            "user_id": self.user_id, "is_typing": True,
        })

    async def _handle_typing_stop(self, frame: dict):
        conv_id = frame.get("conversation_id")
        # FIX LOW-2 (post-audit correction): this handler previously lacked
        # the membership check _handle_typing_start has two functions above
        # it, letting any connected user broadcast a spoofed "stopped typing"
        # event into any conv_{id} group, including ones they aren't a
        # member of.
        if not conv_id or not await _is_member(self.user_id, conv_id):
            return
        from django.core.cache import cache
        cache.delete(f"typing:{conv_id}:{self.user_id}")
        await self.channel_layer.group_send(f"conv_{conv_id}", {
            "type": "typing", "conversation_id": conv_id,
            "user_id": self.user_id, "is_typing": False,
        })

    async def _handle_mark_delivered(self, frame: dict):
        message_id = frame.get("message_id")
        if not message_id:
            return
        await _update_delivery_status(self.user_id, message_id, "delivered")
        await _notify_sender_delivery(self, message_id, self.user_id, "delivered")

    async def _handle_mark_read(self, frame: dict):
        conv_id           = frame.get("conversation_id")
        up_to_message_id  = frame.get("up_to_message_id")
        if not conv_id or not up_to_message_id:
            return
        count = await _mark_messages_read_async(conv_id, self.user_id, up_to_message_id)
        if count > 0:
            await self.channel_layer.group_send(f"conv_{conv_id}", {
                "type":             "delivery_update",
                "conversation_id":  conv_id,
                "reader_id":        self.user_id,
                "up_to_message_id": up_to_message_id,
                "status":           "read",
            })

    async def _handle_presence_subscribe(self, frame: dict):
        """
        FIX MED-5: Verify privacy settings and block status before subscribing
        to the target's presence events.
        """
        target_user_id = frame.get("user_id")
        if not target_user_id:
            return

        # Permission check — runs on the DB thread.
        allowed = await _check_presence_permission(self.user_id, target_user_id)
        if not allowed:
            # Silently ignore — do not reveal the target's existence to a blocked user.
            return

        presence_group = f"presence_{target_user_id}"
        await self.channel_layer.group_add(presence_group, self.channel_name)

        is_online = await _get_presence(target_user_id)
        await self._send({"type": "presence_update", "user_id": target_user_id, "online": is_online})

    async def _handle_presence_unsubscribe(self, frame: dict):
        target_user_id = frame.get("user_id")
        if target_user_id:
            await self.channel_layer.group_discard(
                f"presence_{target_user_id}", self.channel_name
            )

    # ------------------------------------------------------------------
    # Channel layer → client event handlers
    # ------------------------------------------------------------------

    async def new_message(self, event: dict):
        await self._send(event)

    async def message_edited(self, event: dict):
        await self._send(event)

    async def message_deleted(self, event: dict):
        await self._send(event)

    async def typing(self, event: dict):
        if event.get("user_id") == self.user_id:
            return    # don't echo back to the sender
        await self._send(event)

    async def delivery_update(self, event: dict):
        await self._send(event)

    async def reaction(self, event: dict):
        await self._send(event)

    async def media_ready(self, event: dict):
        await self._send(event)

    async def presence_update(self, event: dict):
        await self._send(event)

    async def session_revoked(self, event: dict):
        await self._send({"type": "session_revoked", "device_id": event.get("device_id")})
        await self.close(code=4002)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def _send(self, data: dict):
        try:
            await self.send(text_data=json.dumps(data))
        except Exception as exc:
            logger.debug("WS send failed for %s: %s", self.user_id, exc)

    async def _error(self, code: str, message: str):
        await self._send({"type": "error", "code": code, "message": message})


# ------------------------------------------------------------------
# Database helpers
# ------------------------------------------------------------------

@database_sync_to_async
def _get_user_conversation_ids(user) -> list[str]:
    from apps.conversations.models import ConversationMembership
    return list(
        ConversationMembership.objects
        .filter(user=user, is_active=True)
        .values_list("conversation_id", flat=True)
    )


@database_sync_to_async
def _is_member(user_id: str, conv_id: str) -> bool:
    from apps.conversations.models import ConversationMembership
    return ConversationMembership.objects.filter(
        conversation_id=conv_id, user_id=user_id, is_active=True
    ).exists()


@database_sync_to_async
def _update_delivery_status(user_id: str, message_id: str, new_status: str) -> None:
    from apps.messaging.models import MessageDelivery
    from django.utils import timezone
    now    = timezone.now()
    kwargs = {"status": new_status}
    if new_status == "delivered":
        kwargs["delivered_at"] = now
    elif new_status == "read":
        kwargs["read_at"] = now
    MessageDelivery.objects.filter(
        message_id=message_id,
        recipient_id=user_id,
        status__in=["pending", "sent"],
    ).update(**kwargs)


@database_sync_to_async
def _mark_messages_read_async(conv_id: str, user_id: str, up_to_message_id: str) -> int:
    from apps.conversations.services import mark_messages_read
    from apps.accounts.models import User
    try:
        user = User.objects.get(id=user_id)
        return mark_messages_read(conv_id, user, up_to_message_id)
    except Exception:
        return 0


@database_sync_to_async
def _get_message_sender(message_id: str) -> str | None:
    from apps.messaging.models import Message
    try:
        return str(Message.objects.values_list("sender_id", flat=True).get(id=message_id))
    except Message.DoesNotExist:
        return None


@database_sync_to_async
def _check_presence_permission(viewer_id: str, target_id: str) -> bool:
    """
    FIX MED-5: Return True only if the viewer is allowed to see
    the target's online/offline presence.

    Denied when:
      - A block exists in either direction.
      - Target's online_status_visible = False AND viewer is not a contact.
      - Target's last_seen_visibility = 'nobody'.
    """
    from apps.contacts.models import Block
    from apps.privacy.models import apply_privacy_filter
    from apps.accounts.models import User
    from django.db.models import Q

    if viewer_id == target_id:
        return True

    # Block check.
    if Block.objects.filter(
        Q(blocker_id=viewer_id, blocked_id=target_id)
        | Q(blocker_id=target_id, blocked_id=viewer_id)
    ).exists():
        return False

    try:
        viewer = User.objects.get(id=viewer_id)
        target = User.objects.select_related("privacy_settings").get(id=target_id)
    except User.DoesNotExist:
        return False

    vis = apply_privacy_filter(viewer, target)
    return bool(vis.get("online_status", False))


# ------------------------------------------------------------------
# Presence helpers
# ------------------------------------------------------------------

async def _set_presence(user_id: str, online: bool) -> None:
    @database_sync_to_async
    def _do():
        from django.core.cache import cache
        key = f"user:{user_id}:presence"
        if online:
            cache.set(key, {"online": True}, timeout=_PRESENCE_TTL)
        else:
            cache.delete(key)
    await _do()


async def _get_presence(user_id: str) -> bool:
    @database_sync_to_async
    def _do():
        from django.core.cache import cache
        data = cache.get(f"user:{user_id}:presence") or {}
        return data.get("online", False)
    return await _do()


async def _broadcast_presence(consumer: SamvadConsumer, user_id: str, online: bool) -> None:
    await consumer.channel_layer.group_send(
        f"presence_{user_id}",
        {"type": "presence_update", "user_id": user_id, "online": online},
    )


async def _notify_sender_delivery(
    consumer: SamvadConsumer, message_id: str, reader_id: str, new_status: str
) -> None:
    sender_id = await _get_message_sender(message_id)
    if sender_id:
        await consumer.channel_layer.group_send(
            f"user_{sender_id}",
            {"type": "delivery_update", "message_id": message_id,
             "reader_id": reader_id, "status": new_status},
        )


def _utcnow_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()
