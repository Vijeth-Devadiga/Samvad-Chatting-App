from django.urls import path
from .views import (
    GroupCreateView, GroupDetailView, GroupUpdateView,
    GroupMemberListView, GroupAddMemberView, GroupRemoveMemberView,
    GroupPromoteView, GroupInviteLinkView, GroupJoinByInviteView,
)

app_name = "groups"

urlpatterns = [
    path("", GroupCreateView.as_view(), name="create"),
    path("<uuid:group_id>", GroupDetailView.as_view(), name="detail"),
    path("<uuid:group_id>/update", GroupUpdateView.as_view(), name="update"),
    path("<uuid:group_id>/members", GroupMemberListView.as_view(), name="member-list"),
    path("<uuid:group_id>/members/add", GroupAddMemberView.as_view(), name="member-add"),
    path("<uuid:group_id>/members/<uuid:user_id>", GroupRemoveMemberView.as_view(), name="member-remove"),
    path("<uuid:group_id>/members/<uuid:user_id>/role", GroupPromoteView.as_view(), name="member-role"),
    path("<uuid:group_id>/invite-link", GroupInviteLinkView.as_view(), name="invite-link"),
    path("join/<str:token>", GroupJoinByInviteView.as_view(), name="join"),
]
