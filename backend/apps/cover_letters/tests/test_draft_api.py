"""AI 자소서 초안 목록 · 상세 · 저장 · 삭제 API."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.common.permissions import MAX_BIGINT
from apps.companies.models import Company
from apps.cover_letters.models import CoverLetterDraft, CoverLetterQuestion
from apps.jobs.models import JobPosting

pytestmark = pytest.mark.django_db

DRAFTS_URL = "/api/v1/cover-letters/drafts/"


def detail_url(pk):
    return f"{DRAFTS_URL}{pk}/"


@pytest.fixture
def classroom():
    classroom, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    return classroom


def make_user(name, classroom, **kwargs):
    kwargs.setdefault("terms_agreed_at", timezone.now())
    kwargs.setdefault("status", User.Status.APPROVED)
    return User.objects.create_user(
        f"{name}@example.com", "wekey-test-1234", name=name, classroom=classroom, **kwargs
    )


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


@pytest.fixture
def user(classroom):
    return make_user("김싸피", classroom)


@pytest.fixture
def other(classroom):
    return make_user("이싸피", classroom)


@pytest.fixture
def naver():
    return Company.objects.create(name="네이버", industry="인터넷")


@pytest.fixture
def kakao():
    return Company.objects.create(name="카카오", industry="인터넷")


def make_draft(user, company, title="자소서", answers=("첫 답변입니다.",), posting=None):
    draft = CoverLetterDraft.objects.create(
        user=user,
        company=company,
        job_posting=posting,
        title=title,
        materials={"wiki_section_ids": [1], "job_title": "백엔드 개발"},
    )
    for index, answer in enumerate(answers):
        CoverLetterQuestion.objects.create(
            draft=draft,
            sort_order=index,
            question=f"{index + 1}번 문항",
            char_limit=500,
            title=f"{index + 1}번 소제목",
            answer=answer,
            evidence=[{"type": "wiki_section", "id": 1, "label": "프로필"}],
            tips=["수치를 적어 보세요."],
            generated_at=timezone.now(),
        )
    return draft


def touch(draft, minutes_ago):
    CoverLetterDraft.objects.filter(pk=draft.pk).update(
        updated_at=timezone.now() - timedelta(minutes=minutes_ago)
    )


# ── 목록 ──


def test_list_shows_only_my_drafts_recent_first_with_company_counts(user, other, naver, kakao):
    old = make_draft(user, naver, title="네이버 예전", answers=("가" * 100, "두 번째"))
    new = make_draft(user, kakao, title="카카오 최근")
    third = make_draft(user, naver, title="네이버 최근")
    make_draft(other, naver, title="남의 초안")
    touch(old, 30)
    touch(third, 10)
    touch(new, 1)

    response = client_for(user).get(DRAFTS_URL)

    assert response.status_code == 200, response.json()
    data = response.json()["data"]
    assert [item["title"] for item in data["items"]] == [
        "카카오 최근",
        "네이버 최근",
        "네이버 예전",
    ]
    first_old = data["items"][2]
    assert first_old["company"] == {"id": naver.id, "name": "네이버"}
    assert first_old["job_posting"] is None
    assert first_old["question_count"] == 2
    assert first_old["preview"] == "가" * 80 + "…"
    assert "questions" not in first_old
    assert data["company_counts"] == [
        {"company_id": naver.id, "name": "네이버", "count": 2},
        {"company_id": kakao.id, "name": "카카오", "count": 1},
    ]


def test_list_filters_by_company_but_counts_all(user, naver, kakao):
    make_draft(user, naver)
    make_draft(user, kakao)

    response = client_for(user).get(DRAFTS_URL, {"company_id": naver.id})

    data = response.json()["data"]
    assert [item["company"]["id"] for item in data["items"]] == [naver.id]
    assert len(data["company_counts"]) == 2


def test_list_shows_posting(user, naver):
    posting = JobPosting.objects.create(
        source_id="p1",
        url="https://example.com/job",
        company=naver,
        company_name_raw="네이버",
        title="백엔드 신입",
        career_type="new",
        posted_at=timezone.now(),
    )
    make_draft(user, naver, posting=posting)

    item = client_for(user).get(DRAFTS_URL).json()["data"]["items"][0]

    assert item["job_posting"] == {"id": posting.id, "title": "백엔드 신입", "deadline_at": None}


def test_list_empty(user):
    response = client_for(user).get(DRAFTS_URL)

    assert response.json()["data"] == {"items": [], "company_counts": []}


@pytest.mark.parametrize("company_id", ["abc", "0", str(MAX_BIGINT + 1)])
def test_list_bad_company_id_is_400(user, company_id):
    response = client_for(user).get(DRAFTS_URL, {"company_id": company_id})

    assert response.status_code == 400


def test_list_requires_approved_user(classroom):
    pending = make_user("대기", classroom, status=User.Status.PENDING)

    assert client_for(pending).get(DRAFTS_URL).status_code == 403
    assert APIClient().get(DRAFTS_URL).status_code == 401


# ── 상세 ──


def test_detail_returns_everything_to_reopen(user, naver):
    draft = make_draft(user, naver, answers=("첫 답변입니다.", "둘째 답변입니다."))

    response = client_for(user).get(detail_url(draft.id))

    assert response.status_code == 200, response.json()
    data = response.json()["data"]
    assert data["id"] == draft.id
    assert data["materials"] == {"wiki_section_ids": [1], "job_title": "백엔드 개발"}
    assert [q["question"] for q in data["questions"]] == ["1번 문항", "2번 문항"]
    first = data["questions"][0]
    assert first["title"] == "1번 소제목"
    assert first["char_count"] == len("[1번 소제목]\n첫 답변입니다.")
    assert first["tips"] == ["수치를 적어 보세요."]
    assert first["is_edited"] is False


def test_detail_of_others_draft_is_404(user, other, naver):
    draft = make_draft(other, naver)

    assert client_for(user).get(detail_url(draft.id)).status_code == 404


@pytest.mark.parametrize("pk", [999999, MAX_BIGINT + 1])
def test_detail_unknown_is_404(user, pk):
    assert client_for(user).get(detail_url(pk)).status_code == 404


# ── 저장 ──


def test_save_updates_title_and_marks_edited_questions(user, naver):
    draft = make_draft(user, naver, answers=("첫 답변입니다.", "둘째 답변입니다."))
    first, second = draft.questions.order_by("sort_order")
    touch(draft, 30)

    response = client_for(user).patch(
        detail_url(draft.id),
        {
            "title": "네이버 최종본",
            "questions": [
                {"id": first.id, "title": "고친 소제목", "answer": "  고친 답변입니다.  "},
                # 그대로 보낸 문항은 직접 수정으로 표시하지 않는다
                {"id": second.id, "title": second.title, "answer": second.answer},
            ],
        },
        format="json",
    )

    assert response.status_code == 200, response.json()
    data = response.json()["data"]
    assert data["title"] == "네이버 최종본"
    assert data["questions"][0]["answer"] == "고친 답변입니다."
    assert data["questions"][0]["title"] == "고친 소제목"
    assert data["questions"][0]["is_edited"] is True
    assert data["questions"][1]["is_edited"] is False
    draft.refresh_from_db()
    assert draft.title == "네이버 최종본"
    assert draft.updated_at > timezone.now() - timedelta(minutes=1)


def test_save_same_answer_with_trailing_space_is_not_edited(user, naver):
    draft = make_draft(user, naver, answers=("끝에 공백이 있는 답변입니다. ",))
    question = draft.questions.get()

    response = client_for(user).patch(
        detail_url(draft.id),
        {
            "questions": [
                {
                    "id": question.id,
                    "title": question.title,
                    "answer": "끝에 공백이 있는 답변입니다.",
                }
            ]
        },
        format="json",
    )

    assert response.json()["data"]["questions"][0]["is_edited"] is False


def test_save_only_answer_keeps_title(user, naver):
    draft = make_draft(user, naver)
    question = draft.questions.get()

    response = client_for(user).patch(
        detail_url(draft.id),
        {"questions": [{"id": question.id, "answer": "답변만 고쳤습니다."}]},
        format="json",
    )

    data = response.json()["data"]
    assert data["title"] == "자소서"
    assert data["questions"][0]["title"] == "1번 소제목"
    assert data["questions"][0]["answer"] == "답변만 고쳤습니다."


def test_save_allows_answer_over_char_limit(user, naver):
    draft = make_draft(user, naver)
    question = draft.questions.get()

    response = client_for(user).patch(
        detail_url(draft.id),
        {"questions": [{"id": question.id, "answer": "가" * 600}]},
        format="json",
    )

    assert response.status_code == 200
    assert response.json()["data"]["questions"][0]["char_count"] > 500


def test_save_question_of_other_draft_is_400(user, naver):
    draft = make_draft(user, naver)
    another = make_draft(user, naver).questions.get()

    response = client_for(user).patch(
        detail_url(draft.id),
        {"questions": [{"id": another.id, "answer": "바꿈"}]},
        format="json",
    )

    assert response.status_code == 400
    assert another.answer == CoverLetterQuestion.objects.get(pk=another.pk).answer


@pytest.mark.parametrize(
    "body",
    [
        {"title": ""},
        {"title": "가" * 101},
        {"questions": [{"id": 1, "title": "가" * 31}]},
        {"questions": [{"id": 1, "answer": "가" * 5001}]},
        {"questions": [{"id": 1}, {"id": 1}]},
        {"questions": [{"id": MAX_BIGINT + 1}]},
    ],
)
def test_save_validation(user, naver, body):
    draft = make_draft(user, naver)

    response = client_for(user).patch(detail_url(draft.id), body, format="json")

    assert response.status_code == 400


def test_save_others_draft_is_404(user, other, naver):
    draft = make_draft(other, naver)

    response = client_for(user).patch(detail_url(draft.id), {"title": "가로채기"}, format="json")

    assert response.status_code == 404
    draft.refresh_from_db()
    assert draft.title == "자소서"


# ── 삭제 ──


def test_delete_removes_draft_and_questions(user, naver):
    draft = make_draft(user, naver, answers=("하나", "둘"))

    response = client_for(user).delete(detail_url(draft.id))

    assert response.status_code == 200
    assert response.json()["data"] is None
    assert not CoverLetterDraft.objects.filter(pk=draft.pk).exists()
    assert not CoverLetterQuestion.objects.filter(draft_id=draft.pk).exists()


def test_delete_others_draft_is_404(user, other, naver):
    draft = make_draft(other, naver)

    assert client_for(user).delete(detail_url(draft.id)).status_code == 404
    assert CoverLetterDraft.objects.filter(pk=draft.pk).exists()
