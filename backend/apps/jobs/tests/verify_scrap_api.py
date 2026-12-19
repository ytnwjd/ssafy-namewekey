"""격리 환경의 채용 공고 스크랩 API 검증."""

from django.contrib.auth import get_user_model
from django.db import connection, transaction
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.jobs.models import JobPosting, JobScrap


def create_client(user):
    client = APIClient()
    token = RefreshToken.for_user(user).access_token
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def verify_scrap_api():
    # 1. 격리 검증 환경 확인
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database()")
        database = cursor.fetchone()[0]

    if database != "wekey_verify":
        raise RuntimeError("Verification database required")

    if connection.settings_dict["HOST"] != "wekey-sprint-service-pg":
        raise RuntimeError("Verification database host required")

    user_model = get_user_model()

    user1 = user_model.objects.get(email="match01@example.invalid")
    user2 = user_model.objects.get(email="match02@example.invalid")

    posting = JobPosting.objects.get(
        source="work24",
        source_id="FIXTURE001",
    )

    client1 = create_client(user1)
    client2 = create_client(user2)

    scrap_url = f"/api/v1/jobs/{posting.pk}/scrap/"
    detail_url = f"/api/v1/jobs/{posting.pk}/"
    list_url = "/api/v1/jobs/scraps/"

    passed = 0

    def check(name, condition):
        nonlocal passed

        if not condition:
            print(f"{name}: FAIL")
            raise AssertionError(name)

        passed += 1
        print(f"{name}: PASS")

    # 2. 검증 데이터 변경은 실행 종료 후 롤백한다.
    with transaction.atomic():
        JobScrap.objects.filter(
            user_id__in=[user1.pk, user2.pk],
            job_posting=posting,
        ).delete()

        # TC01. 최초 스크랩 등록
        response = client1.post(scrap_url, HTTP_HOST="localhost")

        check(
            "TC01_CREATE",
            response.status_code == 201
            and JobScrap.objects.filter(
                user=user1,
                job_posting=posting,
            ).count()
            == 1,
        )

        scrap_id = response.json()["data"]["id"]

        # TC02. 중복 스크랩 등록
        response = client1.post(scrap_url, HTTP_HOST="localhost")

        check(
            "TC02_DUPLICATE_CREATE",
            response.status_code == 200
            and response.json()["data"]["id"] == scrap_id
            and JobScrap.objects.filter(
                user=user1,
                job_posting=posting,
            ).count()
            == 1,
        )

        # TC03. 공고 상세의 스크랩 여부
        response = client1.get(detail_url, HTTP_HOST="localhost")

        check(
            "TC03_DETAIL_SCRAP_STATUS",
            response.status_code == 200 and response.json()["data"]["is_scrapped"] is True,
        )

        # TC04. 스크랩 목록 조회
        response = client1.get(list_url, HTTP_HOST="localhost")

        check(
            "TC04_SCRAP_LIST",
            response.status_code == 200
            and any(row["id"] == posting.pk for row in response.json()["data"]["results"]),
        )

        # TC05. 스크랩 메모 수정
        response = client1.patch(
            scrap_url,
            {"memo": "채용 공고 지원 예정"},
            format="json",
            HTTP_HOST="localhost",
        )

        check(
            "TC05_UPDATE_MEMO",
            response.status_code == 200
            and JobScrap.objects.get(
                user=user1,
                job_posting=posting,
            ).memo
            == "채용 공고 지원 예정",
        )

        # TC06. 메모 길이 제한
        response = client1.patch(
            scrap_url,
            {"memo": "a" * 2001},
            format="json",
            HTTP_HOST="localhost",
        )

        check(
            "TC06_INVALID_MEMO",
            response.status_code == 400
            and JobScrap.objects.get(
                user=user1,
                job_posting=posting,
            ).memo
            == "채용 공고 지원 예정",
        )

        # TC07. 다른 사용자의 스크랩 목록 격리
        response = client2.get(list_url, HTTP_HOST="localhost")

        check(
            "TC07_LIST_ISOLATION",
            response.status_code == 200
            and all(row["id"] != posting.pk for row in response.json()["data"]["results"]),
        )

        # TC08. 다른 사용자의 스크랩 상태 격리
        response = client2.get(detail_url, HTTP_HOST="localhost")

        check(
            "TC08_DETAIL_ISOLATION",
            response.status_code == 200 and response.json()["data"]["is_scrapped"] is False,
        )

        # TC09. 다른 사용자의 메모 수정 방지
        response = client2.patch(
            scrap_url,
            {"memo": "다른 사용자 수정 시도"},
            format="json",
            HTTP_HOST="localhost",
        )

        check(
            "TC09_MEMO_ISOLATION",
            response.status_code == 404
            and JobScrap.objects.get(
                user=user1,
                job_posting=posting,
            ).memo
            == "채용 공고 지원 예정",
        )

        # TC10. 다른 사용자의 스크랩 삭제 방지
        response = client2.delete(scrap_url, HTTP_HOST="localhost")

        check(
            "TC10_DELETE_ISOLATION",
            response.status_code == 200
            and JobScrap.objects.filter(
                user=user1,
                job_posting=posting,
            ).exists(),
        )

        # TC11. 동일 공고를 다른 사용자도 스크랩
        response = client2.post(scrap_url, HTTP_HOST="localhost")

        check(
            "TC11_INDEPENDENT_SCRAP",
            response.status_code == 201
            and JobScrap.objects.filter(
                user_id__in=[user1.pk, user2.pk],
                job_posting=posting,
            ).count()
            == 2,
        )

        # TC12. 본인 스크랩 해제
        response = client1.delete(scrap_url, HTTP_HOST="localhost")

        check(
            "TC12_DELETE",
            response.status_code == 200
            and not JobScrap.objects.filter(
                user=user1,
                job_posting=posting,
            ).exists()
            and JobScrap.objects.filter(
                user=user2,
                job_posting=posting,
            ).exists(),
        )

        # TC13. 중복 해제
        response = client1.delete(scrap_url, HTTP_HOST="localhost")

        check(
            "TC13_DUPLICATE_DELETE",
            response.status_code == 200
            and not JobScrap.objects.filter(
                user=user1,
                job_posting=posting,
            ).exists(),
        )

        # TC14. 존재하지 않는 공고
        response = client1.post(
            "/api/v1/jobs/999999999/scrap/",
            HTTP_HOST="localhost",
        )

        check(
            "TC14_NOT_FOUND",
            response.status_code == 404,
        )

        # TC15. 미인증 접근
        anonymous = APIClient()

        response = anonymous.post(scrap_url, HTTP_HOST="localhost")

        check(
            "TC15_UNAUTHENTICATED",
            response.status_code == 401,
        )

        # 검증 중 발생한 데이터 변경을 복구한다.
        transaction.set_rollback(True)

    print("TEST_DATA_ROLLBACK_COMPLETED")
    print(f"RESULT: {passed}/15 PASS")


verify_scrap_api()
