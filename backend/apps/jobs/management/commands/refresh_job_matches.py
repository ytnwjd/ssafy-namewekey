from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone

from apps.accounts.models import User
from apps.jobs.models import JobMatchScore, JobPostingSkill
from apps.jobs.scoring import score_posting
from apps.jobs.selectors import get_job_postings


class Command(BaseCommand):
    help = "승인 회원의 모집 중 공고 매칭을 계산합니다. --save를 지정할 때만 저장합니다."

    def add_arguments(self, parser):
        parser.add_argument("--user-id", type=int, required=True)
        parser.add_argument("--save", action="store_true")

    def handle(self, *args, **options):
        user = User.objects.filter(
            pk=options["user_id"], status=User.Status.APPROVED, is_active=True
        ).first()
        if not user:
            raise CommandError("활성 승인 회원을 찾지 못했습니다.")
        levels = dict(user.user_skills.values_list("skill__slug", "level"))
        desired = set(user.desired_roles.values_list("job_role__slug", flat=True))
        jobs = get_job_postings(user).prefetch_related(
            Prefetch("posting_skills", queryset=JobPostingSkill.objects.select_related("skill"))
        )
        now = timezone.now()
        batch = []
        count = best = 0
        for job in jobs.iterator(chunk_size=500):
            skills = [
                (s.skill.slug, s.is_required, s.alternative_group) for s in job.posting_skills.all()
            ]
            result = score_posting(skills, job.job_roles, levels, desired)
            count += 1
            best = max(best, result["score"])
            if options["save"]:
                batch.append(JobMatchScore(user=user, job_posting=job, computed_at=now, **result))
        if options["save"]:
            self.save_matches(user.pk, levels, desired, batch)
        self.stdout.write(f"jobs={count} max_score={best} saved={count if options['save'] else 0}")

    @transaction.atomic
    def save_matches(self, user_id, levels, desired, batch):
        # Lock only for final profile validation and atomic upsert, not while scoring.
        user = (
            User.objects.select_for_update()
            .filter(pk=user_id, status=User.Status.APPROVED, is_active=True)
            .first()
        )
        if not user:
            raise CommandError("활성 승인 회원을 찾지 못했습니다.")
        current_levels = dict(user.user_skills.values_list("skill__slug", "level"))
        current_desired = set(user.desired_roles.values_list("job_role__slug", flat=True))
        if current_levels != levels or current_desired != desired:
            raise CommandError("계산 중 프로필이 변경되었습니다. 다시 시도해 주세요.")
        for start in range(0, len(batch), 500):
            self.persist(batch[start : start + 500])

    def persist(self, batch):
        JobMatchScore.objects.bulk_create(
            batch,
            update_conflicts=True,
            unique_fields=["user", "job_posting"],
            update_fields=[
                "score",
                "matched_skill_slugs",
                "missing_skill_slugs",
                "is_role_matched",
                "computed_at",
            ],
        )
