"""
Cursor-based pagination (SRS §19.1).

Response shape:
    {
        "items": [...],
        "meta": {
            "next_cursor": "opaque-string|null",
            "has_more": true|false,
            "count": <items in this page>
        }
    }
"""
from __future__ import annotations

import base64
from typing import Any

from rest_framework.pagination import CursorPagination as DRFCursorPagination
from rest_framework.response import Response


class CursorPagination(DRFCursorPagination):
    """
    Standard Samvad pagination.

    Ordering defaults to descending creation time; views can override with
    `ordering` class attribute.
    """

    page_size = 50
    page_size_query_param = "limit"
    max_page_size = 100
    ordering = "-created_at"
    cursor_query_param = "cursor"

    def get_paginated_response(self, data: list[Any]) -> Response:
        return Response(
            {
                "items": data,
                "meta": {
                    "next_cursor": self.get_next_link(),
                    "has_more": self.get_next_link() is not None,
                    "count": len(data),
                },
            }
        )

    def get_paginated_response_schema(self, schema: dict) -> dict:
        return {
            "type": "object",
            "properties": {
                "items": schema,
                "meta": {
                    "type": "object",
                    "properties": {
                        "next_cursor": {"type": "string", "nullable": True},
                        "has_more": {"type": "boolean"},
                        "count": {"type": "integer"},
                    },
                },
            },
        }
