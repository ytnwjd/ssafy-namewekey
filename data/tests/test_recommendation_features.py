import math
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from recommendation.features import (
    EXCLUDE_REASONS,
    MIN_SCORE,
    WEIGHTS,
    Article,
    ScoreBreakdown,
    is_excluded,
    jaccard,
    normalize_title,
    rank_key,
    score,
)

AS_OF = datetime(2026, 12, 4, tzinfo=timezone.utc)
KAKAO, NAVER = 11, 22


def at(month, day, hour=9):
    """2026년 UTC 시각."""
    return datetime(2026, month, day, hour, tzinfo=timezone.utc)


def article(
    id,
    title,
    published_at,
    companies=(),
    skills=(),
    keywords=(),
    category="기술",
    collected_at=None,
):
    """테스트 기사. 수집 시각을 따로 주지 않으면 발행 10분 뒤."""
    return Article(
        id=id,
        title=title,
        summary="",
        category=category,
        keywords=tuple(keywords),
        published_at=published_at,
        collected_at=collected_at or published_at + timedelta(minutes=10),
        company_ids=frozenset(companies),
        skill_slugs=frozenset(skills),
    )


def cosine(left, right):
    """fixture 임베딩(앞 3칸)의 코사인 유사도. SQL의 1 - (a <=> b)와 같은 값."""
    dot = sum(a * b for a, b in zip(left, right, strict=True))

    return dot / math.hypot(*left) / math.hypot(*right)


# 노션 9회차 관통 "테스트용 기사 데이터"와 같은 10개. (기사, 앞 3칸 임베딩)
FIXTURE = {
    1: (
        article(
            1,
            "카카오, Kafka로 실시간 데이터 플랫폼 공개",
            at(12, 3),
            [KAKAO],
            ["kafka"],
            ["카카오", "kafka", "데이터 플랫폼"],
        ),
        (1, 0, 0),
    ),
    2: (
        article(
            2,
            "카카오, Kafka 도입해 채팅 서버 개편",
            at(12, 2),
            [KAKAO],
            ["kafka"],
            ["카카오", "kafka", "채팅"],
        ),
        (0.95, 0.31, 0),
    ),
    3: (
        article(
            3,
            "네이버, Kafka 기반 로그 수집 시스템 전환",
            at(12, 1),
            [NAVER],
            ["kafka"],
            ["네이버", "kafka"],
        ),
        (0.8, 0.6, 0),
    ),
    4: (
        article(
            4,
            "카카오 3분기 실적 발표",
            at(11, 30),
            [KAKAO],
            [],
            ["카카오", "실적"],
            category="경제",
        ),
        (0.5, 0.866, 0),
    ),
    5: (
        article(
            5,
            "카카오, Kafka로 실시간 데이터 플랫폼 공개!",
            at(12, 3, 10),
            [KAKAO],
            ["kafka"],
            ["카카오", "kafka"],
        ),
        (1, 0, 0),
    ),
    6: (
        article(
            6, "카카오, Kafka 플랫폼 2차 공개", at(12, 5), [KAKAO], ["kafka"], ["카카오", "kafka"]
        ),
        (0.9, 0.436, 0),
    ),
    8: (
        article(8, "주말 전국 눈 소식", at(12, 2), [], [], ["날씨"], category="기타"),
        (0.1, 0, 0.995),
    ),
    9: (
        article(
            9,
            "Kafka와 Flink로 만드는 스트리밍 파이프라인",
            at(10, 5),
            [],
            ["kafka", "flink"],
            ["kafka", "flink"],
        ),
        (0.75, 0.661, 0),
    ),
    10: (
        article(
            10,
            "카카오, Kafka 운영 사례 공유",
            at(12, 3, 20),
            [KAKAO],
            ["kafka"],
            ["카카오", "kafka"],
            collected_at=at(12, 4, 1),
        ),
        (0.9, 0.436, 0),
    ),
}


def recommend(base_id, candidate_ids, top_n=5):
    """recommender가 할 일을 흉내 낸다: 점수 → 제외 → 정렬 → 상위 N."""
    base, base_vector = FIXTURE[base_id]
    kept, excluded = [], {}

    for candidate_id in candidate_ids:
        candidate, vector = FIXTURE[candidate_id]
        breakdown = score(base, candidate, AS_OF, cosine(base_vector, vector))
        reason = is_excluded(base, candidate, breakdown, AS_OF)

        if reason:
            excluded[reason] = excluded.get(reason, 0) + 1
        else:
            kept.append((candidate, breakdown))

    kept.sort(key=lambda pair: rank_key(*pair))

    return [(candidate.id, breakdown.total) for candidate, breakdown in kept[:top_n]], excluded


def breakdown(total, semantic=0.5):
    """동점 비교용 점수. 정렬에 쓰는 두 값만 의미가 있다."""
    return ScoreBreakdown(semantic, 0, 0, 0, 0, 0, 0, 0, total)


