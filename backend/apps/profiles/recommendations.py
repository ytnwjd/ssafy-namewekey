import json
import os
from collections import Counter
from pathlib import Path

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import BusinessError

from .models import JobRole, UserSkill
from .role_ranking import rank_roles

MAX_RECOMMENDATIONS = 3


class RoleResultSerializer(serializers.Serializer):
    method = serializers.CharField()
    roles = serializers.ListField(child=serializers.DictField())
    skills = serializers.ListField(child=serializers.CharField())


class MyRoleRecommendations(APIView):
    @extend_schema(responses=RoleResultSerializer)
    def get(self, request):
        rows = list(
            UserSkill.objects.filter(user=request.user, level__gt=0)
            .order_by("skill__slug")
            .values_list("skill__slug", "skill__name", "skill__roles")
        )
        if not rows:
            return Response({"method": "empty", "roles": [], "skills": []})
        path = Path(os.getenv("JOB_ROLE_MODEL_FILE", settings.BASE_DIR / "role_model.json"))
        model = None
        if path.is_file():
            try:
                model = json.loads(path.read_text(encoding="utf8"))
                ranking = rank_roles(model, [slug for slug, _, _ in rows])
            except (OSError, ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
                raise BusinessError(
                    "ROLE_MODEL_UNAVAILABLE", "직군 추천 모델을 사용할 수 없어요.", status=503
                ) from exc
        if model is not None and ranking:
            method = "spark_ml"
            slugs = ranking[:MAX_RECOMMENDATIONS]
            vocab = set(model["vocabulary"])
            names = [name for slug, name, _ in rows if slug in vocab]
        else:
            method = "dictionary"
            counts = Counter(role for _, _, roles in rows for role in sorted(set(roles)))
            slugs = [role for role, _ in counts.most_common(MAX_RECOMMENDATIONS)]
            names = [name for _, name, roles in rows if set(roles).intersection(slugs)]
        roles = JobRole.objects.in_bulk(slugs, field_name="slug")
        return Response(
            {
                "method": method,
                "skills": names,
                "roles": [{"slug": s, "name": roles[s].name} for s in slugs if s in roles],
            }
        )
