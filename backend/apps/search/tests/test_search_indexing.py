"""검색 색인: 문서 변환 · 저장 시 동기화 · 전체 재색인 테스트 (가짜 ES)."""

from datetime import timedelta

import pytest
from django.contrib.admin.sites import AdminSite
from django.core.management import CommandError, call_command
from django.db import connections
from django.utils import timezone

from apps.accounts.models import Classroom, User
from apps.companies.models import Company
from apps.posts.admin import PostAdmin
from apps.posts.models import Post
from apps.search import indexing
from apps.search.documents import indexable_rows, load_indexable, to_document, wiki_body
from apps.search.indexing import LOCK_NAMESPACE, RebuildInProgress, index_one, rebuild
from apps.wiki.models import WikiDocument, WikiSection

pytestmark = pytest.mark.django_db


@pytest.fixture
def classroom():
    return Classroom.objects.create(cohort=99, region="서울", class_number=1, name="99기 서울 1반")


@pytest.fixture
def user(classroom):
    return User.objects.create_user(
        "author@example.com",
        "wekey-test-1234",
        name="작성자",
        classroom=classroom,
        status=User.Status.APPROVED,
        terms_agreed_at=timezone.now(),
    )


@pytest.fixture
def document(user):
    return WikiDocument.objects.create(
        doc_type="personal", title="작성자", owner=user, classroom=user.classroom
    )


def make_section(document, heading, body="", **kwargs):
    kwargs.setdefault("edit_scope", "owner")
    return WikiSection.objects.create(document=document, heading=heading, body=body, **kwargs)


def make_post(user, **kwargs):
    kwargs.setdefault("status", Post.Status.PUBLISHED)
    kwargs.setdefault("published_at", timezone.now())
    return Post.objects.create(
        classroom=user.classroom,
        author=user,
        category="tech",
        title=kwargs.pop("title", "카프카 정리"),
        body=kwargs.pop("body", "파티션과 컨슈머 그룹"),
        **kwargs,
    )


# ── 문서 변환 ──


def test_wiki_body_skips_hidden_sections_and_their_children(document):
    second = make_section(document, "취준 현황", "코테 준비", sort_order=2)
    make_section(document, "프로필", "백엔드", sort_order=1)
    make_section(document, "카카오", "서류 합격", parent=second, sort_order=1)
    hidden = make_section(document, "숨긴 섹션", "비밀", sort_order=3, is_hidden=True)
    make_section(document, "숨긴 섹션의 하위", "이것도 비밀", parent=hidden)

    assert wiki_body(document).split("\n") == [
        "프로필",
        "백엔드",
        "취준 현황",
        "코테 준비",
        "카카오",
        "서류 합격",
    ]
    assert to_document("wiki", document)["classroom_id"] == document.classroom_id


def test_hidden_deleted_and_hidden_company_wikis_are_not_indexable(document):
    shown = Company.objects.create(name="토스")
    hidden = Company.objects.create(name="숨긴 회사", is_hidden=True)
    company_wiki = WikiDocument.objects.create(doc_type="company", title="토스", company=shown)
    WikiDocument.objects.create(doc_type="company", title="숨긴 회사", company=hidden)
    assert set(indexable_rows("wiki")) == {document, company_wiki}

    document.is_hidden = True
    document.save()
    company_wiki.deleted_at = timezone.now()
    company_wiki.save()
    assert list(indexable_rows("wiki")) == []


def test_only_published_visible_posts_are_indexable(user):
    shown = make_post(user)
    make_post(user, status=Post.Status.DRAFT, published_at=None)
    make_post(user, is_hidden=True)
    make_post(user, deleted_at=timezone.now())

    assert list(indexable_rows("posts")) == [shown]
    assert to_document("posts", shown)["title"] == "카프카 정리"


# ── 저장 시 동기화 ──


