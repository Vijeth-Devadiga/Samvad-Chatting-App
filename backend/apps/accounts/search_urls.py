"""User search URL routes."""
app_name = "search"
from django.urls import path
from .search_views import UserSearchView

urlpatterns = [
    path("users", UserSearchView.as_view(), name="user-search"),
]
