# 8회차 공동 통합 검증 기록 초안

## 기준과 환경

- 검증 대상: `feature/data-news-daily-integration`의 통합 Working Tree. HEAD `2effb5c6113028e740ef1604a77a691fed2afc8a`; 로컬 `origin/develop` `ebd243a66ee9016bd0d1eeca4596b358fd93d421`보다 5개 커밋 뒤다. 컨테이너는 호스트 Working Tree를 마운트했으므로 HEAD 단독 검증은 아니다.
- 격리 Compose project `wekey-batch-integration`; Airflow 2.10.5 `localhost:18280`, Spark UI 3.5.4 `localhost:18282/18283`, PostgreSQL 16.16 서비스 `wekey-batch-integration-postgres-fixture-1`, DB `batch_fixture`, DAG `news_stat_daily`.
- 별도 DB·메타데이터·리포트 볼륨만 사용했다. 운영 DB/스트리밍 DB에 쓰거나 기존 Volume을 삭제·초기화하지 않았다.
- 003 Migration은 격리 DB에 적용·재적용했다. 카탈로그에서 BIGSERIAL PK, stat_date DATE, nullable company_id FK, article_count INTEGER, JSONB 결과 3열, computed_at TIMESTAMPTZ, UNIQUE NULLS NOT DISTINCT, `(company_id, stat_date)` 인덱스를 확인했다. 기존 실행 로그: `%TEMP%\wekey-integration-ddl.log`.

## 실행 명령 및 결과

```bash
docker exec wekey-batch-integration-airflow-scheduler-1 python /opt/news-batch/tests/verify_news_daily.py
docker exec -e NEWS_BATCH_INTEGRATION_VERIFY=1 wekey-batch-integration-airflow-scheduler-1 python /opt/news-batch/tests/verify_pdf_integration.py
```

브랜치 이동 뒤 회귀 스위트 5/5 통과(13.876초), 통합 시나리오 스크립트 exit 0, 상세 I10 재실행 통과했다. 최신 콘솔 출력은 별도 파일로 저장하지 않았다. Airflow 메타 DB Run/Task 상태와 격리 DB/PDF를 확인했다. 기존 `%TEMP%\wekey-integration-*` 로그는 이전 실행 결과로 구분한다.

## F805 — 10개 공동 검증

| ID | 검증 시나리오 | 실제 결과 |
|---|---|---|
| I01 | 정상 입력 → DAG → Spark → DB → PDF | `pdf-integration-d0fa9d625c` Success. 5건 입력, 합계 5, 기업 11=2·22=1, 3행 및 PDF 생성. |
| I02 | 빈 입력 → DB → PDF | `pdf-integration-38c64bcc53` Success. 합계 NULL 행 1개·0건, 카테고리 7개 0, 키워드·스킬 빈 배열 및 PDF 생성. |
| I03 | 접속 실패 및 Retry | `pdf-integration-a31af61e35`: DB role 접속 차단 후 `check_input` try 3에서 failed, 후속 task upstream_failed. LOGIN 원복 및 결과 보존. |
| I04 | 저장 실패 및 Rollback | `pdf-integration-479e0dc069`: `aggregate_and_save` 3회 실패 후 failed, 기존 결과/`computed_at` 보존. 회귀 스위트에서 DELETE 후 첫 INSERT 및 중간 INSERT 강제 실패도 Rollback. |
| I05 | 동일 날짜 재실행 | `pdf-integration-7e478902e0` Success, 집계 값 동일. 사용자가 직접 본 결과 해시 `e97056f9ad4ecfc6a7799374f72bbf99`, 행 3개 유지 및 ID/`computed_at` 갱신, PDF 재생성. |
| I06 | DB·PDF 수치 대조 | 2026-11-26 전체 5, 기업 2/1, 카테고리 합 5, Beta/gamma 2·alpha 1, python 2·나머지 6개 slug 각 1을 대조. PDF `/opt/airflow/reports/daily_report_20261126.pdf`. |
| I07 | PDF 실패 시 DB 유지 | `pdf-integration-10b3061bf0`: report try 3 실패, 선행 Task 각 1회, DB snapshot 및 ID/`computed_at` 불변. |
| I08 | PDF 실패 시 기존 파일 보존 | PDF SHA-256 실패 전후 `e8dcf2d1fe4ed65abadcb41d4feed3c8139cfdca42fd9c13143a33643167dcbc` 동일, fault 임시 디렉터리 정리. |
| I09 | PDF 단독 Retry | `pdf-integration-bbde6f5e3a`: report try 2 Success, 입력/집계 Task 재실행 없음, DB 불변. |
| I10 | 지연 데이터 수동 재실행 | 상세 Run `pdf-integration-052d3c8a62`: 전체 5→6, Acme 2, ExampleCo 1→2, 채용 1→2, Beta 2→3, python 2→3. 복구 Run `pdf-integration-47e33da1a8` 뒤 기준 집계와 11/24 결과 보존. |

