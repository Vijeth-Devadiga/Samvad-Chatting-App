"""Authentication URL routes."""
from django.urls import path
from .views import (
    RegisterView, RegisterDirectView, LoginView, VerifyOTPView, TokenRefreshView,
    WSTicketView, LogoutView, LogoutAllView, SessionListView, SessionRevokeView,
)

app_name = "auth"

urlpatterns = [
    path("register",           RegisterView.as_view(),       name="register"),
    path("register-direct",    RegisterDirectView.as_view(), name="register-direct"),  # TEMP DEV
    path("login",              LoginView.as_view(),          name="login"),
    path("verify-otp",         VerifyOTPView.as_view(),     name="verify-otp"),
    path("token/refresh",      TokenRefreshView.as_view(),  name="token-refresh"),
    path("ws-ticket",          WSTicketView.as_view(),      name="ws-ticket"),   # FIX HIGH-1
    path("logout",             LogoutView.as_view(),        name="logout"),
    path("logout-all",         LogoutAllView.as_view(),     name="logout-all"),
    path("sessions",           SessionListView.as_view(),   name="session-list"),
    path("sessions/<uuid:device_id>", SessionRevokeView.as_view(), name="session-revoke"),
]
