"""위키 문서 조회 serializer.

섹션 serializer는 context에 user · document · children(상위 섹션 id → 하위 섹션 목록)이 있어야 한다.
"""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.masking import MaskedUserMixin, display_name, display_title
from apps.accounts.models import User
from apps.accounts.serializers import ClassBriefSerializer
from apps.common.permissions import MAX_BIGINT
from apps.companies.models import Company
from apps.profiles.images import ProfileImageField
from apps.profiles.models import UserSkill
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection
from apps.wiki.permissions import can_add_subsection, can_edit_section, can_manage_sections


class WikiDesiredRoleSerializer(serializers.Serializer):
    """희망 직군."""

    slug = serializers.CharField(source="job_role.slug")
    name = serializers.CharField(source="job_role.name")


class WikiSkillSerializer(serializers.Serializer):
    """보유 기술."""

    slug = serializers.CharField(source="skill.slug")
    name = serializers.CharField(source="skill.name")
    level = serializers.IntegerField()


class WikiOwnerSerializer(MaskedUserMixin, serializers.ModelSerializer):
    """프로필 헤더. 희망 직군은 우선순위순, 기술은 경험 없음(0)을 빼고 숙련도 높은 순.

    시연 마스킹이면 미동의 사용자의 이름 · 사진 · GitHub 주소를 가린다.
    """

    profile_image = ProfileImageField()
    desired_roles = serializers.SerializerMethodField()
    skills = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "name",
            "headline",
            "profile_image",
            "github_url",
            "desired_roles",
            "skills",
        ]

    @extend_schema_field(WikiDesiredRoleSerializer(many=True))
    def get_desired_roles(self, user):
        """희망 직군 (최대 3개)."""
        roles = sorted(user.desired_roles.all(), key=lambda role: role.priority)
        return WikiDesiredRoleSerializer(roles, many=True).data

    @extend_schema_field(WikiSkillSerializer(many=True))
    def get_skills(self, user):
        """보유 기술."""
        skills = [
            item for item in user.user_skills.all() if item.level > UserSkill.Level.NO_EXPERIENCE
        ]
        skills.sort(key=lambda item: (-item.level, item.skill.name.lower()))
        return WikiSkillSerializer(skills, many=True).data


class WikiCompanySerializer(serializers.ModelSerializer):
    """기업 위키의 기업 정보."""

    class Meta:
        model = Company
        fields = ["id", "name"]


class WikiEditorSerializer(MaskedUserMixin, serializers.ModelSerializer):
    """고친 사람. 시연 마스킹이면 미동의 사용자 이름을 가린다."""

    class Meta:
        model = User
        fields = ["id", "name"]


class WikiLastEditSerializer(serializers.Serializer):
    """마지막 편집. 고친 사람이 탈퇴했으면 editor는 null."""

    editor = WikiEditorSerializer(allow_null=True)
    edited_at = serializers.DateTimeField(source="created_at")


class WikiChildSectionSerializer(serializers.ModelSerializer):
    """하위 섹션. 숨긴 섹션은 body를 null로 보낸다."""

    body = serializers.SerializerMethodField()
    can_edit = serializers.SerializerMethodField()
    # 마지막으로 고친 사람 (편집 충돌 안내에 쓴다). 아직 아무도 안 고쳤거나 탈퇴했으면 null
    last_edited_by = WikiEditorSerializer(allow_null=True, read_only=True)

    class Meta:
        model = WikiSection
        fields = [
            "id",
            "template_key",
            "heading",
            "body",
            "version",
            "edit_scope",
            "is_hidden",
            "can_edit",
            "updated_at",
            "last_edited_by",
        ]

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_body(self, section):
        """숨긴 섹션은 본문을 보내지 않는다."""
        return None if section.is_hidden else section.body

    @extend_schema_field(serializers.BooleanField())
    def get_can_edit(self, section):
        """요청한 사용자가 이 섹션을 고칠 수 있는지."""
        return can_edit_section(self.context["user"], self.context["document"], section)


class WikiSectionSerializer(WikiChildSectionSerializer):
    """상위 섹션과 그 아래 하위 섹션 (한 단계)."""

    can_add_child = serializers.SerializerMethodField()
    children = serializers.SerializerMethodField()

    class Meta(WikiChildSectionSerializer.Meta):
        fields = [*WikiChildSectionSerializer.Meta.fields, "can_add_child", "children"]

    @extend_schema_field(serializers.BooleanField())
    def get_can_add_child(self, section):
        """요청한 사용자가 이 섹션 아래에 하위 섹션을 추가할 수 있는지 (개수 상한은 화면이 본다)."""
        return can_add_subsection(self.context["user"], self.context["document"], section)

    @extend_schema_field(WikiChildSectionSerializer(many=True))
    def get_children(self, section):
        """하위 섹션 목록. 상위 섹션을 숨기면 하위 섹션도 보내지 않는다."""
        if section.is_hidden:
            return []
        children = self.context["children"].get(section.pk, [])
        return WikiChildSectionSerializer(children, many=True, context=self.context).data


