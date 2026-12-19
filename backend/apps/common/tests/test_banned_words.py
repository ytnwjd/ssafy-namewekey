"""금칙어 필터."""

import pytest
from django.db import IntegrityError, transaction

from apps.accounts.models import Classroom
from apps.common.banned_words import check_banned_words, find_banned_word, normalize_word
from apps.common.exceptions import BusinessError
from apps.common.models import BannedWord

pytestmark = pytest.mark.django_db


@pytest.fixture
def classes():
    mine, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    other = Classroom.objects.create(name="다른 반", cohort=16, region="서울", class_number=1)
    return mine, other


def test_normalize_word():
    assert normalize_word("  Bad   WORD ") == "bad word"
    assert normalize_word("   ") == ""


def test_finds_global_word_ignoring_case_and_spaces():
    BannedWord.objects.create(word="바보")
    BannedWord.objects.create(word="bad word")

    assert find_banned_word("너 바 보 야") == "바보"
    assert find_banned_word("BADWORD!") == "bad word"
    assert find_banned_word("괜찮은 글", "") is None


def test_class_words_apply_only_to_that_class(classes):
    mine, other = classes
    BannedWord.objects.create(word="우리반만", classroom=mine)

    assert find_banned_word("우리반만 금지", classroom_id=mine.id) == "우리반만"
    assert find_banned_word("우리반만 금지", classroom_id=other.id) is None
    # 반이 없는 글(기업 위키)은 모든 반 단어만 본다
    assert find_banned_word("우리반만 금지") is None


def test_inactive_word_is_ignored():
    BannedWord.objects.create(word="꺼둔말", is_active=False)

    assert find_banned_word("꺼둔말") is None


def test_longer_word_is_reported_first():
    BannedWord.objects.create(word="나쁜")
    BannedWord.objects.create(word="나쁜말")

    assert find_banned_word("나쁜말 하지 마") == "나쁜말"


def test_check_raises_business_error_with_word(classes):
    BannedWord.objects.create(word="금지어", classroom=classes[0])

    with pytest.raises(BusinessError) as error:
        check_banned_words("제목", "본문에 금지어", classroom_id=classes[0].id)

    assert (error.value.code, error.value.status_code) == ("BANNED_WORD_INCLUDED", 400)
    assert error.value.details == {"word": "금지어"}
    check_banned_words("문제없는 본문", classroom_id=classes[0].id)


def test_same_word_is_unique_per_scope_including_all_classes(classes):
    BannedWord.objects.create(word="중복")
    BannedWord.objects.create(word="중복", classroom=classes[0])

    with pytest.raises(IntegrityError), transaction.atomic():
        BannedWord.objects.create(word="중복")
    with pytest.raises(IntegrityError), transaction.atomic():
        BannedWord.objects.create(word="중복", classroom=classes[0])
