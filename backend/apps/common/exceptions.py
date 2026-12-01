"""공통 예외와 예외 처리기. 모든 에러를 {code, message, data, details}로 맞춘다."""

import logging

from django.core.exceptions import PermissionDenied, SuspiciousOperation
from django.http import Http404, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.defaults import server_error as default_server_error
from rest_framework import exceptions
from rest_framework.response import Response

logger = logging.getLogger(__name__)

# 상태 코드별 기본 code · message
DEFAULT_ERRORS = {
    400: ("VALIDATION_ERROR", "입력값을 확인해 주세요."),
    401: ("TOKEN_INVALID", "로그인이 필요해요."),
    403: ("PERMISSION_DENIED", "권한이 없어요."),
    404: ("NOT_FOUND", "찾을 수 없어요."),
    405: ("METHOD_NOT_ALLOWED", "지원하지 않는 요청이에요."),
    406: ("NOT_ACCEPTABLE", "지원하지 않는 응답 형식이에요."),
    409: ("CONFLICT", "다른 데이터와 충돌했어요."),
    415: ("UNSUPPORTED_MEDIA_TYPE", "지원하지 않는 요청 형식이에요."),
    429: ("TOO_MANY_REQUESTS", "요청이 너무 많아요. 잠시 후 다시 시도해 주세요."),
    500: ("INTERNAL_ERROR", "서버에 문제가 생겼어요. 잠시 후 다시 시도해 주세요."),
}


class BusinessError(exceptions.APIException):
    """도메인 에러. 예: BusinessError("EMAIL_DUPLICATED", "이미 사용 중인 이메일이에요.", 409)"""

    def __init__(self, code, message, status=400, details=None):
        """에러 코드, 사용자에게 보여 줄 문구, 상태 코드, 추가 정보를 저장한다."""
        super().__init__(detail=message, code=code)
        self.code = code
        self.message = message
        self.status_code = status
        self.details = details


class AccountNotApproved(BusinessError):
    """승인 대기 · 거절 상태의 사용자가 승인이 필요한 API를 호출했다."""

    def __init__(self):
        """code · message · 상태 코드를 고정한다."""
        super().__init__("ACCOUNT_NOT_APPROVED", "가입 승인 후 이용할 수 있어요.", 403)


def build_error_body(status, code=None, message=None, details=None):
    """에러 응답 본문을 만든다. code · message가 없으면 상태 코드의 기본값을 쓴다."""
    fallback = DEFAULT_ERRORS[500] if status >= 500 else DEFAULT_ERRORS[400]
    default_code, default_message = DEFAULT_ERRORS.get(status, fallback)
    body = {"code": code or default_code, "message": message or default_message, "data": None}
    if details:
        # details는 항상 object다
        body["details"] = details if isinstance(details, dict) else {"non_field_errors": details}
    return body


def _to_api_exception(exc):
    """Django 예외를 DRF 예외로 바꾼다. 예상하지 못한 예외는 None."""
    if isinstance(exc, exceptions.APIException):
        return exc
    if isinstance(exc, Http404):
        return exceptions.NotFound()
    if isinstance(exc, PermissionDenied):
        return exceptions.PermissionDenied()
    if isinstance(exc, SuspiciousOperation):  # 요청 본문이 너무 큰 경우 등
        return exceptions.ParseError()
    return None


def api_exception_handler(exc, context):
    """DRF 예외 처리기. 예상하지 못한 예외는 로그에만 남기고 내용을 숨긴다."""
    # rest_framework.views가 권한 모듈을 거쳐 이 파일을 불러오므로 여기서 import한다
    from rest_framework.views import exception_handler, set_rollback

    api_exc = _to_api_exception(exc)
    if api_exc is None:
        view = type(context.get("view")).__name__
        logger.error("처리하지 못한 예외: %s", view, exc_info=exc)
        set_rollback()
        return Response(build_error_body(500), status=500)

    response = exception_handler(api_exc, context)  # 헤더 설정과 트랜잭션 롤백
    status, code, message, details = response.status_code, None, None, None
    if isinstance(api_exc, BusinessError):
        code, message, details = api_exc.code, api_exc.message, api_exc.details
    elif isinstance(api_exc, exceptions.ValidationError):
        details = api_exc.detail
    elif isinstance(api_exc, exceptions.NotAuthenticated):
        # 인증 클래스가 없는 view에서는 DRF가 403으로 바꾸므로 401로 되돌린다
        status = 401
    elif isinstance(api_exc, exceptions.AuthenticationFailed):
        status, message = 401, "로그인이 만료됐어요. 다시 로그인해 주세요."
    elif isinstance(api_exc, exceptions.Throttled) and api_exc.wait is not None:
        details = {"retry_after": api_exc.wait}
    response.status_code = status
    response.data = build_error_body(status, code, message, details)
    return response


@csrf_exempt
def api_not_found(request):
    """등록되지 않은 /api/ 경로."""
    return JsonResponse(build_error_body(404), status=404)


def server_error(request):
    """미들웨어처럼 DRF 밖에서 난 500. API가 아니면 Django 기본 화면을 쓴다."""
    if request.path.startswith("/api/"):
        return JsonResponse(build_error_body(500), status=500)
    return default_server_error(request)
