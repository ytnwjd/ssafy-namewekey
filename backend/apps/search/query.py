"""통합 검색: ES로 찾아 순위를 매기고, 보여 줄지는 DB 권한으로 다시 확인한다.

- 반 범위는 ES 쿼리에서 먼저 거른다 (위키: 내 반 개인 위키 + 기업 위키, 자료: 내 반 글, 공고: 전체).
  루트는 거르지 않는다.
- ES 결과의 id를 DB에서 다시 읽어 can_view_document · can_view_post로 확인한다.
  색인 반영이 늦어 숨긴 글이 ES에 남아 있어도 결과에서 빠진다 (그래서 count는 조금 클 수 있다).
- 하이라이트도 ES에 남은 옛 내용일 수 있다 (숨긴 섹션 · 고치기 전 본문).
  지금 DB 내용에 그대로 들어 있을 때만 쓰고, 아니면 지금 내용으로 미리보기를 만든다.
- 제목 · 미리보기는 HTML로 준다. 검색어는 <mark>로 감싸고 나머지는 이스케이프한다 (encoder=html).
- 시연 마스킹(DEMO_MASKING)이 켜져 있으면 동의하지 않은 사람의
  개인 위키 제목 · 자료 작성자 이름을 가린다. 이름으로 찾으면 가린 결과가
  누구인지 드러나서, 검색어가 그 사람 이름에 걸리는 개인 위키는 빼낸다
  (위키 멤버 검색과 같은 규칙). 결과만 빼면 건수로 있다는 게 드러나므로
  ES 쿼리에서 빼서 count · 페이지에도 같이 반영한다. 그래서 마스킹이 켜지면 원래 보이던
  문서도 count와 총 페이지 수에서 빠질 수 있는데, 시연 마스킹의 의도된 동작이다.
"""

import html

from django.utils.html import escape
from rest_framework import serializers

from apps.accounts.masking import is_masked, mask_name, masking_enabled
from apps.common.permissions import is_root
from apps.jobs.models import JobPosting
from apps.posts.models import Post
from apps.posts.permissions import can_view_post
from apps.search.client import SearchUnavailable, get_client
from apps.search.documents import KINDS, SPECS, wiki_body
from apps.wiki.models import WikiDocument
from apps.wiki.permissions import can_view_document

OVERVIEW_SIZE = 3  # 전체 탭에서 종류마다 보여 줄 개수
MAX_WINDOW = 10_000  # ES 기본 max_result_window
SNIPPET_LENGTH = 100

_datetime = serializers.DateTimeField()


def _date(value):
    return _datetime.to_representation(value) if value else None


def _filters(kind, user):
    """반 범위 필터. 볼 수 있는 문서가 하나도 없으면 None."""
    if is_root(user):
        return []
    if kind == "wiki":
        should = [{"term": {"doc_type": WikiDocument.DocType.COMPANY}}]
        if user.classroom_id is not None:
            should.append(
                {
                    "bool": {
                        "filter": [
                            {"term": {"doc_type": WikiDocument.DocType.PERSONAL}},
                            {"term": {"classroom_id": user.classroom_id}},
                        ]
                    }
                }
            )
        return [{"bool": {"should": should, "minimum_should_match": 1}}]
    if kind == "posts":
        if user.classroom_id is None:
            return None
        return [{"term": {"classroom_id": user.classroom_id}}]
    return []


def build_query(kind, user, keyword, exclude_ids=()):
    """ES bool 쿼리. 볼 수 있는 문서가 없으면 None.

    exclude_ids는 결과 · 건수에서 뺄 문서 id (must_not). 원래 볼 수 있던 문서여도 빠지므로
    count와 총 페이지 수가 줄어든다. 시연 마스킹에서 이름 검색으로 가린 사람이 드러나지 않게 하려는
    의도된 동작이다.
    """
    filters = _filters(kind, user)
    if filters is None:
        return None
    spec = SPECS[kind]
    query = {
        "bool": {
            "must": [
                {
                    "multi_match": {
                        "query": keyword,
                        "fields": list(spec.fields),
                        "type": "best_fields",
                        # 단어가 둘 이하면 모두, 셋 이상이면 75%가 맞아야 한다
                        "minimum_should_match": "2<75%",
                    }
                }
            ],
            # 제목에 검색어가 그대로 들어 있으면 위로
            "should": [{"match_phrase": {"title": {"query": keyword, "boost": 2}}}],
            "filter": filters,
        }
    }
    if exclude_ids:
        query["bool"]["must_not"] = [{"ids": {"values": [str(pk) for pk in exclude_ids]}}]
    return query


