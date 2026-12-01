"""공통 페이지네이션."""

from urllib.parse import urlsplit

from rest_framework import pagination


def _to_relative(url):
    """프록시 뒤에서 내부 호스트가 드러나지 않게 경로만 남긴다."""
    if url is None:
        return None
    parts = urlsplit(url)
    return f"{parts.path}?{parts.query}" if parts.query else parts.path


class _RelativeLinkMixin:
    """next · previous를 /api/v1/... 형태의 상대 주소로 준다."""

    def get_next_link(self):
        """다음 페이지의 상대 주소. 없으면 None."""
        return _to_relative(super().get_next_link())

    def get_previous_link(self):
        """이전 페이지의 상대 주소. 없으면 None."""
        return _to_relative(super().get_previous_link())

    def get_paginated_response_schema(self, schema):
        """Swagger에 next · previous를 상대 주소로 표시한다."""
        response_schema = super().get_paginated_response_schema(schema)
        for name in ("next", "previous"):
            response_schema["properties"][name] = {
                "type": "string",
                "nullable": True,
                "format": "uri-reference",
            }
        return response_schema


class PageNumberPagination(_RelativeLinkMixin, pagination.PageNumberPagination):
    """일반 목록. ?page=1&page_size=20 (최대 100)"""

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class CursorPagination(_RelativeLinkMixin, pagination.CursorPagination):
    """채팅 메시지 · 알림. 최신순이고 ?cursor=만 받는다."""

    page_size = 20
    ordering = "-id"
