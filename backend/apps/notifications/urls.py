app_name = "notifications"
from django.urls import path
from .views import NotificationListView, NotificationMarkReadView, NotificationMarkAllReadView

urlpatterns = [
    path("", NotificationListView.as_view(), name="list"),
    path("read", NotificationMarkReadView.as_view(), name="mark-read"),
    path("read-all", NotificationMarkAllReadView.as_view(), name="mark-all-read"),
]