def build_highlight(kind):
    """제목은 통째로, 본문은 조각 하나만 하이라이트한다."""
    fields = {}
    for name in SPECS[kind].highlight_fields:
        if name == "title":
            fields[name] = {"number_of_fragments": 0}
        else:
            fields[name] = {"fragment_size": SNIPPET_LENGTH, "number_of_fragments": 1}
    return {
        "encoder": "html",
        "pre_tags": ["<mark>"],
        "post_tags": ["</mark>"],
        # 문서가 본문으로만 걸려도 제목 속 검색어를 표시한다
        "require_field_match": False,
        "fields": fields,
    }


def _squash(text):
    return " ".join(text.split())


def _html(highlight, name, current, fallback):
    """하이라이트가 지금 내용(current)에 그대로 있으면 그것을, 아니면 fallback을 이스케이프해서."""
    fragments = highlight.get(name)
    if not fragments:
        return escape(fallback)
    # 사전에 없는 외래어는 글자 단위로 잘려 <mark>가 글자마다 붙으므로 이어 붙인다
    fragment = fragments[0].replace("</mark><mark>", "")
    # encoder=html이라 원문의 <는 &lt;로 와서, 남은 태그는 우리가 붙인 <mark>뿐이다
    plain = html.unescape(fragment.replace("<mark>", "").replace("</mark>", ""))
    if _squash(plain) not in _squash(current):
        return escape(fallback)
    return fragment


def _preview(text):
    text = " ".join(text.split())
    return text[:SNIPPET_LENGTH] + ("…" if len(text) > SNIPPET_LENGTH else "")


def _load_visible(kind, user, ids):
    """DB에서 다시 읽어 볼 수 있는 것만 {pk: 행}."""
    if kind == "wiki":
        rows = (
            WikiDocument.objects.select_related("company", "owner")
            .prefetch_related("sections")
            .in_bulk(ids)
        )
        return {pk: row for pk, row in rows.items() if can_view_document(user, row)}
    if kind == "posts":
        rows = Post.objects.select_related("author").in_bulk(ids)
        return {pk: row for pk, row in rows.items() if can_view_post(user, row)}
    return JobPosting.objects.in_bulk(ids)


def _masked_owner(document):
    """시연 마스킹으로 주인을 가려야 하는 개인 위키인지."""
    return document.owner_id is not None and is_masked(document.owner)


def _names_owner(document, keyword):
    """검색어 중 한 단어라도 가린 주인의 이름에 들어 있는지 (이름으로 찾은 결과인지).

    ES는 대소문자를 가리지 않고 찾으므로 여기서도 casefold로 맞춰 비교한다.
    """
    name = (document.owner.name or "").casefold()
    return any(word in name for word in keyword.casefold().split())


def _hidden_by_name(keyword):
    """이름으로 찾았을 때 빼야 하는 개인 위키 id (가린 주인의 이름에 검색어가 걸리는 것).

    대상은 _masked_owner와 같은 기준(주인이 있고 시연에 동의하지 않음)이고, 이름 비교도
    결과에서 빼던 때와 같은 _names_owner(단어별 부분 문자열, casefold)를 쓴다.

    성능: 검색마다 미동의 주인의 위키를 쿼리 1번으로 읽어 파이썬에서 이름을 비교한다.
    위키 주인은 사용자당 하나(uq_wiki_document_owner)라 많아야 미동의 사용자 수만큼이고
    (지금은 반 인원 규모로 수십 건), 주인 이름 · 동의 여부만 읽는다.
    사용자가 크게 늘면 색인할 때 주인 이름 · 마스킹 여부를 필드로 넣어
    ES 쿼리에서 거르는 쪽으로 바꾼다.
    """
    if not masking_enabled() or not keyword.split():
        return []
    documents = (
        WikiDocument.objects.filter(owner__is_demo_consented=False)
        .select_related("owner")
        .only("owner__name", "owner__is_demo_consented")
    )
    return sorted(
        document.pk
        for document in documents
        if _masked_owner(document) and _names_owner(document, keyword)
    )


