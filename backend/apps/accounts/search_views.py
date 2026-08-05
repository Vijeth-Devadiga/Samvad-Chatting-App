"""User search (SRS §16 REQ-SRCH-001)."""
from __future__ import annotations
from django.db.models import Q
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounts.models import User
from apps.authentication.serializers import serialize_user_profile
from apps.contacts.models import Block
from apps.core.utils import InvalidQueryParamError, parse_positive_int_param


class UserSearchView(APIView):
    """GET /search/users?q=<term>&limit=20 — search by username or full name."""

    def get(self, request):
        q = request.query_params.get("q", "").strip()
        try:
            limit = parse_positive_int_param(request.query_params.get("limit"), default=20, max_value=50)
        except InvalidQueryParamError as exc:
            return Response({"error": {"code": "ERR-VALIDATION", "message": str(exc), "details": {}, "request_id": request.request_id}}, status=400)

        if len(q) < 2:
            return Response({"items": [], "meta": {"count": 0}})

        # Exclude users who have blocked the viewer and users blocked by the viewer.
        blocked_ids = set(
            Block.objects.filter(
                Q(blocker=request.user) | Q(blocked=request.user)
            ).values_list("blocker_id", "blocked_id")
        )
        excluded = {str(uid) for pair in blocked_ids for uid in pair} - {str(request.user.id)}

        users = (
            User.objects.select_related("profile", "privacy_settings")
            .filter(
                Q(username__icontains=q) | Q(full_name__icontains=q),
                is_active=True,
                phone_verified=True,
            )
            .exclude(id__in=excluded)
            .exclude(id=request.user.id)
            [:limit]
        )

        from apps.privacy.models import apply_privacy_filter
        results = []
        for user in users:
            vis = apply_privacy_filter(request.user, user)
            results.append(serialize_user_profile(user, viewer=request.user, visibility=vis))

        return Response({"items": results, "meta": {"count": len(results)}})
