"""요청 본문 parser."""

from rest_framework.exceptions import ParseError
from rest_framework.parsers import JSONParser as BaseJSONParser


class JSONParser(BaseJSONParser):
    """너무 깊게 겹친 JSON도 500이 아니라 400으로 거절한다.

    "[[[[…"처럼 수만 번 겹친 본문은 파이썬 재귀 한도에 걸리는데, DRF는 이 예외를 처리하지 않는다.
    """

    def parse(self, stream, media_type=None, parser_context=None):
        """JSON을 읽는다."""
        try:
            return super().parse(stream, media_type, parser_context)
        except RecursionError as error:
            raise ParseError() from error
