"""직무별 모집 중 공고의 요구 기술 집계."""

from django.db.models import Count, Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.jobs.models import JobPosting, JobPostingSkill
from apps.profiles.models import JobRole


class RoleSkillSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()
    count = serializers.IntegerField(min_value=0)


class RoleDemandSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()
    total = serializers.IntegerField(min_value=0)
    synthetic_count = serializers.IntegerField(min_value=0)
    skills = RoleSkillSerializer(many=True)


class RoleSkillDemandSerializer(serializers.Serializer):
    as_of = serializers.DateTimeField()
    results = RoleDemandSerializer(many=True)


def build_role_skill_demand(now):
    """직무별 활성 공고 수 및 요구 기술 상위 5개를 반환한다."""
    active = JobPosting.objects.filter(
        posted_at__lte=now,
    ).filter(Q(is_always_open=True) | Q(deadline_at__isnull=True) | Q(deadline_at__gte=now))

    results = []

    for role in JobRole.objects.order_by("sort_order", "slug"):
        postings = active.filter(job_roles__contains=[role.slug])

        totals = postings.aggregate(
            total=Count("pk"),
            synthetic_count=Count(
                "pk",
                filter=Q(source="synthetic"),
            ),
        )

        skills = (
            JobPostingSkill.objects.filter(job_posting__in=postings)
            .values("skill__slug", "skill__name")
            .annotate(count=Count("job_posting_id", distinct=True))
            .order_by("-count", "skill__slug")[:5]
        )

        results.append(
            {
                "slug": role.slug,
                "name": role.name,
                **totals,
                "skills": [
                    {
                        "slug": skill["skill__slug"],
                        "name": skill["skill__name"],
                        "count": skill["count"],
                    }
                    for skill in skills
                ],
            }
        )

    return {
        "as_of": now,
        "results": results,
    }


@extend_schema(tags=["trends"], responses=RoleSkillDemandSerializer)
@api_view(["GET"])
def role_skill_demand(request):
    data = build_role_skill_demand(timezone.now())
    return Response(RoleSkillDemandSerializer(data).data)
