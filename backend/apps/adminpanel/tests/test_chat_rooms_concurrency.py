"""채팅방 관리 동시성 테스트.

각 테스트는 한 요청이 잠금을 쥔 채 멈춘 사이 다른 요청을 시작하고, 둘 다 끝난 뒤 결과를 본다.
- 같은 반 방 만들기 · 고치기는 반 행 잠금으로 한 번에 하나씩 → 중복은 500이 아니라 409
- 방 고치기와 메시지 보내기가 겹쳐도 last_message_at · 이름 둘 다 남는다
- 기본 방 만들기 · 다시 열기와 가입 승인이 겹쳐도 새로 승인된 사람이 기본 방에 들어간다
- 잠그는 순서가 반 → 채팅방으로 같아서 교착이 생기지 않는다
"""

import threading

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.models import Classroom, User
from apps.chat import room_admin
from apps.chat.models import ChatRoom, ChatRoomMember
from apps.chat.room_admin import create_room, update_room
from apps.chat.services import ensure_default_room, join_default_rooms, send_message
from apps.common.exceptions import BusinessError

# 다른 연결(스레드)이 데이터를 봐야 해서 실제로 커밋한다. 마이그레이션 시드는 끝나고 되살린다
pytestmark = pytest.mark.django_db(transaction=True, serialized_rollback=True)

PAUSED = "paused"


def make_user(name, classroom=None, **kwargs):
    kwargs.setdefault("status", User.Status.APPROVED)
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(
        f"{name}@example.com", "wekey-test-1234", name=name, classroom=classroom, **kwargs
    )


@pytest.fixture
def classroom():
    return Classroom.objects.create(
        name="테스트 99기 동시성반", cohort=99, region="서울", class_number=9
    )


@pytest.fixture
def leader(classroom):
    user = make_user("leader", classroom, role=User.Role.LEADER)
    join_default_rooms(user)
    return user


class Race:
    """스레드 두 개로 요청을 겹친다. 결과(성공 · 에러 코드)를 이름별로 모은다."""

    def __init__(self):
        self.paused = threading.Event()
        self.resume = threading.Event()
        self.results = {}

    def pause_here(self):
        """멈출 스레드 안에서 부른다. 잠금을 쥔 채 다른 요청이 시작될 때까지 기다린다."""
        if threading.current_thread().name == PAUSED:
            self.paused.set()
            assert self.resume.wait(10)

    def start(self, name, target):
        def body():
            try:
                target()
                self.results[name] = "ok"
            except BusinessError as error:
                self.results[name] = error.code
            except Exception as error:  # 교착 · 500이 나면 테스트에 그대로 남긴다
                self.results[name] = repr(error)
            finally:
                connection.close()

        thread = threading.Thread(target=body, name=name)
        thread.start()
        return thread

    def run(self, first, second):
        """first를 멈춘 사이 second를 시작한다. second가 잠금을 기다리는지 돌려준다."""
        holder = self.start(PAUSED, first)
        assert self.paused.wait(10), self.results
        waiter = self.start("second", second)
        waiter.join(0.5)
        second_waited = waiter.is_alive()
        self.resume.set()
        holder.join(10)
        waiter.join(10)
        assert not holder.is_alive() and not waiter.is_alive(), "끝나지 않았어요 (교착 의심)"
        return second_waited


def pause_in(monkeypatch, race, name):
    """room_admin의 함수 하나가 불릴 때 멈추게 한다 (그 시점에는 반 · 방 잠금을 쥐고 있다)."""
    original = getattr(room_admin, name)

    def paused(*args, **kwargs):
        race.pause_here()
        return original(*args, **kwargs)

    monkeypatch.setattr(room_admin, name, paused)


def test_same_name_created_at_once_is_one_room_and_409(monkeypatch, classroom, leader):
    race = Race()
    pause_in(monkeypatch, race, "_check_room_unique")
    data = {"room_type": "topic", "name": "코테"}

    waited = race.run(
        lambda: create_room(leader, classroom, dict(data)),
        lambda: create_room(leader, classroom, dict(data)),
    )

    assert waited  # 반 행 잠금 때문에 두 번째 요청이 기다렸다
    assert race.results == {PAUSED: "ok", "second": "CHAT_ROOM_DUPLICATED"}
    assert ChatRoom.objects.filter(classroom=classroom, name="코테").count() == 1


def test_two_rooms_renamed_to_same_name_at_once(monkeypatch, classroom, leader):
    first = ChatRoom.objects.create(classroom=classroom, name="A", room_type="topic")
    second = ChatRoom.objects.create(classroom=classroom, name="B", room_type="topic")
    race = Race()
    pause_in(monkeypatch, race, "_check_room_unique")

    race.run(
        lambda: update_room(first, {"name": "코테"}),
        lambda: update_room(second, {"name": "코테"}),
    )

    assert race.results == {PAUSED: "ok", "second": "CHAT_ROOM_DUPLICATED"}
    assert ChatRoom.objects.filter(classroom=classroom, name="코테").count() == 1


def test_rename_and_message_at_once_keep_both(monkeypatch, classroom, leader):
    room = ensure_default_room(classroom)
    race = Race()
    pause_in(monkeypatch, race, "_check_room_unique")

    waited = race.run(
        lambda: update_room(room, {"name": "우리 반"}),
        lambda: send_message(leader, room, "안녕"),
    )

    assert waited  # 메시지 저장이 방 행 잠금을 기다렸다
    assert race.results == {PAUSED: "ok", "second": "ok"}
    room.refresh_from_db()
    assert room.name == "우리 반"
    assert room.last_message_at == room.messages.get().created_at


def approve(user):
    """가입 승인과 같은 흐름: 한 트랜잭션에서 승인 상태로 바꾸고 기본 방에 넣는다."""
    with transaction.atomic():
        User.objects.filter(pk=user.pk).update(status=User.Status.APPROVED)
        user.status = User.Status.APPROVED
        join_default_rooms(user)


def test_default_room_created_during_approval_gets_newcomer(monkeypatch, classroom, leader):
    newcomer = make_user("newcomer", classroom, status=User.Status.PENDING)
    race = Race()
    pause_in(monkeypatch, race, "join_class_members")
    holder = {}

    def make_default_room():
        holder["room"] = create_room(
            leader, classroom, {"room_type": "topic", "name": "공지방", "is_default": True}
        )

    waited = race.run(make_default_room, lambda: approve(newcomer))

    # 방을 만드는 쪽이 사람을 넣을 때는 아직 승인 전이었지만, 승인 쪽이 방이 생긴 뒤 넣는다
    assert waited
    assert race.results == {PAUSED: "ok", "second": "ok"}
    assert ChatRoomMember.objects.filter(room=holder["room"], user=newcomer).exists()


def test_default_room_reopened_during_approval_gets_newcomer(monkeypatch, classroom, leader):
    room = ensure_default_room(classroom)
    update_room(room, {"is_archived": True})
    newcomer = make_user("newcomer", classroom, status=User.Status.PENDING)
    race = Race()
    pause_in(monkeypatch, race, "join_class_members")

    waited = race.run(lambda: update_room(room, {"is_archived": False}), lambda: approve(newcomer))

    assert waited
    assert race.results == {PAUSED: "ok", "second": "ok"}
    assert ChatRoomMember.objects.filter(room=room, user=newcomer).count() == 1
