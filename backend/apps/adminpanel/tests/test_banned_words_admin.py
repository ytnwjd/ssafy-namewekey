"""금칙어 관리 API."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.common.models import BannedWord

pytestmark = pytest.mark.django_db

LIST = "/api/v1/admin/banned-words/"


def make_user(name, **kwargs):
    kwargs.setdefault("status", User.Status.APPROVED)
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(f"{name}@example.com", "wekey-test-1234", name=name, **kwargs)


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


@pytest.fixture
def setup():
    mine, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    other = Classroom.objects.create(name="다른 반", cohort=16, region="서울", class_number=1)
    root = make_user("root", role=User.Role.ROOT)
    return {
        "mine": mine,
        "other": other,
        "root": root,
        "leader": make_user("leader", role=User.Role.LEADER, classroom=mine),
        "member": make_user("member", classroom=mine),
        "global": BannedWord.objects.create(word="전체금지", created_by=root),
        "mine_word": BannedWord.objects.create(word="우리반금지", classroom=mine),
        "other_word": BannedWord.objects.create(word="다른반금지", classroom=other),
    }


def words(user):
    body = client_for(user).get(LIST).json()
    return sorted(row["word"] for row in body["data"]["results"])


def test_leader_sees_global_and_own_class_words(setup):
    assert words(setup["leader"]) == ["우리반금지", "전체금지"]
    assert words(setup["root"]) == ["다른반금지", "우리반금지", "전체금지"]


def test_list_row_shape(setup):
    rows = client_for(setup["leader"]).get(LIST).json()["data"]["results"]
    row = next(row for row in rows if row["word"] == "전체금지")
    row.pop("created_at")

    assert row == {
        "id": setup["global"].id,
        "word": "전체금지",
        "is_active": True,
        "created_by": {"id": setup["root"].id, "name": "root"},
        "class": None,
    }


def test_member_cannot_use_api(setup):
    assert client_for(setup["member"]).get(LIST).status_code == 403


def test_leader_adds_to_own_class_even_if_other_class_is_sent(setup):
    response = client_for(setup["leader"]).post(
        LIST, {"word": "  New   WORD ", "class_id": setup["other"].id}, format="json"
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert (data["word"], data["class"]["id"]) == ("new word", setup["mine"].id)
    assert BannedWord.objects.get(word="new word").created_by == setup["leader"]


def test_root_adds_global_and_class_words(setup):
    client = client_for(setup["root"])

    global_word = client.post(LIST, {"word": "새전체", "class_id": None}, format="json")
    class_word = client.post(LIST, {"word": "새전체", "class_id": setup["other"].id}, format="json")

    assert global_word.status_code == 201 and global_word.json()["data"]["class"] is None
    assert class_word.status_code == 201
    assert class_word.json()["data"]["class"]["id"] == setup["other"].id


@pytest.mark.parametrize("word", ["우리반금지", " 우리반금지 "])
def test_duplicate_is_409(setup, word):
    response = client_for(setup["leader"]).post(LIST, {"word": word}, format="json")

    assert response.status_code == 409
    assert response.json()["code"] == "BANNED_WORD_DUPLICATED"


def test_blank_word_is_400(setup):
    response = client_for(setup["leader"]).post(LIST, {"word": "   "}, format="json")

    assert response.status_code == 400


def test_leader_deletes_own_class_word(setup):
    response = client_for(setup["leader"]).delete(f"{LIST}{setup['mine_word'].id}/")

    assert response.status_code == 200 and response.json()["data"] is None
    assert not BannedWord.objects.filter(pk=setup["mine_word"].pk).exists()


def test_leader_cannot_delete_global_or_other_class_word(setup):
    client = client_for(setup["leader"])

    assert client.delete(f"{LIST}{setup['global'].id}/").status_code == 403
    assert client.delete(f"{LIST}{setup['other_word'].id}/").status_code == 404
    assert BannedWord.objects.count() == 3


def test_root_deletes_any_word(setup):
    client = client_for(setup["root"])

    assert client.delete(f"{LIST}{setup['global'].id}/").status_code == 200
    assert client.delete(f"{LIST}{setup['other_word'].id}/").status_code == 200