class WikiDocumentSerializer(serializers.ModelSerializer):
    """위키 문서 조회. context에 sections(상위 섹션 목록)와 last_edit가 있어야 한다."""

    owner = serializers.SerializerMethodField()
    company = WikiCompanySerializer(read_only=True, allow_null=True)
    last_edit = serializers.SerializerMethodField()
    can_manage_sections = serializers.SerializerMethodField()
    sections = serializers.SerializerMethodField()

    class Meta:
        model = WikiDocument
        fields = [
            "id",
            "doc_type",
            "title",
            "view_count",
            "owner",
            "company",
            "last_edit",
            "can_manage_sections",
            "sections",
        ]

    def to_representation(self, document):
        """개인 위키 제목은 주인 이름이라 시연 마스킹 때 같이 가린다."""
        data = super().to_representation(document)
        data["title"] = display_title(document)
        return data

    @extend_schema_field(WikiOwnerSerializer(allow_null=True))
    def get_owner(self, document):
        """개인 위키 주인의 프로필 헤더. 기업 위키는 null."""
        if document.owner is None:
            return None
        return WikiOwnerSerializer(document.owner).data

    @extend_schema_field(WikiLastEditSerializer(allow_null=True))
    def get_last_edit(self, document):
        """가장 최근 편집 이력."""
        revision = self.context["last_edit"]
        return None if revision is None else WikiLastEditSerializer(revision).data

    @extend_schema_field(serializers.BooleanField())
    def get_can_manage_sections(self, document):
        """하위 섹션을 지우거나 순서를 바꿀 수 있는지. 개인 위키는 주인, 기업 위키는 루트."""
        return can_manage_sections(self.context["user"], document)

    @extend_schema_field(WikiSectionSerializer(many=True))
    def get_sections(self, document):
        """상위 섹션 목록 (sort_order순)."""
        return WikiSectionSerializer(self.context["sections"], many=True, context=self.context).data


class WikiSectionUpdateSerializer(serializers.Serializer):
    """섹션 편집 요청. version은 편집을 시작할 때 화면이 받은 값."""

    heading = serializers.CharField(max_length=100)
    body = serializers.CharField(max_length=20000, allow_blank=True, trim_whitespace=False)
    version = serializers.IntegerField(min_value=1)
    summary = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    edit_scope = serializers.ChoiceField(
        choices=[WikiSection.EditScope.OWNER, WikiSection.EditScope.CLASS], required=False
    )


class WikiSectionCreateSerializer(serializers.Serializer):
    """하위 섹션 추가 요청. parent_id는 상위 섹션 id (개인: 취준 현황, 기업: 기본 섹션)."""

    parent_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT)
    heading = serializers.CharField(max_length=100)
    body = serializers.CharField(
        max_length=20000, required=False, allow_blank=True, trim_whitespace=False, default=""
    )
    summary = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class WikiSectionOrderSerializer(serializers.Serializer):
    """하위 섹션 순서 변경 요청. 한 상위 섹션의 하위 섹션 id 전부를 보여 줄 순서대로."""

    section_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=MAX_BIGINT),
        min_length=1,
        max_length=50,
    )

    def validate_section_ids(self, value):
        """같은 id가 두 번 오면 순서를 정할 수 없다."""
        if len(set(value)) != len(value):
            raise serializers.ValidationError("같은 섹션이 두 번 들어 있어요.")
        return value


class WikiMemberEditorSerializer(serializers.Serializer):
    """목록의 마지막 편집. 쿼리셋에서 annotate한 값으로 만든다."""

    editor = WikiEditorSerializer(allow_null=True)
    edited_at = serializers.DateTimeField()


class WikiMemberSerializer(serializers.ModelSerializer):
    """구성원 목록의 개인 위키 카드 하나.

    owner는 조회 API의 프로필 헤더와 같은 모양이다.
    last_edit.editor는 마지막 편집 이력을 쓴 사람 (탈퇴했으면 null).
    """

    owner = WikiOwnerSerializer()
    last_edit = serializers.SerializerMethodField()

    class Meta:
        model = WikiDocument
        fields = ["id", "title", "owner", "edit_count", "view_count", "is_hidden", "last_edit"]

    def get_fields(self):
        """class는 파이썬 예약어라 여기서 추가한다 (루트가 여러 반을 볼 때 구분용)."""
        fields = super().get_fields()
        fields["class"] = ClassBriefSerializer(source="classroom", read_only=True, allow_null=True)
        return fields

    def to_representation(self, document):
        """개인 위키 제목은 주인 이름이라 시연 마스킹 때 같이 가린다."""
        data = super().to_representation(document)
        data["title"] = display_title(document)
        return data

    @extend_schema_field(WikiMemberEditorSerializer)
    def get_last_edit(self, document):
        """마지막 편집 시각은 문서 수정 시각 (내용을 고칠 때만 바뀐다)."""
        # 고친 사람이 탈퇴해 editor_id가 비었으면 editor는 null (화면에서 "탈퇴한 사용자")
        editor = None
        if document.last_editor_id is not None:
            name = display_name(document.last_editor_name, document.last_editor_consented)
            editor = {"id": document.last_editor_id, "name": name}
        return WikiMemberEditorSerializer({"editor": editor, "edited_at": document.updated_at}).data


