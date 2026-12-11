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
    ordering = serializers.ChoiceField(
        choices=("latest", "deadline", "match"),
        required=False,
    )


class JobPostingSkillSerializer(serializers.ModelSerializer):
    """공고 요구 스킬."""

    slug = serializers.CharField(source="skill.slug")
    name = serializers.CharField(source="skill.name")

    class Meta:
        model = JobPostingSkill
        fields = ("slug", "name", "is_required")
        read_only_fields = fields


class JobPostingListSerializer(serializers.ModelSerializer):
    """채용 공고 목록 및 추천 결과."""

    company_name = serializers.CharField(source="company_name_raw")
    match_score = serializers.IntegerField(read_only=True, allow_null=True)
    is_scrapped = serializers.BooleanField(read_only=True)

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
            "match_score",
            "is_scrapped",
        )
        read_only_fields = fields


class JobRecommendationSerializer(JobPostingListSerializer):
    """매칭 점수 및 매칭 이유."""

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
            "matched_skill_slugs",
            "missing_skill_slugs",
            "is_role_matched",
            "computed_at",
        )
        read_only_fields = fields


class JobPostingDetailSerializer(JobRecommendationSerializer):
    """채용 공고 상세 정보."""

    required_skills = JobPostingSkillSerializer(
        source="posting_skills",
        many=True,
        read_only=True,
    )

    class Meta(JobRecommendationSerializer.Meta):
        fields = JobRecommendationSerializer.Meta.fields + (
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