class ContractTests(unittest.TestCase):
    def test_weights_sum_to_one_and_match_breakdown_fields(self):
        fields = set(ScoreBreakdown.__dataclass_fields__) - {"total"}

        self.assertAlmostEqual(sum(WEIGHTS.values()), 1.0)
        self.assertEqual(set(WEIGHTS), fields)

    def test_exclude_reasons_order(self):
        self.assertEqual(
            EXCLUDE_REASONS, ("self", "future", "same_title", "low_similarity", "low_score")
        )


class FixtureTests(unittest.TestCase):
    def test_base_article_ranking(self):
        # SQL이 미래 기사(6 · 10) · 임베딩 없는 기사(7) · 기준 자신을 이미 뺀 후보
        results, excluded = recommend(1, [2, 3, 4, 5, 8, 9])

        self.assertEqual(results, [(2, 0.8762), (3, 0.6302), (4, 0.4638), (9, 0.4181)])
        self.assertEqual(excluded, {"same_title": 1, "low_similarity": 1})

    def test_low_similarity_everywhere_is_empty(self):
        results, excluded = recommend(8, [1, 2, 3, 4, 5, 6, 9])

        self.assertEqual(results, [])
        self.assertEqual(excluded, {"low_similarity": 6, "future": 1})

    def test_safety_net_catches_self_and_future(self):
        results, excluded = recommend(1, [1, 6, 10])

        self.assertEqual(results, [])
        self.assertEqual(excluded, {"self": 1, "future": 2})

    def test_items_for_same_company_and_skill(self):
        base, base_vector = FIXTURE[1]
        candidate, vector = FIXTURE[2]

        result = score(base, candidate, AS_OF, cosine(base_vector, vector))

        self.assertEqual(result.company, 1.0)
        self.assertEqual(result.skill, 1.0)
        self.assertEqual(result.keyword, 0.5)
        self.assertEqual(result.category, 1.0)


class ScoreTests(unittest.TestCase):
    def test_similarity_is_clamped(self):
        base, candidate = FIXTURE[1][0], FIXTURE[2][0]

        self.assertEqual(score(base, candidate, AS_OF, 1.2).semantic, 1.0)
        self.assertEqual(score(base, candidate, AS_OF, -0.1).semantic, 0.0)

    def test_other_category_does_not_match(self):
        weather = FIXTURE[8][0]

        self.assertEqual(score(weather, weather, AS_OF, 1.0).category, 0.0)

    def test_future_candidate_has_full_recency(self):
        base, future = FIXTURE[1][0], FIXTURE[6][0]

        self.assertEqual(score(base, future, AS_OF, 0.9).recency, 1.0)

    def test_naive_as_of_is_rejected(self):
        base, candidate = FIXTURE[1][0], FIXTURE[2][0]

        with self.assertRaises(ValueError):
            score(base, candidate, AS_OF.replace(tzinfo=None), 0.9)

    def test_jaccard_of_empty_sets_is_zero(self):
        self.assertEqual(jaccard(set(), set()), 0.0)


class ExcludeTests(unittest.TestCase):
    def test_same_title_ignores_spaces_and_punctuation(self):
        self.assertEqual(normalize_title(" Kafka, 공개! "), normalize_title("kafka공개"))

    def test_empty_titles_are_not_same_title(self):
        base = replace(FIXTURE[1][0], title="!!!")
        candidate = replace(FIXTURE[2][0], title="???")

        reason = is_excluded(base, candidate, breakdown(0.9, 0.9), AS_OF)

        self.assertIsNone(reason)

    def test_low_score(self):
        base, candidate = FIXTURE[1][0], FIXTURE[2][0]

        reason = is_excluded(base, candidate, breakdown(MIN_SCORE - 0.0001, 0.9), AS_OF)

        self.assertEqual(reason, "low_score")

    def test_first_reason_wins(self):
        base = FIXTURE[1][0]
        future_same_title = replace(FIXTURE[6][0], title=base.title)

        reason = is_excluded(base, future_same_title, breakdown(0.0, 0.0), AS_OF)

        self.assertEqual(reason, "future")


class RankTests(unittest.TestCase):
    def test_tie_breaks(self):
        old, new = FIXTURE[3][0], FIXTURE[2][0]
        pairs = [
            (replace(old, id=7), breakdown(0.6)),  # 발행 시각 · 점수가 같으면 ID 작은 쪽
            (old, breakdown(0.6)),
            (new, breakdown(0.6)),  # 점수 같으면 최신 발행
            (old, breakdown(0.6, semantic=0.9)),  # 종합 같으면 의미 유사도
            (old, breakdown(0.7)),  # 종합 점수가 먼저
        ]

        ordered = sorted(pairs, key=lambda pair: rank_key(*pair))

        self.assertEqual(
            [(candidate.id, result.total, result.semantic) for candidate, result in ordered],
            [(3, 0.7, 0.5), (3, 0.6, 0.9), (2, 0.6, 0.5), (3, 0.6, 0.5), (7, 0.6, 0.5)],
        )
