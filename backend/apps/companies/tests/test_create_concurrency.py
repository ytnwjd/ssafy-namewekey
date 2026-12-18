"""기업 추가 동시성 테스트 (리뷰: 별칭이 겹치는 동시 요청이 둘 다 201이 되던 문제).

앞 요청이 잠금을 쥔 채 멈춘 사이 뒤 요청을 보내고, 둘 다 끝난 뒤 결과를 본다.
"""

import threading

import pytest
from django.db import connection
from django.utils import timezone

from apps.accounts.models import Classroom, User
from apps.common.exceptions import BusinessError
from apps.companies import services
from apps.companies.models import Company
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection

# 다른 연결(스레드)이 데이터를 봐야 해서 실제로 커밋한다. 마이그레이션 시드는 끝나고 되살린다
pytestmark = pytest.mark.django_db(transaction=True, serialized_rollback=True)

PAUSED = "paused"


@pytest.fixture
def user():
    classroom = Classroom.objects.create(
        name="테스트 99기 동시성반", cohort=99, region="서울", class_number=9
    )
    return User.objects.create_user(
        "race@example.com",
        "wekey-test-1234",
        name="동시",
        classroom=classroom,
        status=User.Status.APPROVED,
        terms_agreed_at=timezone.now(),
    )


def data(name, aliases=()):
    return {"name": name, "aliases": list(aliases), "industry": ""}


def race(monkeypatch, first, second):
    """first가 기업을 저장하고 위키를 만들기 직전(잠금을 쥔 채)에 멈춘 사이 second를 보낸다."""
    paused, resume = threading.Event(), threading.Event()
    results = {}
    real = services.create_company_wiki

    def pause_then_create(company, user):
        if threading.current_thread().name == PAUSED:
            paused.set()
            assert resume.wait(10)
        return real(company, user)

    monkeypatch.setattr(services, "create_company_wiki", pause_then_create)

    def start(name, target):
        def body():
            try:
                target()
                results[name] = "ok"
            except BusinessError as error:
                results[name] = error.code
            except Exception as error:  # 500 · 교착이면 그대로 남긴다
                results[name] = repr(error)
            finally:
                connection.close()

        thread = threading.Thread(target=body, name=name)
        thread.start()
        return thread

    holder = start(PAUSED, first)
    assert paused.wait(10), results
    waiter = start("second", second)
    waiter.join(0.5)
    waited = waiter.is_alive()
    resume.set()
    holder.join(10)
    waiter.join(10)
    assert not holder.is_alive() and not waiter.is_alive(), "끝나지 않았어요 (교착 의심)"
    return waited, results


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (data("동시회사A", ["같은별칭"]), data("동시회사B", ["같은 별칭"])),
        (data("동시회사A"), data("동시회사B", ["동시회사a"])),
        (data("동시회사A", ["동시회사B"]), data("동시회사B")),
    ],
    ids=["same-alias", "name-vs-alias", "alias-vs-name"],
)
def test_overlapping_companies_at_once_make_one(monkeypatch, user, first, second):
    waited, results = race(
        monkeypatch,
        lambda: services.create_company(user, dict(first)),
        lambda: services.create_company(user, dict(second)),
    )

    assert waited  # 뒤 요청이 잠금을 기다렸다
    assert results == {PAUSED: "ok", "second": "COMPANY_DUPLICATED"}
    assert Company.objects.filter(name__startswith="동시회사").count() == 1
    assert WikiDocument.objects.filter(company__name__startswith="동시회사").count() == 1
    document = WikiDocument.objects.get(company__name__startswith="동시회사")
    assert WikiSection.objects.filter(document=document).count() == 6
    assert WikiRevision.objects.filter(document=document).count() == 6


def test_different_companies_at_once_both_succeed(monkeypatch, user):
    _, results = race(
        monkeypatch,
        lambda: services.create_company(user, data("동시회사A")),
        lambda: services.create_company(user, data("동시회사B")),
    )

    assert results == {PAUSED: "ok", "second": "ok"}
    assert Company.objects.filter(name__startswith="동시회사").count() == 2
