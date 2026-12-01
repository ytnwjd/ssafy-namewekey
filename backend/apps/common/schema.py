"""Swagger 후처리. 렌더러가 감싸는 공통 응답 · 에러 형식을 문서에 반영한다."""

API_PREFIX = "/api/v1/"
JSON = "application/json"
METHODS = {"get", "post", "put", "patch", "delete"}

ERROR_SCHEMA = {
    "type": "object",
    "properties": {
        "code": {"type": "string", "example": "VALIDATION_ERROR"},
        "message": {"type": "string", "example": "입력값을 확인해 주세요."},
        "data": {"type": "object", "nullable": True, "example": None},
        "details": {"type": "object", "additionalProperties": {}},
    },
    "required": ["code", "message", "data"],
}
ERROR_CONTENT = {JSON: {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}}
ERROR_RESPONSES = {
    "400": "입력 검증 실패 (VALIDATION_ERROR)",
    "401": "토큰 없음 · 만료 (TOKEN_INVALID)",
    "403": "권한 없음 · 미승인 (PERMISSION_DENIED, ACCOUNT_NOT_APPROVED)",
    "404": "리소스 없음 (NOT_FOUND)",
    "500": "서버 오류 (INTERNAL_ERROR)",
}


def _wrap_success(response):
    """성공 응답 하나의 스키마를 {code, message, data}로 감싼다."""
    content = response.get("content")
    if content and JSON not in content:
        return  # 파일 다운로드는 공통 형식 예외
    data = content[JSON]["schema"] if content else {"type": "object", "nullable": True}
    schema = {
        "type": "object",
        "properties": {
            "code": {"type": "string", "example": "SUCCESS"},
            "message": {"type": "string", "nullable": True, "example": None},
            "data": data,
        },
        "required": ["code", "message", "data"],
    }
    response["content"] = {**(content or {}), JSON: {"schema": schema}}


def _error_statuses(path, operation):
    """요청 종류와 권한을 보고 문서에 넣을 공통 에러 상태 코드를 고른다."""
    statuses = ["500"]
    query = [p for p in operation.get("parameters", []) if p["in"] == "query"]
    if "requestBody" in operation or query:
        statuses.append("400")
    # AllowAny API는 security에 빈 항목({})이 들어간다
    security = operation.get("security", [])
    if security and {} not in security:
        statuses += ["401", "403"]
    if "{" in path:
        statuses.append("404")
    return sorted(statuses)


def wrap_responses(result, generator, request, public):
    """drf-spectacular 후처리 훅. /api/v1/ 아래의 모든 응답을 공통 형식으로 바꾼다."""
    result.setdefault("components", {}).setdefault("schemas", {})["ErrorResponse"] = ERROR_SCHEMA
    for path, operations in result.get("paths", {}).items():
        if not path.startswith(API_PREFIX):
            continue
        for method, operation in operations.items():
            if method not in METHODS:
                continue
            responses = operation["responses"]
            if "204" in responses:
                responses.pop("204")
                responses.setdefault("200", {"description": "완료"})
            for status, response in responses.items():
                if status.startswith("2"):
                    _wrap_success(response)
                else:
                    # view가 설명만 적은 에러에도 공통 에러 형식을 넣는다
                    response.setdefault("content", ERROR_CONTENT)
            for status in _error_statuses(path, operation):
                responses.setdefault(
                    status,
                    {
                        "description": ERROR_RESPONSES[status],
                        "content": ERROR_CONTENT,
                    },
                )
    return result
