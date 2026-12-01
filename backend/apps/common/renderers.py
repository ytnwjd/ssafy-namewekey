"""공통 응답 렌더러. view는 데이터만 반환하고 여기서 {code, message, data}로 감싼다."""

from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response

from apps.common.exceptions import build_error_body


class MessageResponse(Response):
    """안내 문구가 필요한 성공 응답. 예: MessageResponse(message="스크랩했어요.")"""

    def __init__(self, data=None, *, message, **kwargs):
        """응답 데이터와 함께 안내 문구를 저장한다."""
        super().__init__(data, **kwargs)
        self.message = message


class EnvelopeJSONRenderer(JSONRenderer):
    """성공 응답을 감싼다. 예외 처리기를 거친 에러는 이미 감싸져 있어 그대로 내보낸다."""

    def render(self, data, accepted_media_type=None, renderer_context=None):
        """응답 본문을 공통 형식의 JSON으로 만든다."""
        response = (renderer_context or {}).get("response")
        if response is not None and not response.exception:
            if response.status_code >= 400:
                # 예외를 던지지 않고 에러 상태로 응답한 view도 형식을 맞춘다
                data = build_error_body(response.status_code, details=data)
            else:
                if response.status_code == 204:
                    # 모든 응답에 본문이 있게 204는 쓰지 않는다 (API 명세)
                    response.status_code = 200
                data = {
                    "code": "SUCCESS",
                    "message": getattr(response, "message", None),
                    "data": data,
                }
        return super().render(data, accepted_media_type, renderer_context)
