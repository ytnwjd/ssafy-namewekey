"""메인 화면 serializer."""

from rest_framework import serializers

from apps.accounts.serializers import ClassBriefSerializer
from apps.main.models import Notice
from apps.posts.serializers import PostListSerializer
from apps.wiki.serializers import WikiMemberSerializer


class NoticeSerializer(serializers.ModelSerializer):
    """사용자에게 보여 줄 공지. class가 null이면 모든 반 공지."""

    class Meta:
        model = Notice
        fields = ["id", "title", "body", "is_pinned", "created_at", "updated_at"]

    def get_fields(self):
        """class는 파이썬 예약어라 여기서 추가한다."""
        fields = super().get_fields()
        fields["class"] = ClassBriefSerializer(source="classroom", read_only=True, allow_null=True)
        return fields


class CommunityBriefingSerializer(serializers.Serializer):
    """상단 브리핑 숫자."""

    new_post_count = serializers.IntegerField(help_text="최근 7일 우리 반에 올라온 자료 수")
    wiki_edit_count = serializers.IntegerField(help_text="오늘 우리 반 위키 편집 수")
    classmate_count = serializers.IntegerField(help_text="위키가 있는 우리 반 구성원 수 (나 포함)")


class CommunityWikiEditorSerializer(serializers.Serializer):
    """위키를 고친 사람."""

    id = serializers.IntegerField()
    name = serializers.CharField()


class CommunityWikiDocumentSerializer(serializers.Serializer):
    """고친 문서."""

    id = serializers.IntegerField()
    title = serializers.CharField()


class CommunityWikiEditSerializer(serializers.Serializer):
    """최근 위키 편집 하나. editor는 탈퇴했으면 null."""

    id = serializers.IntegerField()
    document = CommunityWikiDocumentSerializer()
    section_id = serializers.IntegerField()
    heading = serializers.CharField()
    summary = serializers.CharField()
    is_new = serializers.BooleanField()
    by_owner = serializers.BooleanField()
    editor = CommunityWikiEditorSerializer(allow_null=True)
    created_at = serializers.DateTimeField()


class CommunitySerializer(serializers.Serializer):
    """메인 커뮤니티 위젯 (브리핑 · 최근 자료 · 최근 위키 편집 · 우리 반 친구들)."""

    briefing = CommunityBriefingSerializer()
    recent_posts = PostListSerializer(many=True)
    recent_wiki_edits = CommunityWikiEditSerializer(many=True)
    classmates = WikiMemberSerializer(many=True)
