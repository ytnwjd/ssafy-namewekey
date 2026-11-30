"""공통 응답 · 에러 · 페이지네이션 테스트."""

import pytest
from django.core.exceptions import PermissionDenied, RequestDataTooBig
from django.http import Http404
from django.test import RequestFactory
from django.urls import path
from rest_framework import exceptions, generics, serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import APIView

from apps.accounts.models import Classroom
from apps.common.exceptions import BusinessError, server_error
from apps.common.pagination import CursorPagination
from apps.common.renderers import MessageResponse

pytestmark = pytest.mark.urls(__name__)

ERRORS = {
    "invalid": lambda: exceptions.ValidationError({"email": ["이미 사용 중이에요."]}),
    "invalid-list": lambda: exceptions.ValidationError(["기간이 겹쳐요."]),
    "parse": exceptions.ParseError,
    "too-big": RequestDataTooBig,
    "not-authenticated": exceptions.NotAuthenticated,
    "auth-failed": exceptions.AuthenticationFailed,
    "denied": PermissionDenied,
    "missing": Http404,
    "throttled": lambda: exceptions.Throttled(wait=30),
    "conflict": lambda: BusinessError(
        "WIKI_EDIT_CONFLICT", "먼저 저장된 내용이 있어요.", 409, {"section_id": 12}
    ),
    "bad-gateway": lambda: BusinessError("LLM_UNAVAILABLE", "AI를 쓸 수 없어요.", 502),
    "crash": lambda: RuntimeError("secret-detail"),
}


class EchoSerializer(serializers.Serializer):
    """테스트용 입력."""

    name = serializers.CharField()


class SuccessView(APIView):
    """성공 응답을 돌려주는 view."""

    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"id": 1})

    def post(self, request):
        serializer = EchoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.data, status=201)

    def put(self, request):
        return MessageResponse(message="스크랩했어요.")

    def patch(self, request):
        return Response(["직접 응답"], status=409)

    def delete(self, request):
        return Response(status=204)


