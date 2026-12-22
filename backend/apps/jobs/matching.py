"""사용자 한 명의 공고 매칭 점수를 지금 프로필로 다시 계산해 저장한다.

마이페이지에서 보유 기술 · 숙련도 · 희망 직군을 바꾸면 부른다.
전체 사용자를 한꺼번에 다시 계산하는 일은 refresh_all_job_matches 명령이 맡는다.
계산 방식은 refresh_job_matches 명령과 같다 (모집 중 공고만, score_posting).
"""

import logging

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


@transaction.atomic
def refresh_user_matches(user):
    """모집 중 공고에 대한 이 사용자의 매칭 점수를 다시 저장한다. 저장한 공고 수를 돌려준다.

    사용자 행을 잠근 뒤 프로필을 읽는다. 마이페이지 저장도 같은 행을 잠그므로,
    두 요청이 겹쳐도 나중에 끝나는 계산이 항상 마지막 프로필을 읽는다.
    """
    get_user_model().objects.select_for_update().filter(pk=user.pk).exists()
    levels = dict(user.user_skills.values_list("skill__slug", "level"))
    desired = set(user.desired_roles.values_list("job_role__slug", flat=True))
    jobs = get_job_postings(user).prefetch_related(
        Prefetch("posting_skills", queryset=JobPostingSkill.objects.select_related("skill"))
    )
    now = timezone.now()
    batch = []
    for job in jobs.iterator(chunk_size=BATCH_SIZE):
        skills = [(s.skill.slug, s.is_required) for s in job.posting_skills.all()]
        result = score_posting(skills, job.job_roles, levels, desired)
        batch.append(JobMatchScore(user=user, job_posting=job, computed_at=now, **result))
    JobMatchScore.objects.bulk_create(
        batch,
        batch_size=BATCH_SIZE,
        update_conflicts=True,
        unique_fields=["user", "job_posting"],
        update_fields=UPDATE_FIELDS,
    )
    return len(batch)


def refresh_user_matches_safely(user):
    """프로필 저장은 이미 끝났으니, 다시 계산하다 실패해도 요청은 실패시키지 않는다."""
    try:
        return refresh_user_matches(user)
    except Exception:
        logger.exception("매칭 점수 다시 계산 실패: user=%s", user.pk)
        return 0
