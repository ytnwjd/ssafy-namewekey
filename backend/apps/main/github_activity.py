"""Read the last complete snapshot from a read-only batch volume."""

import json
import os
from pathlib import Path

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView


class GithubLanguageSerializer(serializers.Serializer):
    language = serializers.CharField()
    events = serializers.IntegerField(min_value=0)
    previous = serializers.IntegerField(min_value=0)
    change = serializers.FloatField(allow_null=True)


class GithubRepoSerializer(serializers.Serializer):
    name = serializers.CharField()
    stars = serializers.IntegerField(min_value=0)
    language = serializers.CharField(allow_null=True, allow_blank=True)


class ActivitySerializer(serializers.Serializer):
    end = serializers.DateTimeField(allow_null=True)
    total = serializers.IntegerField(min_value=0)
    unknown = serializers.IntegerField(min_value=0)
    languages = GithubLanguageSerializer(many=True)
    repos = GithubRepoSerializer(many=True)


def load_snapshot():
    path = Path(os.getenv("GH_SNAPSHOT", "/opt/gh-output/latest.json"))
    try:
        result = json.loads(path.read_text(encoding="utf8"))
    except FileNotFoundError:
        return None
    data = ActivitySerializer(data=result)
    if not data.is_valid():
        raise ValueError("Invalid GitHub snapshot")
    snapshot = data.validated_data
    if (
        snapshot["unknown"] + sum(row["events"] for row in snapshot["languages"])
        != snapshot["total"]
    ):
        raise ValueError("Invalid GitHub event totals")
    return snapshot


class GithubActivity(APIView):
    @extend_schema(
        tags=["trends"],
        responses={200: ActivitySerializer, 503: OpenApiResponse(description="스냅샷 읽기 실패")},
    )
    def get(self, request):
        try:
            result = load_snapshot()
        except (OSError, ValueError):
            return Response(status=503)
        if result is None:
            result = dict(end=None, total=0, unknown=0, languages=[], repos=[])
        return Response(ActivitySerializer(result).data)
