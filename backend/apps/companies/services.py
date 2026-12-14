"""기업을 추가하는 함수."""

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.db.models.expressions import RawSQL

from apps.common.banned_words import check_banned_words
from apps.common.exceptions import BusinessError
from apps.companies.models import Company, make_name_key
from apps.companies.serializers import CompanyCandidateSerializer
from apps.wiki.services import create_company_wiki

DUPLICATED = "COMPANY_DUPLICATED"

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


def create_company(user, data):
    """기업을 추가하고 기업 위키를 만든다. 승인 절차 없이 바로 공개한다.

    이름 · 별칭이 기존 기업과 겹치면 409 COMPANY_DUPLICATED (details.candidates).
    """
    check_banned_words(data["name"], *data["aliases"], data["industry"])

    duplicates = list(find_duplicates(data["name"], data["aliases"]))
    if duplicates:
        raise_duplicated(duplicates)

    try:
        with transaction.atomic():
            company = Company.objects.create(created_by=user, **data)
            create_company_wiki(company, user)
    except IntegrityError:
        # 같은 이름을 거의 동시에 추가하면 검사는 둘 다 통과하고 저장에서 한쪽이 막힌다
        raise_duplicated(list(find_duplicates(data["name"], data["aliases"])))

    return company