def test_saving_a_post_indexes_it_after_commit(es, user, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        post = make_post(user)
    [call] = es.named("index")
    assert (call["index"], call["id"], call["require_alias"]) == ("wekey-posts", str(post.pk), True)
    assert call["document"]["body"] == "파티션과 컨슈머 그룹"

    with django_capture_on_commit_callbacks(execute=True):
        post.is_hidden = True
        post.save()
    assert es.named("delete") == [{"index": "wekey-posts", "id": str(post.pk)}]


def test_several_saves_in_one_transaction_send_once(
    es, document, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        make_section(document, "프로필", "자바")
        make_section(document, "TMI", "고양이")
        document.save()
    [call] = es.named("index")
    assert call["id"] == str(document.pk)
    assert "고양이" in call["document"]["body"]


def test_index_failure_does_not_break_saving(es, user, django_capture_on_commit_callbacks):
    es.fail = RuntimeError("es down")
    with django_capture_on_commit_callbacks(execute=True):
        post = make_post(user)
    assert Post.objects.filter(pk=post.pk).exists()


def test_nothing_is_sent_when_search_is_off(user, django_capture_on_commit_callbacks, monkeypatch):
    calls = []
    monkeypatch.setattr("apps.search.indexing.get_client", lambda: calls.append(1))
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        make_post(user)
    assert callbacks == [] and calls == []


def test_hiding_a_company_removes_its_wiki(es, django_capture_on_commit_callbacks):
    company = Company.objects.create(name="토스")
    wiki = WikiDocument.objects.create(doc_type="company", title="토스", company=company)
    with django_capture_on_commit_callbacks(execute=True):
        company.is_hidden = True
        company.save()
    assert {"index": "wekey-wiki", "id": str(wiki.pk)} in es.named("delete")
    assert load_indexable("wiki", wiki.pk) is None


def test_admin_bulk_hide_updates_the_index(es, user, django_capture_on_commit_callbacks):
    post = make_post(user)
    admin = PostAdmin(Post, AdminSite())
    admin.message_user = lambda *args, **kwargs: None
    with django_capture_on_commit_callbacks(execute=True):
        admin.hide_posts(None, Post.objects.filter(pk=post.pk))
    assert es.named("delete") == [{"index": "wekey-posts", "id": str(post.pk)}]


def test_index_one_deletes_rows_that_no_longer_exist(es):
    index_one("jobs", 123456)
    assert es.named("delete") == [{"index": "wekey-jobs", "id": "123456"}]


def test_index_one_waits_briefly_without_retry(es):
    # 저장 요청 안에서 돌므로 ES가 멈춰도 오래 붙잡지 않는다
    index_one("jobs", 123456)
    assert es.named("options")[0] == {"request_timeout": 2, "max_retries": 0}


# ── 전체 재색인 ──


def test_rebuild_fills_a_new_index_then_moves_the_alias(es, user):
    first_post, second_post = make_post(user), make_post(user, title="레디스")

    assert rebuild("posts", client=es) == 2
    [first] = es.named("indices.create")
    assert first["index"].startswith("wekey-posts-")
    assert first["settings"]["analysis"]["analyzer"]["korean"]["tokenizer"] == "korean_tokenizer"
    [bulk] = es.named("bulk")
    assert [op["index"]["_id"] for op in bulk["operations"][::2]] == [
        str(first_post.pk),
        str(second_post.pk),
    ]
    assert es.indices.aliases["wekey-posts"] == {first["index"]}

    # 두 번째 재색인은 새 인덱스로 옮기고 옛 인덱스를 지운다
    rebuild("posts", client=es)
    second = es.named("indices.create")[1]["index"]
    assert es.indices.aliases["wekey-posts"] == {second}
    assert es.indices.existing == {second}


def test_failed_rebuild_keeps_the_old_index(es, user):
    make_post(user)
    rebuild("posts", client=es)
    old = set(es.indices.existing)

    es.fail = RuntimeError("bulk failed")
    with pytest.raises(RuntimeError):
        rebuild("posts", client=es)
    assert es.indices.existing == old
    assert es.indices.aliases["wekey-posts"] == old


def test_rebuild_command(es, user):
    make_post(user)
    call_command("rebuild_search_index", kind=["posts", "jobs"])
    assert set(es.indices.aliases) == {"wekey-posts", "wekey-jobs"}


def test_rebuild_command_needs_search_settings():
    with pytest.raises(CommandError, match="ELASTICSEARCH_URL"):
        call_command("rebuild_search_index")


# ── 재색인 동시성 ──


def test_post_saved_during_rebuild_is_caught_up(es, user, monkeypatch):
    make_post(user)
    saved = {}
    original = indexing.to_document

    def to_document_with_write(kind, row):
        # 재색인이 DB를 읽은 뒤, 다른 요청이 글을 저장해 옛 인덱스에만 반영된 상황
        if not saved:
            saved["post"] = None
            saved["post"] = make_post(user, title="재색인 중에 쓴 글")
        return original(kind, row)

    monkeypatch.setattr(indexing, "to_document", to_document_with_write)
    rebuild("posts", client=es)

    [bulk] = es.named("bulk")
    late = str(saved["post"].pk)
    assert late not in [op["index"]["_id"] for op in bulk["operations"][::2]]
    # 별칭을 옮긴 뒤 새 인덱스(별칭)에 다시 반영한다
    assert es.calls.index(("bulk", bulk)) < next(
        i for i, (name, kwargs) in enumerate(es.calls) if name == "index" and kwargs["id"] == late
    )


def test_catch_up_only_touches_rows_changed_since_the_rebuild(es, user):
    old, recent = make_post(user), make_post(user)
    Post.objects.filter(pk=old.pk).update(updated_at=timezone.now() - timedelta(hours=1))

    rebuild("posts", client=es)

    assert [call["id"] for call in es.named("index")] == [str(recent.pk)]


def test_catch_up_removes_posts_hidden_during_rebuild(es, user):
    post = make_post(user, is_hidden=True)  # 재색인 직전에 숨김 (updated_at이 최근)
    rebuild("posts", client=es)
    assert es.named("delete") == [{"index": "wekey-posts", "id": str(post.pk)}]


@pytest.fixture
def other_session():
    """다른 프로세스의 DB 세션 (advisory lock은 같은 세션이면 다시 잡힌다)."""
    other = connections.create_connection("default")
    yield other
    other.close()


def hold_lock(session, kind):
    with session.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_lock(%s, %s)", [LOCK_NAMESPACE, indexing.KINDS.index(kind)]
        )


def test_overlapping_rebuild_is_skipped(es, user, other_session):
    hold_lock(other_session, "posts")

    with pytest.raises(RebuildInProgress):
        rebuild("posts", client=es)
    assert es.named("indices.create") == []
    rebuild("jobs", client=es)  # 다른 종류는 막지 않는다


def test_command_skips_kinds_being_rebuilt(es, user, other_session, capsys):
    hold_lock(other_session, "posts")

    call_command("rebuild_search_index")

    assert "posts: 다른 재색인이 돌고 있어 건너뜀" in capsys.readouterr().out
    assert set(es.indices.aliases) == {"wekey-wiki", "wekey-jobs"}


def test_lock_is_released_after_a_failed_rebuild(es, user, other_session):
    make_post(user)
    es.fail = RuntimeError("bulk failed")
    with pytest.raises(RuntimeError):
        rebuild("posts", client=es)

    with other_session.cursor() as cursor:
        cursor.execute(
            "SELECT pg_try_advisory_lock(%s, %s)", [LOCK_NAMESPACE, indexing.KINDS.index("posts")]
        )
        assert cursor.fetchone()[0] is True


def test_post_deleted_during_rebuild_is_removed_from_the_new_index(
    es, user, monkeypatch, django_capture_on_commit_callbacks
):
    kept, doomed = make_post(user), make_post(user, title="재색인 중에 지울 글")
    # 오래전 글이라 changed_since로는 찾을 수 없다 (삭제된 행은 updated_at도 없다)
    Post.objects.filter(pk__in=[kept.pk, doomed.pk]).update(
        updated_at=timezone.now() - timedelta(hours=1)
    )
    doomed_id = str(doomed.pk)
    # 글을 만들 때 모아 둔 반영 예약은 테스트 트랜잭션이 커밋되지 않아 남아 있으므로 비운다
    indexing._pending.items = set()
    original = indexing.to_document

    def to_document_then_delete(kind, row):
        # 재색인이 이 글을 읽은 뒤, 다른 요청이 글을 지워 삭제 시그널이 옛 인덱스에만 반영된 상황
        document = original(kind, row)
        if row.pk == doomed.pk:
            with django_capture_on_commit_callbacks(execute=True):
                Post.objects.filter(pk=doomed.pk).delete()
        return document

    monkeypatch.setattr(indexing, "to_document", to_document_then_delete)
    rebuild("posts", client=es)

    [bulk] = es.named("bulk")
    assert doomed_id in [op["index"]["_id"] for op in bulk["operations"][::2]]
    deletes = [
        i
        for i, (name, kwargs) in enumerate(es.calls)
        if name == "delete" and kwargs["id"] == doomed_id
    ]
    swap = next(i for i, (name, _) in enumerate(es.calls) if name == "indices.update_aliases")
    # 시그널이 한 번(별칭을 옮기기 전, 옛 인덱스), 따라잡기가 한 번(옮긴 뒤, 새 인덱스) 지운다
    assert len(deletes) == 2
    assert deletes[0] < swap < deletes[1]
    # 남은 글은 다시 보내지 않는다
    assert [call["id"] for call in es.named("index")] == []
