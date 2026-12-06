"""위키 모델 제약."""

import pytest
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.accounts.models import Classroom, User
from apps.companies.models import Company
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection

pytestmark = pytest.mark.django_db


@pytest.fixture
def user():
    classroom, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    return User.objects.create_user(
        "owner@example.com",
        "wekey-test-1234",
        name="주인",
        classroom=classroom,
        terms_agreed_at=timezone.now(),
    )


@pytest.fixture
def document(user):
    return WikiDocument.objects.create(
        doc_type="personal", title=user.name, owner=user, classroom=user.classroom
    )


def make_section(document, **kwargs):
    kwargs.setdefault("heading", "섹션")
    kwargs.setdefault("edit_scope", "class")
    return WikiSection.objects.create(document=document, **kwargs)


def fails(create):
    """DB 제약에 걸리는지 확인한다."""
    with pytest.raises(IntegrityError), transaction.atomic():
        create()


def test_one_personal_wiki_per_owner(user, document):
    fails(lambda: WikiDocument.objects.create(doc_type="personal", title="또", owner=user))


def test_one_company_wiki_per_company():
    company = Company.objects.create(name="토스")
    WikiDocument.objects.create(doc_type="company", title="토스", company=company)

    fails(lambda: WikiDocument.objects.create(doc_type="company", title="토스", company=company))


def test_company_with_wiki_cannot_be_deleted():
    company = Company.objects.create(name="토스")
    WikiDocument.objects.create(doc_type="company", title="토스", company=company)

    fails(company.delete)


def test_unknown_doc_type_is_rejected():
    fails(lambda: WikiDocument.objects.create(doc_type="team", title="팀"))


def test_unknown_edit_scope_is_rejected(document):
    fails(lambda: make_section(document, edit_scope="leader"))


def test_template_key_is_unique_per_document_except_blank(document):
    make_section(document, template_key="profile")
    make_section(document)
    make_section(document)

    fails(lambda: make_section(document, template_key="profile"))


def test_revision_version_is_unique_per_section(document):
    section = make_section(document)
    WikiRevision.objects.create(section=section, document=document, version=1, heading="h", body="")

    fails(
        lambda: WikiRevision.objects.create(
            section=section, document=document, version=1, heading="h", body=""
        )
    )


def test_deleting_owner_deletes_wiki(user, document):
    section = make_section(document)
    WikiRevision.objects.create(section=section, document=document, version=1, heading="h", body="")

    user.delete()

    assert not WikiDocument.objects.exists()
    assert not WikiSection.objects.exists()
    assert not WikiRevision.objects.exists()


def test_deleting_editor_keeps_revision(user, document):
    editor = User.objects.create_user(
        "editor@example.com", "wekey-test-1234", name="편집자", terms_agreed_at=timezone.now()
    )
    section = make_section(document, last_edited_by=editor)
    revision = WikiRevision.objects.create(
        section=section, document=document, version=1, heading="h", body="", editor=editor
    )

    editor.delete()

    revision.refresh_from_db()
    section.refresh_from_db()
    assert revision.editor is None and section.last_edited_by is None


def test_schema_matches_erd_names():
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT indexname FROM pg_indexes WHERE tablename LIKE 'wiki_%%' AND indexname LIKE "
            "ANY (ARRAY['ix_%%', 'uq_%%'])"
        )
        indexes = {row[0] for row in cursor.fetchall()}
        cursor.execute("SELECT conname FROM pg_constraint WHERE conname LIKE 'ck_wiki_%%'")
        checks = {row[0] for row in cursor.fetchall()}

    assert indexes == {
        "uq_wiki_document_owner",
        "ix_wiki_document_class_updated",
        "ix_wiki_section_document_order",
        "uq_wiki_section_document_template",
        "uq_wiki_revision_section_version",
        "ix_wiki_revision_doc_created",
    }
    assert checks == {"ck_wiki_document_doc_type", "ck_wiki_section_edit_scope"}
    assert not hasattr(WikiRevision, "updated_at")
