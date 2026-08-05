"""Notifications views (SRS §13)."""
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.core.exceptions import UserNotFoundError
from apps.notifications.models import Notification
from django.utils import timezone


class NotificationListView(APIView):
    def get(self, request):
        notifs = Notification.objects.filter(
            recipient=request.user
        ).order_by("-created_at")[:50]
        return Response({"items": [
            {"id": str(n.id), "type": n.type, "title": n.title, "body": n.body,
             "is_read": n.is_read, "created_at": n.created_at.isoformat(),
             "reference_id": str(n.reference_id) if n.reference_id else None}
            for n in notifs
        ]})


class NotificationDetailView(APIView):
    """
    DELETE /notifications/{id} — delete a single notification.

    FIX QA-D6 (post-QA-pass correction): the frontend's `deleteNotification()`
    has always called this; the route didn't exist on the backend at all
    (only list / mark-read / mark-all-read were implemented), so every
    delete attempt was a live 404 before it even reached a view.
    """

    def delete(self, request, notification_id):
        deleted, _ = Notification.objects.filter(
            id=notification_id, recipient=request.user
        ).delete()
        if not deleted:
            raise UserNotFoundError(detail="Notification not found.")
        return Response(status=204)


class NotificationMarkReadView(APIView):
    def post(self, request):
        notification_ids = request.data.get("notification_ids", [])
        now = timezone.now()
        updated = Notification.objects.filter(
            id__in=notification_ids, recipient=request.user, is_read=False
        ).update(is_read=True, read_at=now)
        return Response({"updated": updated})


class NotificationMarkAllReadView(APIView):
    def post(self, request):
        now = timezone.now()
        updated = Notification.objects.filter(
            recipient=request.user, is_read=False
        ).update(is_read=True, read_at=now)
        return Response({"updated": updated})