class ErrorView(APIView):
    """이름에 맞는 예외를 던지는 view. 인증 클래스가 없는 로그인 같은 view와 조건이 같다."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, name):
        raise ERRORS[name]()


class ClassroomSerializer(serializers.ModelSerializer):
    """테스트용 반 출력."""

    class Meta:
        model = Classroom
        fields = ["id", "created_at"]


class PageView(generics.ListAPIView):
    """페이지 번호 목록."""

    permission_classes = [AllowAny]
    queryset = Classroom.objects.order_by("id")
    serializer_class = ClassroomSerializer


class CursorView(PageView):
    """커서 목록."""

    pagination_class = CursorPagination


urlpatterns = [
    path("api/v1/success/", SuccessView.as_view()),
    path("api/v1/errors/<str:name>/", ErrorView.as_view()),
    path("api/v1/pages/", PageView.as_view()),
    path("api/v1/cursors/", CursorView.as_view()),
]


@pytest.fixture
def api():
    """API 클라이언트."""
    return APIClient()


@pytest.fixture
def classrooms(db):
    """시드 1개를 포함해 반을 120개로 만든다."""
    Classroom.objects.bulk_create(
        Classroom(name=f"테스트 {n}반", cohort=99, region="테스트", class_number=n)
        for n in range(119)
    )


def test_success_is_wrapped(api):
    response = api.get("/api/v1/success/")
    assert response.status_code == 200
    assert response.json() == {"code": "SUCCESS", "message": None, "data": {"id": 1}}


def test_created_keeps_status(api):
    response = api.post("/api/v1/success/", {"name": "유"})
    assert response.status_code == 201
    assert response.json()["data"] == {"name": "유"}


def test_success_message(api):
    assert api.put("/api/v1/success/").json() == {
        "code": "SUCCESS",
        "message": "스크랩했어요.",
        "data": None,
    }


def test_no_content_becomes_200_with_body(api):
    response = api.delete("/api/v1/success/")
    assert response.status_code == 200
    assert response.json() == {"code": "SUCCESS", "message": None, "data": None}


def test_error_response_without_exception_is_wrapped(api):
    response = api.patch("/api/v1/success/")
    assert response.status_code == 409
    assert response.json() == {
        "code": "CONFLICT",
        "message": "다른 데이터와 충돌했어요.",
        "data": None,
        "details": {"non_field_errors": ["직접 응답"]},
    }


@pytest.mark.parametrize(
    ("name", "status", "code", "details"),
    [
        ("invalid", 400, "VALIDATION_ERROR", {"email": ["이미 사용 중이에요."]}),
        ("invalid-list", 400, "VALIDATION_ERROR", {"non_field_errors": ["기간이 겹쳐요."]}),
        ("parse", 400, "VALIDATION_ERROR", None),
        ("too-big", 400, "VALIDATION_ERROR", None),
        ("not-authenticated", 401, "TOKEN_INVALID", None),
        ("auth-failed", 401, "TOKEN_INVALID", None),
        ("denied", 403, "PERMISSION_DENIED", None),
        ("missing", 404, "NOT_FOUND", None),
        ("throttled", 429, "TOO_MANY_REQUESTS", {"retry_after": 30}),
        ("conflict", 409, "WIKI_EDIT_CONFLICT", {"section_id": 12}),
        ("bad-gateway", 502, "LLM_UNAVAILABLE", None),
        ("crash", 500, "INTERNAL_ERROR", None),
    ],
)
def test_errors_share_format(api, name, status, code, details):
    response = api.get(f"/api/v1/errors/{name}/")
    body = response.json()
    assert response.status_code == status
    assert body["code"] == code
    assert body["message"]
    assert body["data"] is None
    assert body.get("details") == details
    assert set(body) == {"code", "message", "data"} | ({"details"} if details else set())


def test_unexpected_error_is_logged_but_hidden(api, caplog):
    response = api.get("/api/v1/errors/crash/")
    assert "secret-detail" not in response.content.decode()
    assert "secret-detail" in caplog.text


def test_throttled_keeps_retry_after_header(api):
    assert api.get("/api/v1/errors/throttled/").headers["Retry-After"] == "30"


def test_serializer_errors_are_in_details(api):
    body = api.post("/api/v1/success/", {}).json()
    assert body["code"] == "VALIDATION_ERROR"
    assert list(body["details"]) == ["name"]


def test_malformed_json(api):
    response = api.post("/api/v1/success/", "{", content_type="application/json")
    assert (response.status_code, response.json()["code"]) == (400, "VALIDATION_ERROR")


def test_method_not_allowed(api):
    response = api.delete("/api/v1/errors/crash/")
    assert (response.status_code, response.json()["code"]) == (405, "METHOD_NOT_ALLOWED")


@pytest.mark.urls("config.urls")
@pytest.mark.parametrize("method", ["get", "post"])
def test_unknown_api_path(method):
    client = APIClient(enforce_csrf_checks=True)
    response = getattr(client, method)("/api/v1/unknown/")
    assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND")


def test_server_error_outside_drf():
    factory = RequestFactory()
    assert b"INTERNAL_ERROR" in server_error(factory.get("/api/v1/x/")).content
    assert b"INTERNAL_ERROR" not in server_error(factory.get("/django-admin/")).content


def test_page_number(api, classrooms):
    data = api.get("/api/v1/pages/").json()["data"]
    assert (data["count"], len(data["results"])) == (120, 20)
    assert (data["next"], data["previous"]) == ("/api/v1/pages/?page=2", None)
    last = api.get("/api/v1/pages/?page=2").json()["data"]
    assert last["previous"] == "/api/v1/pages/"


def test_page_size_is_limited_to_100(api, classrooms):
    assert len(api.get("/api/v1/pages/?page_size=500").json()["data"]["results"]) == 100


def test_page_out_of_range(api, classrooms):
    response = api.get("/api/v1/pages/?page=99")
    assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND")


def test_cursor_visits_everything_newest_first(api, classrooms):
    url, ids = "/api/v1/cursors/", []
    while url:
        data = api.get(url).json()["data"]
        assert set(data) == {"next", "previous", "results"}
        ids += [row["id"] for row in data["results"]]
        url = data["next"]
        assert url is None or url.startswith("/api/v1/cursors/?cursor=")
    assert len(ids) == 120
    assert ids == sorted(ids, reverse=True)


def test_datetime_has_kst_offset(api, db):
    row = api.get("/api/v1/pages/").json()["data"]["results"][0]
    assert row["created_at"].endswith("+09:00")
