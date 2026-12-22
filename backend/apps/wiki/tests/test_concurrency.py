"""위키 동시성 테스트.

- 섹션 편집과 구조 변경(하위 섹션 추가 · 삭제 · 순서 변경)이 동시에 와도 교착되지 않는다.
  모든 경로가 문서 → 섹션 순서로 잠가야 한다. 편집이 섹션을 먼저 잠그면
  "편집: 섹션 잠금 → 문서 대기" · "구조 변경: 문서 잠금 → 섹션 대기"로 서로를 기다린다.
- 같은 버전으로 동시에 저장하면 한 명만 저장되고, 나머지는 먼저 저장한 사람 이름이 든 충돌을 받는다.
- 문서를 동시에 열어도 조회 수가 빠지지 않고, 편집 화면(purpose=edit)으로 연 것은 세지 않는다.
"""

import threading

import pytest
from django.db import connection

from apps.common import banned_words
from apps.common.exceptions import BusinessError
from apps.wiki import services
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection
from apps.wiki.services import (
    add_subsection,
    delete_subsection,
    reorder_subsections,
    update_section,
)
from apps.wiki.tests.test_subsections import (
    classroom,
    client_for,
    document,
    job_status,
    make_user,
    owner,
)

__all__ = ["classroom", "document", "job_status", "owner"]

# 다른 연결(스레드)이 데이터를 봐야 해서 실제로 커밋한다. 마이그레이션 시드는 끝나고 되살린다
pytestmark = pytest.mark.django_db(transaction=True, serialized_rollback=True)

EDITOR = "editor"


def add_child(user, document, parent, heading):
    return add_subsection(user, document, {"parent_id": parent.pk, "heading": heading, "body": ""})


def run(name, target, errors):
    """다른 DB 연결(스레드)에서 실행한다. 실패는 errors에 모은다."""

    def body():
        try:
            target()
        except Exception as error:
            errors.append((name, error))
        finally:
            connection.close()

    thread = threading.Thread(target=body, name=name)
    thread.start()
    return thread


def edit_while(monkeypatch, user, document, section, structure_change):
    """편집이 금칙어 검사(섹션 잠근 뒤 · 문서 수정 전)에 멈춘 사이 구조 변경을 시작한다."""
    paused = threading.Event()
    resume = threading.Event()
    original = banned_words.check_banned_words

    def pausing_check(*args, **kwargs):
        if threading.current_thread().name == EDITOR:
            paused.set()
            resume.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(services, "check_banned_words", pausing_check)
    errors = []

    editor = run(
        EDITOR,
        lambda: update_section(
            user,
            document,
            section.pk,
            {"heading": section.heading, "body": "동시에 고침", "version": section.version},
        ),
        errors,
    )
    assert paused.wait(5)
    changer = run("structure", structure_change, errors)
    # 구조 변경이 잠금을 기다리는 상태가 되도록 잠깐 둔다
    changer.join(0.5)
    resume.set()
    editor.join(10)
    changer.join(10)
    return errors


def test_edit_child_and_delete_it(monkeypatch, owner, document, job_status):
    child = add_child(owner, document, job_status, "코테")
    errors = edit_while(
        monkeypatch,
        owner,
        document,
        child,
        lambda: delete_subsection(owner, document, child.pk),
    )

    assert errors == []
    assert not WikiSection.objects.filter(pk=child.pk).exists()


def test_edit_parent_and_add_child(monkeypatch, owner, document, job_status):
    errors = edit_while(
        monkeypatch,
        owner,
        document,
        job_status,
        lambda: add_child(owner, document, job_status, "면접"),
    )

    assert errors == []
    assert job_status.children.filter(heading="면접").exists()


def test_edit_child_and_reorder(monkeypatch, owner, document, job_status):
    first = add_child(owner, document, job_status, "코테")
    second = add_child(owner, document, job_status, "면접")

    errors = edit_while(
        monkeypatch,
        owner,
        document,
        first,
        lambda: reorder_subsections(owner, document, [second.pk, first.pk]),
    )

    assert errors == []
    assert list(job_status.children.order_by("sort_order").values_list("pk", flat=True)) == [
        second.pk,
        first.pk,
    ]


# 같은 버전 동시 저장 · 동시 조회


def run_together(targets):
    """targets를 각자 다른 DB 연결(스레드)에서 한꺼번에 시작한다. (이름, 결과 또는 예외) 목록."""
    barrier = threading.Barrier(len(targets))
    results = []
    lock = threading.Lock()

    def body(name, target):
        try:
            barrier.wait(5)
            outcome = target()
        except Exception as error:
            outcome = error
        finally:
            connection.close()
        with lock:
            results.append((name, outcome))

    threads = [
        threading.Thread(target=body, args=(name, target), name=name) for name, target in targets
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    return dict(results)


def test_simultaneous_saves_tell_loser_who_saved_first(classroom, owner, document):
    """같은 버전으로 셋이 동시에 저장하면 한 명만 저장되고, 나머지 충돌 안내에 그 이름이 있다."""
    friends = [make_user(name, classroom) for name in ("친구1", "친구2")]
    quotes = document.sections.get(template_key=WikiSection.TemplateKey.QUOTES)
    users = {user.name: user for user in [owner, *friends]}

    def save(user):
        return lambda: update_section(
            user,
            document,
            quotes.pk,
            {"heading": "어록", "body": f"{user.name}의 글", "version": 1},
        )

    results = run_together([(name, save(user)) for name, user in users.items()])

    winners = [name for name, outcome in results.items() if not isinstance(outcome, Exception)]
    losers = {name: outcome for name, outcome in results.items() if name not in winners}
    assert len(winners) == 1
    winner = winners[0]
    for error in losers.values():
        assert isinstance(error, BusinessError)
        assert error.code == "WIKI_EDIT_CONFLICT"
        latest = error.details["section"]
        assert (latest["version"], latest["body"]) == (2, f"{winner}의 글")
        assert latest["last_edited_by"]["name"] == winner

    quotes.refresh_from_db()
    assert (quotes.version, quotes.last_edited_by.name) == (2, winner)
    assert WikiRevision.objects.filter(section=quotes).count() == 2


def test_simultaneous_views_count_every_view_but_not_edit_opens(owner, document):
    """동시에 연 조회는 하나도 빠지지 않고, 편집 화면으로 연 것은 세지 않는다."""
    url = f"/api/v1/wiki-documents/{document.pk}/"

    def view(purpose=None):
        params = {"purpose": purpose} if purpose else {}
        return lambda: client_for(owner).get(url, params).status_code

    targets = [(f"view{n}", view()) for n in range(4)]
    targets += [(f"edit{n}", view("edit")) for n in range(3)]
    results = run_together(targets)

    assert set(results.values()) == {200}
    assert WikiDocument.objects.get(pk=document.pk).view_count == 4
