"""사용자 한 명의 공고 매칭 점수를 지금 프로필로 다시 계산해 저장한다.

마이페이지에서 보유 기술 · 숙련도 · 희망 직군을 바꾸면 refresh_after_commit으로 예약한다.
전체 사용자를 한꺼번에 다시 계산하는 일은 refresh_all_job_matches 명령이 맡는다.
계산 방식은 refresh_job_matches 명령과 같다 (모집 중 공고만, score_posting).

모집이 끝난 공고의 점수는 지우지 않는다 (refresh_job_matches 명령과 같은 정책).
추천 · 목록은 모집 중 공고만 조회하므로 보이지 않고,
마감된 공고 상세에는 마감 전 마지막 점수가 남는다.

다시 계산이 실패하면 프로필 저장은 그대로 두고 MATCH_REFRESH_FAILED 로그를 남긴다.
재시도는 운영자가 로그의 user로 `refresh_job_matches --user-id <user> --save`를 돌리거나,
refresh_all_job_matches --save로 전체를 다시 계산한다.
"""

import logging
from functools import partial

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone

from apps.jobs.models import JobMatchScore, JobPostingSkill
from apps.jobs.scoring import score_posting
from apps.jobs.selectors import get_job_postings

logger = logging.getLogger(__name__)

BATCH_SIZE = 500
UPDATE_FIELDS = [
    "score",
    "matched_skill_slugs",
    "missing_skill_slugs",
    "is_role_matched",
    "computed_at",
]

# 마이페이지 기본 정보 중 매칭 점수에 쓰이는 필드. score_posting은 보유 기술 숙련도와
# 희망 직군만 본다. 한 줄 소개 · GitHub 주소 · 시연 동의는 점수와 관계없다
MATCH_PROFILE_FIELDS = frozenset({"desired_roles"})


def _save(batch):
    JobMatchScore.objects.bulk_create(
        batch,
        update_conflicts=True,
        unique_fields=["user", "job_posting"],
        update_fields=UPDATE_FIELDS,
    )


def lock_user(pk):
    """사용자 행 잠금을 잡고, 잠긴 행을 새로 읽어 돌려준다 (트랜잭션 안에서 부른다)."""
    return get_user_model().objects.select_for_update().get(pk=pk)


@transaction.atomic
def refresh_user_matches(user):
    """모집 중 공고에 대한 이 사용자의 매칭 점수를 다시 저장한다. 저장한 공고 수를 돌려준다.

    사용자 행을 잠근 뒤 보유 기술 · 희망 직군을 한 번 읽고, 그 시작 시점 스냅샷으로 모든 공고를
    계산한다. 마이페이지 저장도 같은 행을 잠그므로 계산 도중에는 프로필이 바뀌지 않고,
    두 요청이 겹쳐도 나중에 끝나는 계산이 마지막 프로필을 읽는다.
    BATCH_SIZE개마다 저장해 공고가 많아도 메모리에 점수 객체를 모두 쌓지 않는다.

    잠금은 저장이 끝날 때까지 유지한다. 프로필을 읽고 바로 풀면, 먼저 읽은 계산이 나중에
    저장하면서 더 최신 프로필로 계산한 점수를 덮어쓸 수 있다.

    잠금 순서: 항상 사용자 행 → job_match_score. 마이페이지 저장(lock_me · 프로필 수정)도
    사용자 행을 먼저 잠그고 job_match_score는 건드리지 않으며, 이 계산은 커밋 뒤에 돌아
    두 트랜잭션이 서로의 잠금을 기다리며 겹치지 않는다.
    """
    locked_user = lock_user(user.pk)
    levels = dict(locked_user.user_skills.values_list("skill__slug", "level"))
    desired = set(locked_user.desired_roles.values_list("job_role__slug", flat=True))
    jobs = get_job_postings(locked_user).prefetch_related(
        Prefetch("posting_skills", queryset=JobPostingSkill.objects.select_related("skill"))
    )
    now = timezone.now()
    batch = []
    saved = 0
    for job in jobs.iterator(chunk_size=BATCH_SIZE):
        skills = [
            (s.skill.slug, s.is_required, s.alternative_group) for s in job.posting_skills.all()
        ]
        result = score_posting(skills, job.job_roles, levels, desired)
        batch.append(JobMatchScore(user=locked_user, job_posting=job, computed_at=now, **result))
        if len(batch) == BATCH_SIZE:
            _save(batch)
            saved += len(batch)
            batch = []
    if batch:
        _save(batch)
        saved += len(batch)
    return saved


def refresh_user_matches_safely(user):
    """프로필 저장은 이미 끝났으니, 다시 계산하다 실패해도 요청은 실패시키지 않는다.

    실패는 MATCH_REFRESH_FAILED와 user id로 남겨, 로그로 재시도 대상을 찾을 수 있게 한다.
    """
    try:
        return refresh_user_matches(user)
    except Exception:
        logger.exception("MATCH_REFRESH_FAILED user=%s", user.pk)
        return 0


def refresh_after_commit(user):
    """프로필 변경이 커밋된 뒤에 이 사용자의 매칭 점수를 다시 계산하도록 예약한다.

    보유 기술 · 희망 직군을 바꾸는 트랜잭션 안에서 부른다. 롤백되면 계산하지 않는다.
    즉시 반영이 목적이라 요청 안에서 동기로 돈다 (공고 약 750건 기준 0.2초).
    """
    transaction.on_commit(partial(refresh_user_matches_safely, user))
