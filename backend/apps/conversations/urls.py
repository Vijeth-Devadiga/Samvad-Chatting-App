from django.urls import path
from .views import (
    ClearHistoryView, ConversationListView, ConversationCreateView, ConversationDetailView,
    ConversationSettingsView, MessageListView, MessageSendView, MessageDetailView,
    ReactionView, ReadReceiptView, PinnedMessageListView, PinMessageView,
)

app_name = "conversations"

urlpatterns = [
    path("", ConversationListView.as_view(), name="list"),
    path("create", ConversationCreateView.as_view(), name="create"),
    path("<uuid:conv_id>", ConversationDetailView.as_view(), name="detail"),
    path("<uuid:conv_id>/settings", ConversationSettingsView.as_view(), name="settings"),
    path("<uuid:conv_id>/clear", ClearHistoryView.as_view(), name="clear-history"),
    path("<uuid:conv_id>/messages", MessageListView.as_view(), name="message-list"),
    path("<uuid:conv_id>/messages/send", MessageSendView.as_view(), name="message-send"),
    path("<uuid:conv_id>/messages/read", ReadReceiptView.as_view(), name="read-receipt"),
    path("<uuid:conv_id>/messages/<uuid:msg_id>", MessageDetailView.as_view(), name="message-detail"),
    path("<uuid:conv_id>/messages/<uuid:msg_id>/reactions", ReactionView.as_view(), name="reaction"),
    path("<uuid:conv_id>/pinned", PinnedMessageListView.as_view(), name="pinned-list"),
    path("<uuid:conv_id>/messages/<uuid:msg_id>/pin", PinMessageView.as_view(), name="pin-message"),
]