정상·빈 PDF는 named volume `batch-reports`의 `/opt/airflow/reports/daily_report_20261126.pdf`, `/opt/airflow/reports/daily_report_20261124.pdf`에 생성됐다. PDF Retry는 격리 메타 DB의 retry 시각을 앞당겨 재시도시켰으므로 실제 5분 대기 시험이 아니다.

## Fixture 및 장애 설정 원복

- 상세 I10에서 추가한 기사·기업 연결을 제거하고 기준일을 재실행해 원래 통계를 복구했다. 별도 날짜(11/24) 결과도 동일함을 확인했다.
- 장애 주입 `integration_reject` 제약 제거, `batch_fixture` role LOGIN 복구를 확인했다.
- 테스트 뒤 DB에는 Fixture 기사 7건, 연결 4건, 11/24 합계 행 1개, 11/26 결과 3행이 남았다.
- 운영/기존 Compose 프로젝트 및 Volume은 중지·삭제하지 않았다.

## F801·F803·F804 요약

`verify_news_daily.py`의 5개 테스트에서 DAG import·설정·Timeout·활성 실행 제한, CLI와 날짜 경계, 수집 시각·NFC/casefold 키워드 처리, 스킬 매칭, 빈/오류 설정, Top10·파티션 재현성, 빈 입력, 날짜별 Advisory Lock 및 동시 저장, 실패 Rollback이 통과했다. Fixture 입력은 5건, 연결 쌍 3, 기업 2, 결과 3행이다. Advisory Lock namespace 801804의 두 번째 key는 날짜 ordinal이다.

## 별도 제한

- 실제 운영 뉴스 DB 접속과 실제 서비스 네트워크 연결은 설정/네트워크 부재로 BLOCKED.
- 현재 통합 브랜치 HEAD에는 F806 기간 비교/GMS 후속 변경이 없다. 로컬 develop은 5개 커밋 앞서 관련 변경이 있으나 F806 pytest는 이번에 NOT RUN, GMS 해설 실제 호출도 BLOCKED.
- 운영 DAG의 Retry delay 5분 설정은 확인했지만 실시간 5분 대기 검증은 수행하지 않았다.
- F805 실행의 최신 콘솔 출력은 별도 로그 파일로 저장되지 않았다. 기존 공동 문서 `data/docs/verification.md`는 수정하지 않았다.
- 현재 Working Tree에 `data/.env.example` 삭제 상태가 보인다. 제출 대상에서 제외하고, 변경 원인을 확인한 뒤 팀과 별도 조정해야 한다.

## `data/docs/verification.md` 반영 제안

공동 검증 절에는 위 실행 명령과 10개 시나리오 요약, Migration 카탈로그 검증, Fixture 원복, 로그 미저장 사실 및 운영 DB/GMS/실시간 Retry 제한을 반영한다. ID별 결과는 `data/tests/batch/acceptance-results.md`로 연결한다. 이 파일은 제안 초안이며 공동 문서는 수정하지 않았다.
