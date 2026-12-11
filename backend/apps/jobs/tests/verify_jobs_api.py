"""격리 환경의 Fixture 기반 채용 API 검증."""

from django.contrib.auth import get_user_model
from django.db import connection
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.jobs.models import JobMatchScore, JobPosting


def verify_jobs_api():
    # 운영 DB에서 실행되는 것을 방지한다.
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database()")
        database = cursor.fetchone()[0]

    if database != "wekey_verify":
        raise RuntimeError("Verification database required")

    if connection.settings_dict["HOST"] != "wekey-sprint-service-pg":
        raise RuntimeError("Verification database host required")

    user_model = get_user_model()

    user = user_model.objects.get(email="match01@example.invalid")

    posting = JobPosting.objects.get(
        source="work24",
        source_id="FIXTURE001",
    )

    client = APIClient()

    # 실제 JWT 인증을 사용한다.
    token = RefreshToken.for_user(user).access_token

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    cases = [
        ("TC01_LIST", "/api/v1/jobs/", 200),
        (
            "TC02_DETAIL",
            f"/api/v1/jobs/{posting.pk}/",
            200,
        ),
        (
            "TC03_RECOMMENDATION",
            "/api/v1/jobs/recommendations/",
            200,
        ),
        (
            "TC04_SEARCH",
            "/api/v1/jobs/?q=Python",
            200,
        ),
        (
            "TC05_LOCATION",
            "/api/v1/jobs/?location=서울",
            200,
        ),
        (
            "TC06_CAREER",
            "/api/v1/jobs/?career_type=new",
            200,
        ),
        (
            "TC07_ROLE",
            "/api/v1/jobs/?job_role=data",
            200,
        ),
        (
            "TC08_SKILL",
            "/api/v1/jobs/?skill=python",
            200,
        ),
        (
            "TC09_MATCH_ORDER",
            "/api/v1/jobs/?ordering=match",
            200,
        ),
        (
            "TC10_DEADLINE_ORDER",
            "/api/v1/jobs/?ordering=deadline",
            200,
        ),
        (
            "TC11_INVALID_CAREER",
            "/api/v1/jobs/?career_type=invalid",
            400,
        ),
        (
            "TC12_INVALID_ORDER",
            "/api/v1/jobs/?ordering=invalid",
            400,
        ),
        (
            "TC13_NOT_FOUND",
            "/api/v1/jobs/999999999/",
            404,
        ),
    ]

    passed = 0

    for name, url, expected_status in cases:
        response = client.get(
            url,
            HTTP_HOST="localhost",
        )

        print(f"\n===== {name} =====")
        print("STATUS:", response.status_code)
        print("BODY:", response.content.decode("utf-8"))

        if response.status_code == expected_status:
            print("PASS")
            passed += 1
        else:
            print("FAIL")

    # 인증되지 않은 사용자 접근 확인
    client.credentials()

    response = client.get(
        "/api/v1/jobs/",
        HTTP_HOST="localhost",
    )

    print("\n===== TC14_UNAUTHENTICATED =====")
    print("STATUS:", response.status_code)

    if response.status_code == 401:
        print("PASS")
        passed += 1
    else:
        print("FAIL")

    # DB에 저장된 실제 매칭 결과 확인
    print("\n===== EXPECTED MATCH SCORES =====")

    scores = JobMatchScore.objects.filter(user=user).order_by("-score", "job_posting_id")

    for score in scores:
        print(
            score.job_posting_id,
            score.score,
            score.matched_skill_slugs,
            score.missing_skill_slugs,
            score.is_role_matched,
        )

    total = len(cases) + 1

    print(f"\nRESULT: {passed}/{total} PASS")

    if passed != total:
        raise RuntimeError("Jobs API verification failed")


verify_jobs_api()
