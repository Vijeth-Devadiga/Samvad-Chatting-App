"""User search URL routes."""
from django.urls import path
from .search_views import UserSearchView

app_name = "search"

urlpatterns = [
    path("users", UserSearchView.as_view(), name="user-search"),
]