def _wiki_result(document, highlight):
    body = wiki_body(document)  # 지금 보이는 섹션만
    if _masked_owner(document):
        # 제목이 곧 주인 이름이라 하이라이트도 쓰지 않는다
        title_html = escape(mask_name(document.title))
    else:
        title_html = _html(highlight, "title", document.title, document.title)
    return {
        "id": document.pk,
        "doc_type": document.doc_type,
        "title_html": title_html,
        "snippet_html": _html(highlight, "body", body, _preview(body)),
        "owner_id": document.owner_id,
        "company_id": document.company_id,
        "updated_at": _date(document.updated_at),
    }


def _author_name(author):
    return mask_name(author.name) if is_masked(author) else author.name


def _post_result(post, highlight):
    return {
        "id": post.pk,
        "category": post.category,
        "title_html": _html(highlight, "title", post.title, post.title),
        "snippet_html": _html(highlight, "body", post.body, _preview(post.body)),
        "author_name": _author_name(post.author) if post.author_id else None,
        "published_at": _date(post.published_at),
    }


def _job_result(job, highlight):
    return {
        "id": job.pk,
        "company_name": job.company_name_raw,
        "title_html": _html(highlight, "title", job.title, job.title),
        "snippet_html": _html(highlight, "description", job.description, _preview(job.description)),
        "location": job.location,
        "deadline_at": _date(job.deadline_at),
        "is_always_open": job.is_always_open,
    }


RESULT_BUILDERS = {"wiki": _wiki_result, "posts": _post_result, "jobs": _job_result}


def search_kind(user, kind, keyword, page=1, page_size=OVERVIEW_SIZE):
    """한 종류에서 찾는다. {"count": ES가 찾은 수, "results": [...]}.

    ES가 꺼져 있거나 응답하지 않으면 SearchUnavailable.
    """
    # 이름으로 숨길 대상은 위키에만 있다. 개인 위키 제목이 곧 주인 이름이라 이름 검색에 걸리지만,
    # 자료 · 공고 색인(SPECS의 fields)에는 작성자 · 주인 이름 필드가 없어 이름으로 찾아지지 않는다
    # (자료 작성자 이름은 결과에서 가리기만 한다).
    # 다른 종류에 사람 이름 필드를 색인하면 여기도 같이 본다.
    exclude_ids = _hidden_by_name(keyword) if kind == "wiki" else ()
    query = build_query(kind, user, keyword, exclude_ids)
    start = (page - 1) * page_size
    if query is None or start + page_size > MAX_WINDOW:
        return {"count": 0, "results": []}

    from elastic_transport import TransportError
    from elasticsearch import ApiError

    try:
        response = get_client().search(
            index=SPECS[kind].alias,
            query=query,
            highlight=build_highlight(kind),
            from_=start,
            size=page_size,
            track_total_hits=True,
            source=False,
        )
    except (ApiError, TransportError) as exc:
        raise SearchUnavailable(str(exc)) from exc

    hits = response["hits"]["hits"]
    rows = _load_visible(kind, user, [int(hit["_id"]) for hit in hits])
    build = RESULT_BUILDERS[kind]
    results = [
        build(rows[int(hit["_id"])], hit.get("highlight", {}))
        for hit in hits
        if int(hit["_id"]) in rows
    ]
    return {"count": response["hits"]["total"]["value"], "results": results}


def search_all(user, keyword):
    """전체 탭: 종류마다 앞의 몇 개와 찾은 수."""
    return {kind: search_kind(user, kind, keyword) for kind in KINDS}
