"""consumer/enrich.py 테스트. 실제 수집 기사 제목과 비슷한 문장으로 확인한다."""

import pytest

from consumer import enrich as enrich_module
from consumer.enrich import DEFAULT_CATEGORY, EnrichResult, enrich, is_excluded, load_rules


@pytest.mark.parametrize(
    ("title", "summary", "expected"),
    [
        ("삼성전자, 3분기 영업이익 10조 돌파…반도체 회복", "삼성전자가 3분기 실적을 발표했다.", "실적"),
        ("카카오, 하반기 신입 공채 실시…개발자 100명 채용", None, "채용"),
        ("공정위, 쿠팡에 과징금 1600억 부과", "공정거래위원회가 위반 행위를 제재했다.", "규제·소송"),
        ("네이버, AI 스타트업 인수", None, "투자·M&A"),
        ("엔씨소프트, 신임 대표이사에 박병무 선임", None, "인사·조직"),
        ("현대차, 쏘카와 맞손…자율주행 서비스 상용화 속도", None, "신사업·기술"),
        ("히딩크 와인도 편의점에서…할인 행사", None, DEFAULT_CATEGORY),
    ],
)
def test_category(title, summary, expected):
    assert enrich(title, summary, []).category == expected


def test_title_weighs_more_than_summary():
    # 제목의 채용 1개(×2=2점) > 요약의 실적 1개(1점)
    result = enrich("토스, 대규모 채용 나선다", "지난달 실적 발표 이후", [])
    assert result.category == "채용"


def test_tie_goes_to_earlier_category_in_yaml():
    # 인수(투자·M&A) 1개 vs AI(신사업·기술) 1개 → yaml에서 앞에 있는 투자·M&A
    assert enrich("네이버, AI 기업 인수", None, []).category == "투자·M&A"


def test_english_keyword_matches_whole_word_only():
    assert enrich("MAIL 서비스 점검 안내", None, []).category == DEFAULT_CATEGORY
    assert enrich("카카오, 새 AI 모델 공개", None, []).category == "신사업·기술"


def test_keywords_start_with_companies_then_category_keywords():
    result = enrich("삼성전자, 3분기 영업이익 10조 돌파", None, ["삼성전자"])
    assert result.keywords[0] == "삼성전자"
    assert "영업이익" in result.keywords
    assert len(result.keywords) <= load_rules().max_keywords


def test_keywords_are_unique_and_particles_removed():
    result = enrich("네이버, 네이버페이와 협업…편의점에서 할인", None, ["네이버", "네이버"])
    assert result.keywords.count("네이버") == 1
    assert "네이버페이" in result.keywords
    assert "편의점" in result.keywords


def test_stopwords_and_numbers_are_not_keywords():
    result = enrich("[단독] 카카오 2026 채용 관련 소식", None, [])
    assert "단독" not in result.keywords
    assert "관련" not in result.keywords
    assert "2026" not in result.keywords


@pytest.mark.parametrize(("title", "summary", "companies"), [("", None, None), (None, None, []), ("   ", "", [])])
def test_empty_input_gives_defaults(title, summary, companies):
    assert enrich(title, summary, companies) == EnrichResult(DEFAULT_CATEGORY, [])


def test_broken_rules_file_falls_back_to_defaults(tmp_path):
    broken = tmp_path / "categories.yaml"
    broken.write_text("categories: []\n", encoding="utf-8")
    assert enrich("카카오 신입 채용", None, ["카카오"], rules_path=broken) == EnrichResult()


def test_unexpected_error_falls_back_to_defaults(monkeypatch):
    def boom(*_args):
        raise RuntimeError("boom")

    monkeypatch.setattr(enrich_module, "_enrich", boom)
    assert enrich("카카오 신입 채용", None, ["카카오"]) == EnrichResult()


def test_project_rules_file_is_valid():
    rules = load_rules()
    names = [c.name for c in rules.categories]
    assert names == ["규제·소송", "투자·M&A", "실적", "채용", "인사·조직", "신사업·기술", "스포츠"]
    assert rules.exclude == {"스포츠"}
    assert rules.default == "기타"
    assert all(c.keywords for c in rules.categories)


# ── 스포츠 (exclude_categories) ─────────────────────────


@pytest.mark.parametrize(
    "title",
    [
        "김민규 22득점… 프로농구 한국가스공사, 1위 정관장 꺾고 5연승",
        "삼성, KT 꺾고 5연패 탈출…선두 정관장과 0.5경기 차",
        "홍현지, 합계 6언더파 282타로 골프존 차이나 오픈 우승",
        "2027 프로야구 개막일, 역대 가장 이른 3월 20일",
    ],
)
def test_sports_articles_are_classified_as_excluded_sports(title):
    category = enrich(title, None, ["KT"]).category

    assert category == "스포츠"
    assert is_excluded(category)


@pytest.mark.parametrize(
    "title",
    [
        "경기도, 용인 반도체 방류수 수질기준 강화",  # 경기 = 지역
        "건설경기 죽을 판인데…또다른 반도체 잭팟",  # 경기 = 경기(景氣)
        "던파 신규 시즌 '제국 전쟁' 공개",  # 게임 시즌
        "금융감독원, 카카오페이 제재 검토",  # 감독 = 금융감독
    ],
)
def test_words_shared_with_other_domains_are_not_sports(title):
    assert enrich(title, None).category != "스포츠"


def test_tie_between_sports_and_other_category_keeps_the_other():
    """스포츠는 목록 맨 뒤라 동점이면 다른 카테고리가 이긴다 (야구 게임 출시 기사는 버리지 않는다)."""
    assert enrich("넥슨 야구 게임 출시", None, ["넥슨"]).category == "신사업·기술"


def test_only_exclude_categories_are_excluded():
    assert not is_excluded("채용")
    assert not is_excluded(DEFAULT_CATEGORY)


def test_is_excluded_keeps_article_when_rules_cannot_be_loaded(tmp_path):
    assert is_excluded("스포츠", tmp_path / "missing.yaml") is False
