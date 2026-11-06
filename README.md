# 나만의 자소설닷컴 — 기업 뉴스 수집기 (de-pjt)

> SSAFY 관통 프로젝트 6회차. 관심 기업의 기업 뉴스를 주기적으로 수집·정제해 PostgreSQL에 저장한다.
> 다음 회차에서 Kafka Producer / Flink 연동으로 확장될 예정이라 수집(collector)과 저장(storage)을 분리된 모듈로 구성한다.

## 활용 목적

TODO

## 수집원 · 주기

TODO: 수집원 목록(네이버 뉴스 검색 API, RSS 등), 기본 수집 주기(COLLECT_INTERVAL_SECONDS)

## 디렉터리 구조

```
/
├── docker-compose.yml
├── .env.example
├── requirements.txt
├── config/
│   └── companies.yaml
├── common/
│   ├── models.py
│   ├── config.py
│   └── logging_setup.py
├── collector/
│   ├── sources/
│   ├── clean.py
│   ├── company_matcher.py
│   └── collect.py
├── storage/
│   ├── db.py
│   └── repository.py
├── postgres/
│   └── init.sql
├── scripts/
│   └── verify.sql
├── main.py
├── tests/
└── docs/
    └── verification.md
```

## 테이블 정의

TODO: `postgres/init.sql` 요약 + ERD


## 설정 (.env)

TODO: `.env.example` 항목별 설명

## 설치 · 실행

TODO

```bash
docker compose up -d
pip install -r requirements.txt
python -m collector.collect --source naver_news --dry-run
python main.py --once
```

## 시간대 · 누락 값 처리 기준

- DB에는 `timestamptz`(UTC)로 저장한다.
- 원본 날짜에 시간대 정보가 없으면 KST(Asia/Seoul)로 간주한다.
- 화면/조회 표시는 KST로 변환한다.
- `published_at`이 없으면 `collected_at`으로 대체한다.
- `summary`, `publisher`가 없으면 `NULL`로 저장한다.


## 중복 · 변경 처리 정책 (F604)

TODO: `url` 정규화 기준, `content_hash` 기반 갱신 조건, 여러 수집원에서 같은 URL이 들어올 때 처리 방식


## 오류 처리 정책 (F605)

TODO: 수집/저장 각각의 재시도·건너뛰기 정책, `collect_log` 기록 방식


## 검증 방법과 결과

TODO: `docs/verification.md` 요약 (통합 단계에서 작성)
