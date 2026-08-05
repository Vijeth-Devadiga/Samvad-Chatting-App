from django.urls import path
from .views import (
    ContactListView, ContactAddView, ContactDeleteView,
    BulkDiscoverView, BlockListView, BlockView, UnblockView, ReportView,
)

app_name = "contacts"

urlpatterns = [
    path("", ContactListView.as_view(), name="contact-list"),
    path("add", ContactAddView.as_view(), name="contact-add"),
    path("<uuid:user_id>", ContactDeleteView.as_view(), name="contact-delete"),
    path("discover/bulk", BulkDiscoverView.as_view(), name="bulk-discover"),
    path("blocked", BlockListView.as_view(), name="block-list"),
    path("block", BlockView.as_view(), name="block"),
    path("block/<uuid:user_id>", UnblockView.as_view(), name="unblock"),
    path("report", ReportView.as_view(), name="report"),
]
