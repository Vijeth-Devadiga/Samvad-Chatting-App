"""
Root URL configuration.

All versioned REST endpoints are mounted under /api/v1/.
Health check endpoints live at /health/ (unauthenticated).
"""
from django.urls import include, path

from apps.core.views import HealthLiveView, HealthReadyView, JWKSView

urlpatterns = [
    # --- Health checks (SRS §24.6) ---
    path("health/live", HealthLiveView.as_view(), name="health-live"),
    path("health/ready", HealthReadyView.as_view(), name="health-ready"),

    # --- Auth / JWKS ---
    path("api/v1/auth/.well-known/jwks.json", JWKSView.as_view(), name="jwks"),
    path("api/v1/auth/", include("apps.authentication.urls", namespace="auth")),

    # --- Domain APIs ---
    path("api/v1/users/", include("apps.accounts.urls", namespace="accounts")),
    path("api/v1/contacts/", include("apps.contacts.urls", namespace="contacts")),
    path("api/v1/conversations/", include("apps.conversations.urls", namespace="conversations")),
    path("api/v1/groups/", include("apps.groups.urls", namespace="groups")),
    path("api/v1/media/", include("apps.media.urls", namespace="media")),
    path("api/v1/notifications/", include("apps.notifications.urls", namespace="notifications")),
    path("api/v1/search/", include("apps.accounts.search_urls", namespace="search")),
]
