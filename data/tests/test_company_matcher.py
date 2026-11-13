"""collector/company_matcher.py 테스트."""

from collector.company_matcher import load_companies, match_companies

SAMPLE_COMPANIES = [
    {"name": "네이버", "aliases": ["NAVER", "네이버클라우드"]},
    {"name": "카카오", "aliases": ["Kakao", "카카오톡"]},
    {"name": "토스", "aliases": ["비바리퍼블리카", "Toss"]},
]


class TestLoadCompanies:
    def test_loads_real_companies_yaml(self):
        companies = load_companies("config/companies.yaml")
        assert len(companies) > 0
        assert all("name" in c and "aliases" in c for c in companies)
        names = [c["name"] for c in companies]
        assert "네이버" in names
        assert "카카오" in names


class TestMatchCompanies:
    def test_matches_by_company_name_in_title(self):
        result = match_companies("네이버, 신규 AI 서비스 출시", "", SAMPLE_COMPANIES)
        assert result == ["네이버"]

    def test_matches_by_alias_in_summary(self):
        result = match_companies("단신", "NAVER가 클라우드 사업을 확장한다", SAMPLE_COMPANIES)
        assert result == ["네이버"]

    def test_matches_english_alias_case_insensitively(self):
        result = match_companies("Kakao expands AI", "", SAMPLE_COMPANIES)
        assert result == ["카카오"]

    def test_matches_multiple_companies_without_duplicates(self):
        result = match_companies("네이버와 카카오, AI 경쟁 본격화", "토스도 참전", SAMPLE_COMPANIES)
        assert result == ["네이버", "카카오", "토스"]

    def test_no_match_returns_empty_list(self):
        result = match_companies("삼성전자 반도체 실적", "", SAMPLE_COMPANIES)
        assert result == []

    def test_summary_none_does_not_crash(self):
        result = match_companies("네이버 뉴스", None, SAMPLE_COMPANIES)
        assert result == ["네이버"]

    def test_empty_companies_list_returns_empty(self):
        result = match_companies("네이버 뉴스", "", [])
        assert result == []
