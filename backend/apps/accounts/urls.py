from django.urls import path
from .views import MeView, UserDetailView, StorageUsageView, PrivacySettingsView

app_name = "accounts"

urlpatterns = [
    path("me", MeView.as_view(), name="me"),
    path("me/storage", StorageUsageView.as_view(), name="storage"),
    path("me/privacy", PrivacySettingsView.as_view(), name="privacy"),
    path("<uuid:user_id>", UserDetailView.as_view(), name="user-detail"),
]
