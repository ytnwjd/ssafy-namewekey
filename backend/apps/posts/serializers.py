"""자료 공유 serializer."""

import re

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.masking import MaskedUserMixin
from apps.accounts.models import User
from apps.companies.models import Company
from apps.posts.models import EXCERPT_SOURCE_MAX, Post, PostLike
from apps.posts.permissions import can_delete_post, can_edit_post
from apps.profiles.images import ProfileImageField

TITLE_MAX = 150
BODY_MAX = 50000
TAG_MAX = 30
TAGS_MAX = 10
EXCERPT_MAX = 120

# 목록 미리보기에서 지울 Markdown 문법. 기호 자체를 지우지 않고 문법으로 쓰였을 때만 지운다
# (본문 속 dp[i] · (필수) · 2026-12-21 · snake_case · 합격! 은 그대로 둔다)
_CODE_BLOCK = re.compile(r"```.*?(```|\Z)", re.DOTALL)
_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
# 줄 앞: 인용 · 제목 · 목록 · 할 일 목록 기호 (인용 안 목록처럼 겹쳐도 다 지운다)
_LINE_PREFIX = re.compile(
    r"^[ \t]*(?:>[ \t]?|#{1,6}[ \t]+|[-*+][ \t]+(?:\[[ xX]\][ \t]+)?|\d+[.)][ \t]+)+",
    re.MULTILINE,
)
_RULE_LINE = re.compile(r"^[ \t]*(?:[-*_][ \t]*){3,}$", re.MULTILINE)  # 구분선
_TABLE_RULE = re.compile(
    r"^[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)+\|?[ \t]*$", re.MULTILINE
)
_TABLE_ROW = re.compile(r"^[ \t]*\|.*$", re.MULTILINE)
_INLINE_CODE = re.compile(r"`([^`\n]*)`")
_BOLD = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_STRIKE = re.compile(r"~~(?=\S)(.+?)(?<=\S)~~")
_ITALIC_STAR = re.compile(r"(?<![\w*])\*(?=\S)(.+?)(?<=\S)\*(?![\w*])")
_ITALIC_UNDERSCORE = re.compile(r"(?<!\w)_(?=\S)(.+?)(?<=\S)_(?!\w)")


def make_excerpt(body):
    """목록 미리보기. Markdown 문법과 줄바꿈을 지우고 앞 120자만.

    정규식은 글이 길수록 제곱으로 느려진다 (닫지 않은 ** 등이 많은 5만 자는 10초쯤 걸리고,
    그동안 다른 요청 · 채팅까지 멈춘다). 그래서 앞부분만 잘라서 처리한다.
    """
    text = _CODE_BLOCK.sub(" ", body[:EXCERPT_SOURCE_MAX])
    text = _IMAGE.sub(r"\1", text)
    text = _LINK.sub(r"\1", text)
    text = _TABLE_RULE.sub(" ", text)
    text = _TABLE_ROW.sub(lambda row: row.group(0).replace("|", " "), text)
    text = _RULE_LINE.sub(" ", text)
    text = _LINE_PREFIX.sub("", text)
    text = _INLINE_CODE.sub(r"\1", text)
    text = _BOLD.sub(r"\2", text)
    text = _STRIKE.sub(r"\1", text)
    text = _ITALIC_STAR.sub(r"\1", text)
    text = _ITALIC_UNDERSCORE.sub(r"\1", text)
    text = " ".join(text.split())
    return text if len(text) <= EXCERPT_MAX else text[:EXCERPT_MAX].rstrip() + "…"


def clean_tags(tags):
    """앞뒤 공백 · 앞의 #을 빼고, 빈 태그와 같은 태그(대소문자 무시)를 지운다. 순서는 지킨다."""
    seen, cleaned = set(), []

    for tag in tags:
        tag = tag.strip().lstrip("#").strip()
        key = tag.lower()

        if tag and key not in seen:
            seen.add(key)
            cleaned.append(tag)

    return cleaned


class PostAuthorSerializer(MaskedUserMixin, serializers.ModelSerializer):
    """작성자. 탈퇴했으면 null. 시연 마스킹이면 미동의 사용자를 가린다."""

    profile_image = ProfileImageField()

    class Meta:
        model = User
        fields = ["id", "name", "profile_image"]


class PostCompanySerializer(serializers.ModelSerializer):
    """관련 기업."""

    class Meta:
        model = Company
        fields = ["id", "name"]


class PostListSerializer(serializers.ModelSerializer):
    """목록의 한 줄. 본문 대신 앞부분(excerpt)만. Post.objects.for_list()로 읽은 글을 받는다."""

    excerpt = serializers.SerializerMethodField()
    author = PostAuthorSerializer(allow_null=True)
    company = PostCompanySerializer(allow_null=True)

    class Meta:
        model = Post
        fields = [
            "id",
            "status",
            "category",
            "title",
            "excerpt",
            "tags",
            "author",
            "company",
            "like_count",
            "view_count",
            "published_at",
            "updated_at",
        ]

    @extend_schema_field(serializers.CharField())
    def get_excerpt(self, post):
        """본문 앞 120자 (Markdown 기호 없이)."""
        return make_excerpt(post.body_head)


