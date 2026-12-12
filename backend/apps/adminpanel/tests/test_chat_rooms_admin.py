"""채팅방 관리 API 테스트 (목록 · 만들기 · 고치기 · 닫기 · 기업 고르기)."""

import threading

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.chat.models import ChatRoom, ChatRoomMember
from apps.chat.room_admin import create_room
from apps.chat.services import ensure_default_room, join_default_rooms, send_message
from apps.common.exceptions import BusinessError
from apps.companies.models import Company

pytestmark = pytest.mark.django_db

URL = "/api/v1/admin/chat-rooms/"
COMPANIES = "/api/v1/admin/companies/"


def detail_url(pk):
    return f"{URL}{pk}/"


def make_user(name, classroom=None, **kwargs):
    kwargs.setdefault("status", User.Status.APPROVED)
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(
        f"{name}@example.com", "wekey-test-1234", name=name, classroom=classroom, **kwargs
    )


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


@pytest.fixture
def classes():
    """테스트 전용 반 두 개."""
    return [
        Classroom.objects.create(
            name=f"테스트 99기 서울 {n}반", cohort=99, region="서울", class_number=n
        )
        for n in (1, 2)
    ]


@pytest.fixture
def users(classes):
    """우리 반 반장 · 일반, 다른 반 반장, 루트. 반 사용자는 반 전체방에 들어가 있다."""
    mine, other = classes
    users = {
        "leader": make_user("leader", mine, role=User.Role.LEADER),
        "member": make_user("member", mine),
        "other_leader": make_user("oleader", other, role=User.Role.LEADER),
        "root": make_user("root", role=User.Role.ROOT),
    }
    for key in ("leader", "member", "other_leader"):
        join_default_rooms(users[key])
    return users


@pytest.fixture
def company():
    return Company.objects.create(name="테스트기업")


def names(response):
    assert response.status_code == 200, response.json()
    return [item["name"] for item in response.json()["data"]["results"]]


def create(user, **body):
    body.setdefault("room_type", "topic")
    return client_for(user).post(URL, body, format="json")


# 목록


def test_leader_sees_own_class_rooms(classes, users):
    mine, _ = classes
    ChatRoom.objects.create(classroom=mine, name="코테", room_type="topic", is_archived=True)

    response = client_for(users["leader"]).get(URL)

    # 열린 방 먼저, 다른 반 방은 안 보인다
    assert names(response) == ["테스트 99기 서울 1반 전체", "코테"]
    first = response.json()["data"]["results"][0]
    assert first["class"] == {"id": mine.pk, "name": mine.name}
    assert first["member_count"] == 2
    assert first["is_default"] is True
    assert first["room_type"] == "all"


def test_root_sees_all_or_chosen_class(classes, users):
    _, other = classes
    root = client_for(users["root"])

    # 마이그레이션이 만든 반의 방도 있을 수 있어 포함 여부만 본다
    assert {"테스트 99기 서울 1반 전체", "테스트 99기 서울 2반 전체"} <= set(names(root.get(URL)))
    assert names(root.get(URL, {"class_id": other.pk})) == ["테스트 99기 서울 2반 전체"]


def test_member_cannot_manage(users):
    assert client_for(users["member"]).get(URL).status_code == 403
    assert create(users["member"], name="코테").status_code == 403


# 만들기


def test_leader_creates_topic_room_in_own_class(classes, users):
    mine, other = classes

    # 반장이 보낸 class_id는 무시하고 자기 반에 만든다
    response = create(users["leader"], name=" 코테 ", description="문제 풀이", class_id=other.pk)

    assert response.status_code == 201, response.json()
    data = response.json()["data"]
    assert data["class"]["id"] == mine.pk
    assert data["name"] == "코테"
    assert data["is_default"] is False
    assert data["member_count"] == 0
    assert data["created_by"] == {"id": users["leader"].pk, "name": "leader"}


def test_default_room_joins_current_members(classes, users):
    mine, _ = classes
    make_user("pending", mine, status=User.Status.PENDING)
    make_user("inactive", mine, is_active=False)

    response = create(users["leader"], name="공지방", is_default=True)

    room = ChatRoom.objects.get(pk=response.json()["data"]["id"])
    joined = set(room.members.values_list("user__name", flat=True))
    assert joined == {"leader", "member"}


def test_root_must_choose_class(users):
    response = create(users["root"], name="코테")

    assert response.status_code == 400
    assert "class_id" in response.json()["details"]


def test_root_creates_in_chosen_class(classes, users):
    _, other = classes

    response = create(users["root"], name="코테", class_id=other.pk)

    assert response.status_code == 201
    assert response.json()["data"]["class"]["id"] == other.pk


def test_company_room_needs_company(users, company):
    assert create(users["leader"], room_type="company", name="기업방").status_code == 400
    assert create(users["leader"], name="코테", company_id=company.pk).status_code == 400

    response = create(users["leader"], room_type="company", name="기업방", company_id=company.pk)

    assert response.status_code == 201
    assert response.json()["data"]["company"] == {"id": company.pk, "name": "테스트기업"}


def test_hidden_company_cannot_be_chosen(users, company):
    company.is_hidden = True
    company.save()

    response = create(users["leader"], room_type="company", name="기업방", company_id=company.pk)

    assert response.status_code == 400


@pytest.mark.parametrize(
    "body",
    [
        {"name": "테스트 99기 서울 1반 전체"},
        {"name": "다른 이름", "room_type": "all"},
    ],
)
def test_duplicate_name_or_second_class_room_is_409(users, body):
    response = create(users["leader"], **body)

    assert response.status_code == 409
    assert response.json()["code"] == "CHAT_ROOM_DUPLICATED"


