"""PostgreSQL에서 공개 스킬 검색 결과를 선택한다."""

from django.db import connection
from django.db.models import BooleanField, Case, F, Func, Q, Value, When

from apps.profiles.models import Skill


class AliasMatches(Func):
    """배열을 펼쳐 패턴과 일치하는 별칭이 있는지 검사한다."""

    template = (
        "EXISTS (SELECT 1 FROM unnest(%(expressions)s) AS skill_alias(value) "
        "WHERE skill_alias.value ILIKE %(pattern)s)"
    )
    output_field = BooleanField()

    def __init__(self, pattern):
        super().__init__(F("aliases"), Value(pattern))

    def as_sql(self, compiler, connection, **extra_context):
        aliases, pattern = self.get_source_expressions()
        aliases_sql, aliases_params = compiler.compile(aliases)
        pattern_sql, pattern_params = compiler.compile(pattern)
        sql = self.template % {"expressions": aliases_sql, "pattern": pattern_sql}
        return sql, (*aliases_params, *pattern_params)


def search_skills(query, limit):
    """공개 스킬을 순위, 이름, ID 순서로 정렬해 최대 limit개 반환한다."""

    if not query:
        return Skill.objects.none()

    literal = connection.ops.prep_for_like_query(query)
    rank = Case(
        When(Q(name__iexact=query) | Q(slug__iexact=query), then=Value(1)),
        When(AliasMatches(literal), then=Value(2)),
        When(Q(name__istartswith=query) | Q(slug__istartswith=query), then=Value(3)),
        When(AliasMatches(f"{literal}%"), then=Value(4)),
        When(Q(name__icontains=query) | Q(slug__icontains=query), then=Value(5)),
        When(AliasMatches(f"%{literal}%"), then=Value(6)),
    )
    return (
        Skill.objects.exclude(category=Skill.Category.CONCEPT)
        .alias(search_rank=rank)
        .filter(search_rank__isnull=False)
        .order_by("search_rank", "name", "id")
        .only("id", "slug", "name", "category", "roles")[:limit]
    )