class PostDetailSerializer(serializers.ModelSerializer):
    """상세. context에 user가 있어야 한다 (can_edit · can_delete 계산)."""

    author = PostAuthorSerializer(allow_null=True)
    company = PostCompanySerializer(allow_null=True)
    can_edit = serializers.SerializerMethodField()
    can_delete = serializers.SerializerMethodField()
    is_liked = serializers.SerializerMethodField()

    class Meta:
        model = Post
        fields = [
            "id",
            "status",
            "category",
            "title",
            "body",
            "tags",
            "author",
            "company",
            "is_ai_drafted",
            "is_hidden",
            "like_count",
            "is_liked",
            "view_count",
            "can_edit",
            "can_delete",
            "published_at",
            "created_at",
            "updated_at",
        ]

    @extend_schema_field(serializers.BooleanField())
    def get_can_edit(self, post):
        """요청한 사람이 고칠 수 있는지 (작성자, 숨기지 않은 글)."""
        return can_edit_post(self.context["user"], post)

    @extend_schema_field(serializers.BooleanField())
    def get_can_delete(self, post):
        """요청한 사람이 지울 수 있는지 (작성자 · 그 반 반장 · 루트)."""
        return can_delete_post(self.context["user"], post)

    @extend_schema_field(serializers.BooleanField())
    def get_is_liked(self, post):
        """요청한 사람이 좋아요를 눌렀는지."""
        return PostLike.objects.filter(post=post, user=self.context["user"]).exists()


class PostLikeResponseSerializer(serializers.Serializer):
    """좋아요 누르기 · 취소 응답."""

    liked = serializers.BooleanField()
    like_count = serializers.IntegerField()


class PostWriteSerializer(serializers.Serializer):
    """작성 · 수정 요청. 수정은 partial로 바꿀 필드만 보낸다."""

    category = serializers.ChoiceField(choices=Post.Category.choices)
    title = serializers.CharField(max_length=TITLE_MAX)
    body = serializers.CharField(
        max_length=BODY_MAX, allow_blank=True, trim_whitespace=False, default=""
    )
    tags = serializers.ListField(
        child=serializers.CharField(max_length=TAG_MAX, allow_blank=True),
        max_length=TAGS_MAX * 2,  # 정리 전 개수 (중복 · 빈 태그는 지운 뒤 다시 센다)
        default=list,
    )
    company_id = serializers.PrimaryKeyRelatedField(
        queryset=Company.objects.all(), source="company", allow_null=True, default=None
    )
    source_text = serializers.CharField(
        max_length=BODY_MAX, allow_blank=True, trim_whitespace=False, default=""
    )
    is_ai_drafted = serializers.BooleanField(default=False)
    status = serializers.ChoiceField(choices=Post.Status.choices, default=Post.Status.PUBLISHED)

    def validate_tags(self, tags):
        """정리한 뒤 10개까지."""
        tags = clean_tags(tags)
        if len(tags) > TAGS_MAX:
            raise serializers.ValidationError(f"태그는 {TAGS_MAX}개까지 달 수 있어요.")
        return tags


class PostListParamsSerializer(serializers.Serializer):
    """목록 쿼리. ordering = -published_at(최신순, 기본) / -like_count(좋아요순)."""

    category = serializers.ChoiceField(choices=Post.Category.choices, required=False)
    tag = serializers.CharField(max_length=TAG_MAX, required=False)

    def validate_tag(self, tag):
        """저장할 때처럼 앞의 #과 공백을 뺀다."""
        return tag.lstrip("#").strip()

    q = serializers.CharField(max_length=100, required=False)
    ordering = serializers.ChoiceField(
        choices=["-published_at", "-like_count"], default="-published_at"
    )
    status = serializers.ChoiceField(choices=Post.Status.choices, default=Post.Status.PUBLISHED)
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)


MEMO_MIN = 20
MEMO_MAX = 8000
TAG_SOURCE_MIN = 10


class PostAiUsageSerializer(serializers.Serializer):
    """오늘 쓴 횟수와 하루 한도."""

    used = serializers.IntegerField()
    limit = serializers.IntegerField()


class PostAiUsageResponseSerializer(serializers.Serializer):
    """AI 초안 · 태그 추천의 오늘 사용량."""

    draft = PostAiUsageSerializer()
    tags = PostAiUsageSerializer()


class PostAiDraftRequestSerializer(serializers.Serializer):
    """AI 초안 요청. 붙여 넣은 메모로 제목 · 본문 · 태그를 만든다 (저장하지 않음)."""

    category = serializers.ChoiceField(choices=Post.Category.choices)
    memo = serializers.CharField(
        min_length=MEMO_MIN,
        max_length=MEMO_MAX,
        error_messages={
            "min_length": f"메모를 {MEMO_MIN}자 이상 붙여 넣어 주세요.",
            "max_length": f"메모는 {MEMO_MAX}자까지 넣을 수 있어요.",
        },
    )


class PostAiDraftResponseSerializer(serializers.Serializer):
    """AI 초안. 편집기에 채워 넣고 사용자가 고친 뒤 저장한다."""

    title = serializers.CharField()
    body = serializers.CharField()
    tags = serializers.ListField(child=serializers.CharField())
    usage = PostAiUsageSerializer()


class PostAiTagsRequestSerializer(serializers.Serializer):
    """태그 추천 요청. 지금 쓰고 있는 제목 · 본문."""

    title = serializers.CharField(max_length=TITLE_MAX, allow_blank=True, default="")
    body = serializers.CharField(
        max_length=BODY_MAX, allow_blank=True, trim_whitespace=False, default=""
    )

    def validate(self, attrs):
        if len((attrs["title"] + attrs["body"]).strip()) < TAG_SOURCE_MIN:
            raise serializers.ValidationError(
                {"body": [f"제목이나 본문을 {TAG_SOURCE_MIN}자 이상 써 주세요."]}
            )
        return attrs


class PostAiTagsResponseSerializer(serializers.Serializer):
    """추천 태그 (3~5개, 작성자가 골라서 넣는다)."""

    tags = serializers.ListField(child=serializers.CharField())
    usage = PostAiUsageSerializer()
