"""권한과 반 범위 테스트."""

import pytest
from django.urls import path
from django.utils import timezone
from rest_framework import generics, serializers
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.common.permissions import ClassScopedMixin, IsClassLeader, IsRootAdmin

pytestmark = [pytest.mark.django_db, pytest.mark.urls(__name__)]


class DefaultView(APIView):
    """권한을 지정하지 않은 view."""

    def get(self, request):
        return Response("ok")


class RootView(DefaultView):
    """루트 전용 view."""

    permission_classes = [IsRootAdmin]


class UserSerializer(serializers.ModelSerializer):
    """테스트용 사용자 출력."""

    class Meta:
        model = User
        fields = ["email"]


class ScopedList(ClassScopedMixin, generics.ListAPIView):
    """반 범위가 있는 관리자 목록."""

    permission_classes = [IsClassLeader]
    queryset = User.objects.order_by("id")
    serializer_class = UserSerializer


class ScopedDetail(ClassScopedMixin, generics.RetrieveAPIView):
    """반 범위가 있는 관리자 상세."""

    permission_classes = [IsClassLeader]
    queryset = User.objects.all()
    serializer_class = UserSerializer


class UnscopedDetail(generics.RetrieveAPIView):
    """mixin 없이 객체 권한만 검사하는 상세."""

    permission_classes = [IsClassLeader]
    queryset = User.objects.all()
    serializer_class = UserSerializer


class MemberList(ScopedList):
    """일반 사용자도 쓰는 반별 목록. 반 경로를 바꿔 쓰는 예."""

    permission_classes = DefaultView.permission_classes
    class_scope_field = "reviewed_by__classroom"


urlpatterns = [
    path("api/v1/default/", DefaultView.as_view()),
    path("api/v1/root/", RootView.as_view()),
    path("api/v1/scoped/", ScopedList.as_view()),
    path("api/v1/scoped/<int:pk>/", ScopedDetail.as_view()),
    path("api/v1/unscoped/<int:pk>/", UnscopedDetail.as_view()),
    path("api/v1/members/", MemberList.as_view()),
]


def make_user(email, **kwargs):
    """승인된 사용자를 만든다."""
    kwargs.setdefault("status", User.Status.APPROVED)
    return User.objects.create_user(
        f"{email}@example.com", name=email, terms_agreed_at=timezone.now(), **kwargs
    )


@pytest.fixture
def users():
    """두 반의 사용자와 루트."""
    mine = Classroom.objects.get()
    other = Classroom.objects.create(name="다른 반", cohort=16, region="대전", class_number=6)
    return {
        "member": make_user("member", classroom=mine),
        "leader": make_user("leader", classroom=mine, role=User.Role.LEADER),
        "other": make_user("other", classroom=other),
        "root": User.objects.create_superuser("root@example.com", name="root"),
    }


def get(user, url):
    """실제 access 토큰으로 GET 요청을 보낸다. user가 None이면 로그인하지 않는다."""
    client = APIClient()
    if user is not None:
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client.get(url)


def result(response):
    """상태 코드와 code만 꺼낸다."""
    return response.status_code, response.json()["code"]


def emails(response):
    """목록에 나온 사용자의 이메일 앞부분."""
    return {row["email"].split("@")[0] for row in response.json()["data"]["results"]}


ALL_URLS = ["/api/v1/default/", "/api/v1/root/", "/api/v1/scoped/"]
OK = (200, "SUCCESS")
DENIED = (403, "PERMISSION_DENIED")
NOT_FOUND = (404, "NOT_FOUND")


@pytest.mark.parametrize("url", ALL_URLS)
def test_anonymous_gets_401(url):
    response = get(None, url)
    assert result(response) == (401, "TOKEN_INVALID")
    assert response.headers["WWW-Authenticate"].startswith("Bearer")


@pytest.mark.parametrize("url", ALL_URLS)
def test_invalid_token_gets_401(url):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer wrong")
    assert result(client.get(url)) == (401, "TOKEN_INVALID")


def test_deactivated_user_gets_401():
    user = make_user("stopped", is_active=False)
    assert result(get(user, "/api/v1/default/")) == (401, "TOKEN_INVALID")


@pytest.mark.parametrize("url", ALL_URLS)
@pytest.mark.parametrize("status", [User.Status.PENDING, User.Status.REJECTED])
@pytest.mark.parametrize("role", list(User.Role))
def test_unapproved_user_is_blocked_everywhere(url, status, role):
    user = make_user("waiting", status=status, role=role, classroom=Classroom.objects.get())
    assert result(get(user, url)) == (403, "ACCOUNT_NOT_APPROVED")


@pytest.mark.parametrize(
    ("role", "default", "root", "leader"),
    [
        ("member", OK, DENIED, DENIED),
        ("leader", OK, DENIED, OK),
        ("root", OK, OK, OK),
    ],
)
def test_roles(users, role, default, root, leader):
    user = users[role]
    assert result(get(user, "/api/v1/default/")) == default
    assert result(get(user, "/api/v1/root/")) == root
    assert result(get(user, "/api/v1/scoped/")) == leader


def test_leader_without_class_is_denied():
    leader = make_user("leader", role=User.Role.LEADER)
    assert result(get(leader, "/api/v1/scoped/")) == DENIED


def test_django_superuser_flag_does_not_grant_root_role(users):
    member = users["member"]
    member.is_superuser = member.is_staff = True
    member.save()
    assert result(get(member, "/api/v1/root/")) == DENIED


def test_leader_list_is_limited_to_own_class(users):
    assert emails(get(users["leader"], "/api/v1/scoped/")) == {"member", "leader"}


def test_leader_cannot_choose_another_class(users):
    url = f"/api/v1/scoped/?class_id={users['other'].classroom_id}"
    assert emails(get(users["leader"], url)) == {"member", "leader"}


def test_root_sees_every_class_or_chosen_one(users):
    root = users["root"]
    assert emails(get(root, "/api/v1/scoped/")) == {"member", "leader", "other", "root"}
    url = f"/api/v1/scoped/?class_id={users['other'].classroom_id}"
    assert emails(get(root, url)) == {"other"}


@pytest.mark.parametrize("value", ["abc", "-1", "1.5", "²", "9" * 30])
def test_root_class_id_must_be_valid(users, value):
    response = get(users["root"], f"/api/v1/scoped/?class_id={value}")
    assert result(response) == (400, "VALIDATION_ERROR")
    assert list(response.json()["details"]) == ["class_id"]


def test_unknown_class_id_is_empty(users):
    assert emails(get(users["root"], f"/api/v1/scoped/?class_id={'9' * 19}")) == set()


@pytest.mark.parametrize("kind", ["scoped", "unscoped"])
def test_other_class_detail_is_404(users, kind):
    def detail(user, target):
        return result(get(users[user], f"/api/v1/{kind}/{users[target].pk}/"))

    assert detail("leader", "member") == OK
    assert detail("leader", "other") == NOT_FOUND
    assert detail("root", "other") == OK


def test_only_root_handles_objects_without_class(users):
    url = f"/api/v1/unscoped/{users['root'].pk}/"
    assert result(get(users["leader"], url)) == DENIED
    assert result(get(users["root"], url)) == OK


def test_scope_field_can_follow_relations(users):
    users["other"].reviewed_by = users["leader"]
    users["other"].save()
    assert emails(get(users["member"], "/api/v1/members/")) == {"other"}


def test_user_without_class_sees_nothing():
    assert emails(get(make_user("alone"), "/api/v1/members/")) == set()
