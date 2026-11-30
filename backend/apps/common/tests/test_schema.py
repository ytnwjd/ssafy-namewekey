"""Swagger 문서 테스트."""

import pytest
from django.urls import path
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.permissions import AllowAny

from apps.accounts.models import Classroom
from apps.common.permissions import ClassScopedMixin


class ClassroomSerializer(serializers.ModelSerializer):
    """테스트용 반."""

    class Meta:
        model = Classroom
        fields = ["id", "name"]


class ListView(ClassScopedMixin, generics.ListCreateAPIView):
    """목록 · 생성."""

    queryset = Classroom.objects.all()
    serializer_class = ClassroomSerializer


class DetailView(generics.RetrieveDestroyAPIView):
    """상세 · 삭제."""

    queryset = Classroom.objects.all()
    serializer_class = ClassroomSerializer


class PublicView(generics.RetrieveAPIView):
    """비로그인 API."""

    permission_classes = [AllowAny]
    serializer_class = ClassroomSerializer


@extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
class FileView(generics.RetrieveAPIView):
    """파일 다운로드."""

    serializer_class = ClassroomSerializer


urlpatterns = [
    path("api/v1/rooms/", ListView.as_view()),
    path("api/v1/rooms/<int:pk>/", DetailView.as_view()),
    path("api/v1/public/", PublicView.as_view()),
    path("api/v1/file/", FileView.as_view()),
]


@pytest.fixture
def paths():
    """테스트 URL로 만든 OpenAPI 문서의 paths."""
    schema = SchemaGenerator(patterns=urlpatterns).get_schema(request=None, public=True)
    assert "ErrorResponse" in schema["components"]["schemas"]
    return schema["paths"]


def body(operation, status):
    """응답 하나의 JSON schema."""
    return operation["responses"][status]["content"]["application/json"]["schema"]


def test_success_is_wrapped(paths):
    schema = body(paths["/api/v1/rooms/{id}/"]["get"], "200")
    assert list(schema["properties"]) == ["code", "message", "data"]
    assert schema["properties"]["data"] == {"$ref": "#/components/schemas/Classroom"}
    assert "data" in body(paths["/api/v1/rooms/"]["post"], "201")["properties"]


def test_list_keeps_pagination_inside_data(paths):
    data = body(paths["/api/v1/rooms/"]["get"], "200")["properties"]["data"]
    assert data == {"$ref": "#/components/schemas/PaginatedClassroomList"}


def test_delete_is_documented_as_200(paths):
    responses = paths["/api/v1/rooms/{id}/"]["delete"]["responses"]
    assert "204" not in responses
    assert "data" in body(paths["/api/v1/rooms/{id}/"]["delete"], "200")["properties"]


@pytest.mark.parametrize(
    ("path_", "method", "errors"),
    [
        ("/api/v1/rooms/", "get", {"400", "401", "403", "500"}),
        ("/api/v1/rooms/", "post", {"400", "401", "403", "500"}),
        ("/api/v1/rooms/{id}/", "get", {"401", "403", "404", "500"}),
        ("/api/v1/public/", "get", {"500"}),
    ],
)
def test_common_errors(paths, path_, method, errors):
    operation = paths[path_][method]
    assert {s for s in operation["responses"] if s >= "400"} == errors
    for status in errors:
        assert body(operation, status) == {"$ref": "#/components/schemas/ErrorResponse"}


def test_file_response_is_not_wrapped(paths):
    content = paths["/api/v1/file/"]["get"]["responses"]["200"]["content"]
    assert list(content) == ["application/pdf"]


def test_tags_follow_domain(paths):
    assert paths["/api/v1/rooms/"]["get"]["tags"] == ["rooms"]


@pytest.mark.parametrize("url", ["/api/docs/", "/api/schema/"])
def test_docs_open(client, url):
    assert client.get(url).status_code == 200


@pytest.mark.django_db
def test_prod_style_docs_are_protected(client, monkeypatch):
    from drf_spectacular.views import SpectacularJSONAPIView
    from rest_framework.authentication import SessionAuthentication
    from rest_framework.permissions import IsAdminUser

    monkeypatch.setattr(SpectacularJSONAPIView, "permission_classes", [IsAdminUser])
    monkeypatch.setattr(SpectacularJSONAPIView, "authentication_classes", [SessionAuthentication])
    response = client.get("/api/schema/")
    assert response.status_code in (401, 403)
    assert "paths" not in response.json()
