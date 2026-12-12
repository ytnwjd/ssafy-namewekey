"""섹션 편집과 구조 변경(하위 섹션 추가 · 삭제 · 순서 변경)이 동시에 와도 교착되지 않는다.

모든 경로가 문서 → 섹션 순서로 잠가야 한다. 편집이 섹션을 먼저 잠그면
"편집: 섹션 잠금 → 문서 대기" · "구조 변경: 문서 잠금 → 섹션 대기"로 서로를 기다린다.
"""

import threading

import pytest
from django.db import connection

from apps.common import banned_words
from apps.wiki import services
from apps.wiki.models import WikiSection
from apps.wiki.services import (
    add_subsection,
    delete_subsection,
    reorder_subsections,
    update_section,
)
from apps.wiki.tests.test_subsections import classroom, document, job_status, owner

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