def test_duplicate_company_room_is_409(users, company):
    create(users["leader"], room_type="company", name="기업방", company_id=company.pk)

    response = create(users["leader"], room_type="company", name="기업방2", company_id=company.pk)

    assert response.status_code == 409


def test_same_name_in_other_class_is_allowed(users):
    create(users["leader"], name="코테")

    assert create(users["other_leader"], name="코테").status_code == 201


@pytest.mark.parametrize(
    "body", [{"name": ""}, {"name": "가" * 51}, {"room_type": "dm", "name": "a"}]
)
def test_invalid_body_is_400(users, body):
    assert client_for(users["leader"]).post(URL, body, format="json").status_code == 400


# 고치기 · 닫기


def test_rename_and_describe(classes, users):
    room = ensure_default_room(classes[0])

    response = client_for(users["leader"]).patch(
        detail_url(room.pk), {"name": "우리 반", "description": "아무 얘기"}, format="json"
    )

    assert response.status_code == 200, response.json()
    assert response.json()["data"]["name"] == "우리 반"
    room.refresh_from_db()
    assert (room.name, room.description) == ("우리 반", "아무 얘기")


def test_renamed_class_room_is_not_created_again(classes, users):
    """반 전체방 이름을 바꾼 뒤 승인된 사람도 같은 방에 들어간다."""
    mine, _ = classes
    room = ensure_default_room(mine)
    client_for(users["leader"]).patch(detail_url(room.pk), {"name": "우리 반"}, format="json")

    newcomer = make_user("newcomer", mine)
    join_default_rooms(newcomer)

    assert ChatRoom.objects.filter(classroom=mine, room_type="all").count() == 1
    assert ChatRoomMember.objects.filter(room=room, user=newcomer).exists()


def test_rename_to_existing_name_is_409(classes, users):
    mine, _ = classes
    room = ChatRoom.objects.create(classroom=mine, name="코테", room_type="topic")

    response = client_for(users["leader"]).patch(
        detail_url(room.pk), {"name": "테스트 99기 서울 1반 전체"}, format="json"
    )

    assert response.status_code == 409


def test_archive_hides_room_and_blocks_messages(classes, users):
    room = ensure_default_room(classes[0])

    response = client_for(users["leader"]).patch(
        detail_url(room.pk), {"is_archived": True}, format="json"
    )

    assert response.json()["data"]["is_archived"] is True
    assert client_for(users["member"]).get("/api/v1/chat-rooms/").json()["data"] == []
    with pytest.raises(BusinessError):
        send_message(users["member"], ChatRoom.objects.get(pk=room.pk), "안녕")


def test_reopen_default_room_joins_members_approved_meanwhile(classes, users):
    mine, _ = classes
    room = ensure_default_room(mine)
    leader = client_for(users["leader"])
    leader.patch(detail_url(room.pk), {"is_archived": True}, format="json")
    # 닫힌 동안 승인된 사람은 기본 방에 들어가지 못했다
    newcomer = make_user("newcomer", mine)
    join_default_rooms(newcomer)
    assert not ChatRoomMember.objects.filter(room=room, user=newcomer).exists()

    leader.patch(detail_url(room.pk), {"is_archived": False}, format="json")

    assert ChatRoomMember.objects.filter(room=room, user=newcomer).exists()


def test_patch_keeps_last_message_at(classes, users):
    room = ensure_default_room(classes[0])
    send_message(users["member"], room, "안녕")
    room.refresh_from_db()

    client_for(users["leader"]).patch(detail_url(room.pk), {"name": "우리 반"}, format="json")

    assert ChatRoom.objects.get(pk=room.pk).last_message_at == room.last_message_at


def test_other_class_room_is_404_for_leader_but_root_can_edit(classes, users):
    other_room = ensure_default_room(classes[1])

    response = client_for(users["leader"]).patch(
        detail_url(other_room.pk), {"name": "남의 방"}, format="json"
    )
    assert response.status_code == 404

    response = client_for(users["root"]).patch(
        detail_url(other_room.pk), {"name": "고친 방"}, format="json"
    )
    assert response.status_code == 200


# 기업 고르기


def test_company_options_search_by_name(users):
    Company.objects.create(name="카카오")
    Company.objects.create(name="카카오뱅크")
    Company.objects.create(name="숨긴 카카오", is_hidden=True)
    Company.objects.create(name="네이버")

    response = client_for(users["leader"]).get(COMPANIES, {"q": "카카오"})

    assert response.status_code == 200
    assert [item["name"] for item in response.json()["data"]] == ["카카오", "카카오뱅크"]
    assert client_for(users["member"]).get(COMPANIES).status_code == 403


# 동시성


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_concurrent_class_room_creation_makes_one(classes, users):
    """반 전체방을 동시에 두 번 만들어도 하나만 생긴다 (반 행을 잠가 차례로 검사)."""
    mine, _ = classes
    ChatRoom.objects.filter(classroom=mine).delete()
    start = threading.Barrier(2)
    results = []

    def make(name):
        try:
            start.wait(5)
            create_room(users["leader"], mine, {"room_type": "all", "name": name})
            results.append("created")
        except BusinessError as error:
            results.append(error.code)
        finally:
            connection.close()

    threads = [threading.Thread(target=make, args=(name,)) for name in ("전체 A", "전체 B")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)

    assert sorted(results) == ["CHAT_ROOM_DUPLICATED", "created"]
    assert ChatRoom.objects.filter(classroom=mine, room_type="all").count() == 1
