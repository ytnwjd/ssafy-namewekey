"""채용 공고 API의 요청 및 응답 형식."""

from rest_framework import serializers

from apps.jobs.models import JobPosting, JobPostingSkill, JobScrap


class JobSearchParamsSerializer(serializers.Serializer):
    """채용 공고 검색 및 필터링 조건."""

    q = serializers.CharField(max_length=100, required=False, allow_blank=True)
    location = serializers.CharField(max_length=30, required=False, allow_blank=True)
    career_type = serializers.ChoiceField(
        choices=JobPosting.CareerType.choices,
        required=False,
    )
    job_role = serializers.CharField(max_length=50, required=False)
    skill = serializers.CharField(max_length=100, required=False)
    skills = serializers.CharField(max_length=2000, required=False)
    is_closed = serializers.BooleanField(required=False, default=False)
    ordering = serializers.ChoiceField(
        choices=("latest", "deadline", "match"),
        required=False,
    )

    def validate_skills(self, value):
        slugs = list(dict.fromkeys(slug.strip() for slug in value.split(",")))

        if any(not slug or len(slug) > 100 for slug in slugs):
            raise serializers.ValidationError("올바른 기술 슬러그를 입력해주세요.")

        if len(slugs) > 20:
            raise serializers.ValidationError("기술 필터는 최대 20개까지 입력할 수 있습니다.")

        return slugs


class JobScrapSearchParamsSerializer(serializers.Serializer):
    """스크랩 목록 정렬 조건."""

    ordering = serializers.ChoiceField(
        choices=("-created_at", "deadline_at"),
        required=False,
        default="-created_at",
    )


class JobPostingSkillSerializer(serializers.ModelSerializer):
    """공고 요구 스킬."""

    slug = serializers.CharField(source="skill.slug")
    name = serializers.CharField(source="skill.name")

    class Meta:
        model = JobPostingSkill
        fields = ("slug", "name", "is_required", "alternative_group")
        read_only_fields = fields


class JobPostingListSerializer(serializers.ModelSerializer):
    """채용 공고 목록 및 추천 결과."""

    company_name = serializers.CharField(source="company_name_raw")
    is_closed = serializers.BooleanField(read_only=True)
    match_score = serializers.IntegerField(read_only=True, allow_null=True)
    is_scrapped = serializers.BooleanField(read_only=True)
    posted_at = serializers.DateTimeField(read_only=True, allow_null=True)

    class Meta:
        model = JobPosting
        fields = (
            "id",
            "source",
            "company_id",
            "company_name",
            "title",
            "location",
            "career_type",
            "employment_type",
            "salary_text",
            "job_roles",
            "keywords",
            "posted_at",
            "deadline_at",
            "is_always_open",
            "is_closed",
            "match_score",
            "is_scrapped",
        )
        read_only_fields = fields


class JobRecommendationSerializer(JobPostingListSerializer):
    """매칭 점수 및 매칭 이유."""

    alternative_skill_groups = serializers.SerializerMethodField()

    def get_alternative_skill_groups(self, obj) -> list[dict]:
        groups = {}
        for row in obj.posting_skills.all():
            if row.alternative_group is not None:
                groups.setdefault(row.alternative_group, []).append(row)
        return [
            {
                "id": group_id,
                "is_required": rows[0].is_required,
                "skills": sorted(row.skill.slug for row in rows),
                "names": [r.skill.name for r in sorted(rows, key=lambda r: r.skill.slug)],
            }
            for group_id, rows in sorted(groups.items())
        ]

    matched_skill_slugs = serializers.ListField(
        child=serializers.CharField(),
        read_only=True,
        allow_null=True,
    )
    missing_skill_slugs = serializers.ListField(
        child=serializers.CharField(),
        read_only=True,
        allow_null=True,
    )
    is_role_matched = serializers.BooleanField(read_only=True, allow_null=True)
    computed_at = serializers.DateTimeField(read_only=True, allow_null=True)

    class Meta(JobPostingListSerializer.Meta):
        fields = JobPostingListSerializer.Meta.fields + (
            "alternative_skill_groups",
            "matched_skill_slugs",
            "missing_skill_slugs",
            "is_role_matched",
            "computed_at",
        )
        read_only_fields = fields


class JobPostingCompanySerializer(serializers.Serializer):
    """채용 공고에 연결된 기업의 기본 정보."""

    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)


class JobPostingDetailSerializer(JobRecommendationSerializer):
    """채용 공고 상세 정보."""

    company = JobPostingCompanySerializer(
        read_only=True,
        allow_null=True,
    )
    company_name_raw = serializers.CharField(read_only=True)

    required_skills = JobPostingSkillSerializer(
        source="posting_skills",
        many=True,
        read_only=True,
    )

    class Meta(JobRecommendationSerializer.Meta):
        fields = JobRecommendationSerializer.Meta.fields + (
            "company",
            "company_name_raw",
            "url",
            "description",
            "career_min",
            "career_max",
            "education",
            "required_skills",
        )
        read_only_fields = fields


class JobScrapMemoSerializer(serializers.Serializer):
    """스크랩 메모 입력 검증."""

    memo = serializers.CharField(
        max_length=2000,
        allow_blank=True,
    )


class JobScrapSerializer(serializers.ModelSerializer):
    """사용자 스크랩 응답."""

    class Meta:
        model = JobScrap
        fields = (
            "id",
            "job_posting_id",
            "memo",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class JobScrapListSerializer(JobPostingListSerializer):
    """스크랩한 채용 공고 목록."""

    scrap_id = serializers.IntegerField(read_only=True)
    memo = serializers.CharField(read_only=True)
    scrapped_at = serializers.DateTimeField(read_only=True)

    class Meta(JobPostingListSerializer.Meta):
        fields = JobPostingListSerializer.Meta.fields + (
            "scrap_id",
            "memo",
            "scrapped_at",
        )
        read_only_fields = fields