class WikiMemberParamsSerializer(serializers.Serializer):
    """구성원 목록 검색 조건."""

    q = serializers.CharField(required=False, allow_blank=True, max_length=50)
    class_id = serializers.IntegerField(required=False, min_value=1, help_text="루트만")
    page = serializers.IntegerField(required=False, min_value=1)
    page_size = serializers.IntegerField(required=False, min_value=1, max_value=100)


def _visible_heading(revision):
    """숨긴 버전은 제목도 보내지 않는다 (숨긴 이유가 제목에 있을 수 있다)."""
    return None if revision.is_hidden else revision.heading


def _visible_summary(revision):
    """편집 요약은 본문과 같은 기준으로 가린다. 요약에 숨긴 내용이 적혀 있을 수 있다."""
    if revision.is_hidden or revision.section.is_hidden:
        return None
    return revision.summary


class WikiRevisionSerializer(serializers.ModelSerializer):
    """편집 이력 한 줄. 본문은 보내지 않는다 (비교 API에서 받는다).

    previous_id는 같은 섹션의 바로 앞 버전 id (첫 버전이면 null), is_latest는 섹션의 최신
    버전인지. 둘 다 쿼리셋에서 annotate한다.
    context의 can_hide는 요청한 사용자가 이 문서의 버전을 숨길 수 있는지.
    """

    section_heading = serializers.CharField(source="section.heading")
    heading = serializers.SerializerMethodField()
    summary = serializers.SerializerMethodField()
    editor = WikiEditorSerializer(allow_null=True)
    previous_id = serializers.IntegerField(allow_null=True)
    can_hide = serializers.SerializerMethodField()

    class Meta:
        model = WikiRevision
        fields = [
            "id",
            "section_id",
            "section_heading",
            "version",
            "heading",
            "summary",
            "editor",
            "is_hidden",
            "can_hide",
            "previous_id",
            "created_at",
        ]

    @extend_schema_field(serializers.BooleanField())
    def get_can_hide(self, revision):
        """숨길 수 있는 버전인지. 이미 숨긴 버전과 섹션의 최신 버전은 숨길 수 없다."""
        return (
            bool(self.context.get("can_hide")) and not revision.is_hidden and not revision.is_latest
        )

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_heading(self, revision):
        """그 버전의 섹션 제목. 숨긴 버전은 null."""
        return _visible_heading(revision)

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_summary(self, revision):
        """편집 요약. 숨긴 버전 · 숨긴 섹션의 버전은 null."""
        return _visible_summary(revision)


class WikiRevisionDetailSerializer(serializers.ModelSerializer):
    """비교할 버전 하나. 숨긴 버전 · 숨긴 섹션의 버전은 본문 · 편집 요약이 null."""

    heading = serializers.SerializerMethodField()
    body = serializers.SerializerMethodField()
    summary = serializers.SerializerMethodField()
    editor = WikiEditorSerializer(allow_null=True)

    class Meta:
        model = WikiRevision
        fields = [
            "id",
            "version",
            "heading",
            "body",
            "summary",
            "editor",
            "is_hidden",
            "created_at",
        ]

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_heading(self, revision):
        """숨긴 버전은 null."""
        return _visible_heading(revision)

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_body(self, revision):
        """숨긴 버전이거나 지금 섹션이 숨겨져 있으면 null (이력으로 숨긴 본문을 볼 수 없게)."""
        if revision.is_hidden or revision.section.is_hidden:
            return None
        return revision.body

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_summary(self, revision):
        """본문과 같은 기준으로 null."""
        return _visible_summary(revision)


class WikiCompareSectionSerializer(serializers.ModelSerializer):
    """비교하는 섹션의 지금 상태."""

    class Meta:
        model = WikiSection
        fields = ["id", "heading", "is_hidden"]


class WikiCompareSerializer(serializers.Serializer):
    """버전 비교 응답 {section, from, to}. diff는 화면에서 계산한다."""

    section = WikiCompareSectionSerializer()
    to = WikiRevisionDetailSerializer()

    def get_fields(self):
        """from은 예약어라 클래스 속성으로 못 쓰니 여기서 넣는다."""
        fields = super().get_fields()
        return {
            "section": fields["section"],
            "from": WikiRevisionDetailSerializer(),
            "to": fields["to"],
        }


class WikiRevisionListParamsSerializer(serializers.Serializer):
    """편집 이력 목록 조건. section_id를 주면 그 섹션 이력만."""

    section_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT, required=False)


class WikiCompareParamsSerializer(serializers.Serializer):
    """비교할 두 버전 (wiki_revision id)."""

    to = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT)

    def get_fields(self):
        """from은 예약어라 클래스 속성으로 못 쓰니 여기서 넣는다."""
        fields = super().get_fields()
        fields["from"] = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT)
        return fields
