"""Read the last complete snapshot from a read-only batch volume."""
import json
import os
from pathlib import Path

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView


class ActivitySerializer(serializers.Serializer):
    end = serializers.DateTimeField(allow_null=True)
    total = serializers.IntegerField()
    unknown = serializers.IntegerField()
    languages = serializers.ListField(child=serializers.DictField())
    repos = serializers.ListField(child=serializers.DictField())


class GithubActivity(APIView):
    @extend_schema(tags=["main"], responses=ActivitySerializer)
    def get(self, request):
        path = Path(os.getenv("GH_SNAPSHOT", "/opt/gh-output/latest.json"))
        try:
            result = json.loads(path.read_text(encoding="utf8"))
            data = ActivitySerializer(data=result)
            if not data.is_valid():
                return Response(status=503)
            return Response(data.data)
        except FileNotFoundError:
            return Response(dict(end=None, total=0, unknown=0, languages=[], repos=[]))
        except (OSError, ValueError):
            return Response(status=503)
