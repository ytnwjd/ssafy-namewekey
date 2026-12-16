"""기업을 추가하는 함수."""

from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.db.models.expressions import RawSQL

from apps.common.banned_words import check_banned_words
from apps.common.exceptions import BusinessError
from apps.companies.models import Company, make_name_key
from apps.companies.serializers import CompanyCandidateSerializer
from apps.wiki.services import create_company_wiki

DUPLICATED = "COMPANY_DUPLICATED"

# 기업 이름 · 별칭 검사를 한 번에 하나씩 하게 하는 PostgreSQL advisory lock 번호.
# 별칭 겹침은 DB unique로 막을 수 없어서, 검사부터 저장까지를 이 잠금 안에서 한다
COMPANY_NAME_LOCK = 7_420_001

# name_key와 같은 규칙(공백 제거 · 소문자)으로 별칭을 비교한다
_ALIAS_KEY_MATCH = (
    "EXISTS (SELECT 1 FROM unnest(company.aliases) AS alias "
    "WHERE lower(regexp_replace(alias, '\\s+', '', 'g')) = ANY(%s))"
)


def find_duplicates(name, aliases):
    """이름 · 별칭 중 하나라도 기존 기업의 이름 · 별칭과 같은(공백 · 대소문자 무시) 기업."""
    keys = list({make_name_key(value) for value in (name, *aliases)} - {""})
    has_alias = RawSQL(_ALIAS_KEY_MATCH, [keys])

    return (
        Company.objects.alias(has_alias=has_alias)
        .filter(Q(name_key__in=keys) | Q(has_alias=True))
        .order_by("id")
    )


def raise_duplicated(duplicates):
    """409 COMPANY_DUPLICATED. 숨긴 기업은 이름이 겹쳐도 후보로 보여 주지 않는다."""
    candidates = [company for company in duplicates if not company.is_hidden]

    raise BusinessError(
        DUPLICATED,
        "이미 있는 기업이에요. 아래 기업 위키를 써 주세요."
        if candidates
        else "추가할 수 없는 기업 이름이에요.",
        409,
        details={"candidates": CompanyCandidateSerializer(candidates, many=True).data},
    )


def lock_company_names():
    """기업 이름 · 별칭 잠금. 트랜잭션이 끝날 때 풀린다 (트랜잭션 안에서 부른다).

    기업 추가와 시드 동기화(sync_companies)가 같이 쓴다. 기업 추가는 드물어서 하나씩 해도 된다.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [COMPANY_NAME_LOCK])


@transaction.atomic
def create_company(user, data):
    """기업을 추가하고 기업 위키를 만든다. 승인 절차 없이 바로 공개한다.

    - 이름 · 별칭이 기존 기업과 겹치면 409 COMPANY_DUPLICATED (details.candidates).
    - 동시에 들어온 요청은 잠금으로 줄을 세운다. 뒤 요청은 앞 요청이 저장한 기업을 보고 409가 된다.
    - 위키 생성 실패는 기업 중복이 아니므로 409로 바꾸지 않는다 (기업 저장도 함께 되돌린다).
    """
    check_banned_words(data["name"], *data["aliases"], data["industry"])
    lock_company_names()

    duplicates = list(find_duplicates(data["name"], data["aliases"]))
    if duplicates:
        raise_duplicated(duplicates)

    try:
        with transaction.atomic():
            company = Company.objects.create(created_by=user, **data)
    except IntegrityError:
        # 잠금 밖에서 바뀐 경우(관리자 화면 등)에도 이름 unique에 걸리면 같은 409로 알린다
        raise_duplicated(list(find_duplicates(data["name"], data["aliases"])))

    create_company_wiki(company, user)
    return company
