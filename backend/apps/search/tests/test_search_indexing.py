"""검색 색인: 문서 변환 · 저장 시 동기화 · 전체 재색인 테스트 (가짜 ES)."""

import pytest
from django.contrib.admin.sites import AdminSite
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.accounts.models import Classroom, User
from apps.companies.models import Company
from apps.posts.admin import PostAdmin
from apps.posts.models import Post
from apps.search.documents import indexable_rows, load_indexable, to_document, wiki_body
from apps.search.indexing import index_one, rebuild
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
