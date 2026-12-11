"""격리 DB에 채용 공고 매칭 검증용 사용자를 생성한다."""

from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.models import Classroom, User
from apps.profiles.models import (
    JobRole,
    Skill,
    UserDesiredRole,
    UserSkill,
)


TEST_USERS = [
    {
        "name": "TEST_USER_01",
        "email": "match01@example.invalid",
        "roles": ["data"],
        "skills": {
            "python": 2,
            "kafka": 2,
            "spark": 2,
        },
    },
    {
        "name": "TEST_USER_02",
        "email": "match02@example.invalid",
        "roles": ["backend"],
        "skills": {
            "java": 2,
            "spring": 1,
            "spring-boot": 1,
        },
    },
    {
        "name": "TEST_USER_03",
        "email": "match03@example.invalid",
        "roles": ["data"],
        "skills": {
            "python": 2,
            "kafka": 1,
        },
    },
    {
        "name": "TEST_USER_04",
        "email": "match04@example.invalid",
        "roles": ["frontend"],
        "skills": {},
    },
    {
        "name": "TEST_USER_05",
        "email": "match05@example.invalid",
        "roles": [],
        "skills": {},
    },
]


def validate_database():

    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database()")
        database_name = cursor.fetchone()[0]

    if database_name != "wekey_verify":
        raise RuntimeError(
            "Only verification database is allowed"
        )

    if connection.settings_dict["HOST"] != "wekey-sprint-service-pg":
        raise RuntimeError(
            "Only verification PostgreSQL host is allowed"
        )


@transaction.atomic
def seed_users():

    validate_database()

    # 1. 테스트 반 생성
    classroom, _ = Classroom.objects.get_or_create(
        name="MATCH_TEST_CLASS",
        defaults={
            "cohort": 99,
            "region": "테스트",
            "class_number": 1,
            "is_active": True,
        },
    )

    # 2. 테스트 사용자 생성
    for data in TEST_USERS:

        user, created = User.objects.get_or_create(
            email=data["email"],
            defaults={
                "name": data["name"],
                "classroom": classroom,
                "role": User.Role.MEMBER,
                "status": User.Status.APPROVED,
                "terms_agreed_at": timezone.now(),
            },
        )

        if user.classroom_id != classroom.id:
            raise RuntimeError(
                "Unexpected existing user"
            )

        # 로그인 불가능한 테스트 계정
        user.set_unusable_password()
        user.save(update_fields=["password"])

        # 3. 보유 스킬 동기화
        UserSkill.objects.filter(
            user=user,
        ).exclude(
            skill__slug__in=data["skills"].keys(),
        ).delete()

        for slug, level in data["skills"].items():

            skill = Skill.objects.get(slug=slug)

            UserSkill.objects.update_or_create(
                user=user,
                skill=skill,
                defaults={
                    "level": level,
                },
            )

        # 4. 희망 직군 동기화
        UserDesiredRole.objects.filter(
            user=user,
        ).exclude(
            job_role__slug__in=data["roles"],
        ).delete()

        for priority, slug in enumerate(
            data["roles"],
            start=1,
        ):

            job_role = JobRole.objects.get(
                slug=slug,
            )

            UserDesiredRole.objects.update_or_create(
                user=user,
                job_role=job_role,
                defaults={
                    "priority": priority,
                },
            )

        action = "CREATED" if created else "UPDATED"

        print(
            f"{action}: {user.name}, "
            f"user_id={user.id}"
        )


seed_users()

print("MATCH_USER_SEED_SUCCESS")