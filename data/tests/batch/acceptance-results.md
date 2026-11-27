# 8회차 배치 수용 기준 검증 결과

2026-11-27 · 격리 프로젝트 `wekey-batch-integration` · Airflow 2.10.5, Spark 3.5.4, PostgreSQL 16.16.

검증 대상은 `feature/data-news-daily-integration` 통합 Working Tree다. HEAD `2effb5c6113028e740ef1604a77a691fed2afc8a`; 직전 develop HEAD `ebd243a66ee9016bd0d1eeca4596b358fd93d421`보다 5개 커밋 뒤다. 테스트 컨테이너는 호스트 Working Tree를 마운트했다. 이 결과를 develop HEAD 자체의 검증으로 해석하지 않는다.

브랜치 이동 후 `verify_news_daily.py` 5개 테스트와 `verify_pdf_integration.py` 전체 시나리오를 재실행했다. 테스트 콘솔 출력은 별도 파일로 저장하지 않았다. Airflow 메타 DB, 격리 Fixture DB, 생성 PDF와 콘솔 실행 결과를 확인했다. `acceptance-criteria.md`의 ID와 항목명은 바꾸지 않았다.

| 범위 | PASS | FAIL | BLOCKED | NOT RUN | 합계 |
|---|---:|---:|---:|---:|---:|
| F801 — 실행 검증 | 13 | 0 | 0 | 0 | 13 |
| F803 — 집계 검증 | 32 | 0 | 0 | 0 | 32 |
| F804 — 저장 검증 | 15 | 0 | 0 | 0 | 15 |
| F805 — 통합 검증 | 10 | 0 | 0 | 0 | 10 |
| 전체 | 70 | 0 | 0 | 0 | 70 |

**별도 제한:** 운영 뉴스 DB와 운영 네트워크 검증 BLOCKED, F806 GMS 실제 호출 BLOCKED, F806 pytest NOT RUN, Retry 5분 실시간 대기 미수행, develop 병합 대기. 이 제한은 70개 격리 수용 기준 판정과 분리한다.

[수용 기준 원문](acceptance-criteria.md) · [회귀 테스트](verify_news_daily.py) · [F805 통합 테스트](verify_pdf_integration.py)

DAG Timeout은 운영 설정 3600초를 확인하고 Airflow scheduler 테스트에서만 1초를 적용해 예정·수동 Run의 timed_out 전이를 확인했다. DB/PDF 장애 테스트는 격리 메타 DB의 retry 시각을 앞당겨 Scheduler가 재시도하게 했다. 운영상 5분 Retry 대기 시간을 직접 측정한 시험은 아니다.

최신 회귀 명령은 아래와 같다. 두 실행의 출력은 파일로 저장되지 않았다.

```bash
docker exec wekey-batch-integration-airflow-scheduler-1 python /opt/news-batch/tests/verify_news_daily.py
docker exec -e NEWS_BATCH_INTEGRATION_VERIFY=1 wekey-batch-integration-airflow-scheduler-1 python /opt/news-batch/tests/verify_pdf_integration.py
```

## F801 — 실행 검증

| ID | 검증 항목 | 기대값 | 실제값 | 대응 테스트 | 증거 및 로그 | 상태 |
|---|---|---|---|---|---|---|
| A01 | DAG import | Airflow 2.10.5에서 import 성공 | import 오류 0건 | `test_dag_contract` | [이번 스위트][N] | PASS |
| A02 | 스케줄 및 KST Timezone | 매일 01:00 Asia/Seoul | cron 0 1 * * *, Asia/Seoul 확인 | `test_dag_contract` | [이번 스위트][N] | PASS |
| A03 | catchup=False | catchup 비활성화 | False 확인 | `test_dag_contract` | [이번 스위트][N] | PASS |
| A04 | max_active_runs=1 | 첫 실행만 활성, 두 번째 대기 | 실제 두 수동 요청에서 running,queued → failed,running. 두 실행 모두 DB 저장 성공, PDF 대기 상태 실패 | `test_scheduler_run_limit_and_timeout` + 겹치는 수동 요청 | [이번 스위트][N] · [이번 동시 실행][C] | PASS |
| A05 | DAG 60분 Timeout 설정 및 적용 범위 | 운영 3600초, 예정·수동 실행에 적용 | 3600초 확인. 스케줄러 시험에서 테스트용 1초 초과 시 양쪽 FAILED 및 timed_out | `test_dag_contract` + `test_scheduler_run_limit_and_timeout` | [이번 스위트][N] | PASS |
| A06 | 정상 스케줄 실행 날짜 계산 | 11월 27일 KST 01:00 실행은 11월 26일 처리 | 처리일 11월 26일, UTC 15:00–15:00 범위 | `test_dag_contract` + 예정 실행 | [이번 스위트][N] · [직전 예정 실행][Pscheduled] | PASS |
| A07 | 정상 수동 실행 | 명시한 stat_date로 Spark·DB 성공 | 11월 26일 수동 실행 DB 3행. 누락 또는 잘못된 수동 날짜는 DB 호출 전에 오류 | `test_dag_contract` + 수동 실행 | [이번 스위트][N] · [이번 지연·수동 실행][L] | PASS |
| A08 | Retry 및 지연 실행에서 처리 날짜 유지 | 실행·재시도 시각과 무관하게 같은 처리 기간 | 3회 retry의 stat_date·시작·끝 동일. 늦게 시작한 예정 실행도 11월 26일 처리 | 예정 실행 + 실제 재시도 | [직전 예정 실행][Pscheduled] · [직전 재시도][Pretry] | PASS |
| A09 | CLI 인자 누락 실패 | 필수 인자 각각 누락 시 종료 2 | run-date/start/end 각각 종료 2 | `test_cli_and_skill_file_errors` | [이번 스위트][N] | PASS |
| A10 | 잘못된 날짜 및 UTC 형식 실패 | 없는 날짜 및 Z 아닌 형식 거부 | 2월 30일, Z 없음, +00:00 모두 종료 2 | `test_cli_and_skill_file_errors` | [이번 스위트][N] | PASS |
| A11 | start/end 역전 실패 | 종료 2 | 시작·끝 교환 시 종료 2 | `test_cli_and_skill_file_errors` | [이번 스위트][N] | PASS |
| A12 | run-date와 조회 범위 불일치 실패 | DB 접속 전 종료 2 | 다른 종료 경계 종료 2. 실제 spark-submit에서도 동일 | `test_cli_and_skill_file_errors` + Spark CLI | [이번 스위트][N] · [직전 Spark CLI][Pcli] | PASS |
| A13 | DB 접속 실패 및 총 3회 시도 | OperationalError, 5분 간격으로 총 3회 | 신규 DB 접속 오류 재현. 직전 03:47:12/03:52:15/03:57:19 UTC에 3회 시도 후 failed | `test_connection_failure` + 실제 재시도 | [이번 스위트][N] · [직전 재시도][Pretry] | PASS |

## F803 — 집계 검증

| ID | 검증 항목 | 기대값 | 실제값 | 대응 테스트 | 증거 및 로그 | 상태 |
|---|---|---|---|---|---|---|
| S01 | 기존 정상 Fixture 회귀 테스트 | 입력 5건, 결과 3행 | 전체 5건, 기업 2·1건으로 기존 결과와 동일 | `test_spark_and_postgres` + 수동 실행 | [이번 스위트][N] · [이번 지연·수동 실행][L] | PASS |
| S02 | 시작 경계 포함 | 정각인 기사 ID 2 포함 | 정각 기사 키워드와 스킬 포함. 직전 실제 조회 ID 2 포함 | `test_spark_and_postgres` + JDBC | [이번 스위트][N] · [직전 Spark 실행][Pspark] | PASS |
| S03 | 종료 경계 제외 | 종료 정각 ID 5 제외 | 예상 5개 기사만 집계. 직전 실제 조회 ID 5 제외 | `test_spark_and_postgres` + JDBC | [이번 스위트][N] · [직전 Spark 실행][Pspark] | PASS |
| S04 | 다중 기업 연결 | 기사 2를 전체에 1회, 각 기업에 1회 | 전체 5, 기업 11=2 및 22=1 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S05 | 기업 미연결 기사 | 전체에만 집계 | 기업별 합 3, 전체 5. 미연결 3건은 전체에만 반영 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S06 | 고유 기사·기업 연결 쌍 검증 | 기업 합과 연결 3쌍 일치, 기업 2곳 | SQL 연결 3쌍·기업 2곳과 Spark 결과 일치 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S07 | 카테고리 7개 고정 | 모든 행에 7개 키, 합은 기사 수 | 각 행 키 집합과 합 검증 통과 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S08 | 미등록 카테고리 기타 처리 | 미등록·NULL은 기타 | 전체 기타 2 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S09 | 기업명 제외 | 정규화한 기업명 제거 | ACME·Global Name과 분해형 Lábs의 조합형 키워드 제외 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S10 | 기업 별칭 제외 | 정규화한 기업 별칭 제거 | acme LABS·glob 및 Weiß와 같은 WEISS 제외 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S11 | 키워드 대소문자 통합 | Beta/beta/BETA 한 항목 | Beta 2건으로 통합 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S12 | 키워드 앞뒤 공백 제거 | 공백 제거 후 비교 및 표시 | 앞뒤 공백 있는 Straße가 Straße로 표시 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S13 | Unicode NFC 정규화 | 조합형·분해형 Café 한 항목 | 전체에서 Café 표기 3건으로 통합 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S14 | casefold 동작 | Straße와 STRASSE 통합 | 전체에서 Straße 3건, Weiß 별칭으로 WEISS 제외 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S15 | 동일 기사 키워드 중복 제거 | 동일 기사 내 중복 1회, 빈 값 제외 | Straße/STRASSE 동일 기사 1회. NULL·공백 키워드 결과에서 제외 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S16 | 수집 시각 기준 최초 표기 | 가장 이른 수집 시각의 표기 | ID가 더 큰 이른 기사에서 전체 Straße 선택. 기업 22는 자기 범위 내 strasse 선택 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S17 | 기사 ID 동률 처리 | 같은 수집 시각의 작은 기사 ID 우선 | ID 3의 LATER가 ID 9의 later보다 우선. 기업 11은 later 유지 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S18 | 배열 위치 동률 처리 | 같은 기사에서 앞선 배열 원소 표기 | 배열 첫 Straße가 두 번째 STRASSE보다 우선 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S19 | 파티션 변경 후 결과 재현성 | 1·5 파티션 같은 결과 | 전체 및 각 기업 결과 동등 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S20 | 키워드 Top10 및 동률 정렬 | 동률 12개 중 정렬 순서대로 10개 | word-00부터 word-09까지만 반환 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S21 | 동일 기사 스킬 중복 제거 | 기사 내 여러 번 언급해도 1건 | Python 반복 입력 포함 전체 python 2건 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S22 | 스킬 대소문자 무시 | PYTHON3와 JAVA 대문자 별칭 처리 | python 2, java 1 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S23 | Java/JavaScript 오탐 방지 | JavaScript에 Java 중복 매치 방지 | java 1, javascript 1 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S24 | C++, C#, .NET 매칭 | 특수문자 포함 토큰만 매치 | cpp, csharp, dotnet 각각 1, x 접두어 사례 제외 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S25 | summary null | 제목만으로 매칭 | NULL 요약 기사에서 Python, C계열, Java 검증 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S26 | 스킬 Top10 및 동률 정렬 | 동률 12개 중 정렬 순서대로 10개 | skill-00부터 skill-09까지만 반환 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S27 | skill_id 미포함 | slug와 count만 있는 항목 | 정확한 dict 목록 비교 통과 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S28 | 빈 skills.yaml 정상 처리 및 Warning | 경고, 빈 스킬 배열 | 실제 빈 파일 경고 확인. 빈 사전 Spark 집계 top_skills=[] | `test_cli_and_skill_file_errors` + `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| S29 | 누락된 skills.yaml 실패 | FileNotFoundError | 임시 경로에서 FileNotFoundError | `test_cli_and_skill_file_errors` | [이번 스위트][N] | PASS |
| S30 | 손상된 skills.yaml 실패 | 손상 YAML 및 잘못된 구조 거부 | YAMLError 및 ValueError 확인 | `test_cli_and_skill_file_errors` | [이번 스위트][N] | PASS |
| S31 | 누락·손상·빈 categories.yaml 실패 | 누락·손상·빈 파일 및 다른 분류 구성 거부 | FileNotFoundError/YAMLError/ValueError와 6개 중 1개 대체 시 ValueError | `test_cli_and_skill_file_errors` | [이번 스위트][N] | PASS |
| S32 | 빈 입력 | 전체 0건 1행, 카테고리 모두 0, 배열 빈 값 | 0건 전체 1행과 기대 JSON 일치 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |

## F804 — 저장 검증

| ID | 검증 항목 | 기대값 | 실제값 | 대응 테스트 | 증거 및 로그 | 상태 |
|---|---|---|---|---|---|---|
| D01 | 최초 정상 저장 | 정상 날짜 3행 저장 | 정상 전체 및 기업 2행 저장. 직전 새 프로젝트 첫 저장도 성공 | `test_spark_and_postgres` + 정상 실행 | [이번 스위트][N] · [직전 Spark 실행][Pspark] | PASS |
| D02 | 전체 합계 NULL company_id 중복 방지 | 같은 날짜 NULL 두 번째 INSERT 차단 | 격리 DB UniqueViolation, 기존 결과 유지 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| D03 | 동일 날짜 재실행 | 동일 날짜 결과 교체 | 재실행 3행 유지, 직전 ID 63→67 | `test_spark_and_postgres` + 재실행 | [이번 스위트][N] · [직전 Spark 실행][Pspark] | PASS |
| D04 | id/computed_at 제외 결과 동일 | 집계 관련 열 동일 | 결과 전체 비교 통과. 직전 DB 다이제스트 동일 | `test_spark_and_postgres` + 재실행 | [이번 스위트][N] · [직전 Spark 실행][Pspark] | PASS |
| D05 | 사라진 기업 행 제거 | 기업 22 제거 | 기업 연결 제거 시 전체와 기업 11만 존속 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| D06 | 기존 정상 날짜의 빈 입력 전환 | 기존 기업 행 제거, 전체 0건 1개 | 실제 빈 기간 전환 후 0건 전체 행만 남음 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| D07 | 다른 날짜 결과 보존 | 11월 24일 결과 불변 | 11월 26일 교체 및 지연 기사 재실행 전후 11월 24일 유지 | `test_spark_and_postgres` + 지연 실행 | [이번 스위트][N] · [이번 지연·수동 실행][L] | PASS |
| D08 | DELETE 이후 강제 오류 Rollback | 첫 INSERT 실패 시 삭제 원복 | 첫 전체 행 거부 후 이전 전체·기업·타 날짜 물리 행 대조 일치 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| D09 | INSERT 도중 강제 오류 Rollback | 기업 22 INSERT 실패 시 부분 반영 없음 | 뒤쪽 행 제약 오류 후 모든 물리 행 일치 | `test_spark_and_postgres` + 저장 장애 | [이번 스위트][N] · [직전 롤백][Prollback] | PASS |
| D10 | 기존 computed_at 보존 | 실패 시 원래 계산 시각 보존 | 물리 행 비교에 computed_at 포함, 모두 동일 | `test_spark_and_postgres` + 저장 장애 | [이번 스위트][N] · [직전 롤백][Prollback] | PASS |
| D11 | 동일 날짜 동시 저장 직렬화 | 두 번째 세션 advisory lock 대기 | pg_locks에서 미승인 잠금 확인, 커밋 전 외부 읽기 기존 값 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| D12 | 다른 날짜 Lock 독립성 | 동일 날짜 잠금 중 다른 날짜 획득 가능 | 동일 날짜 try=false, 다른 날짜 try=true | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| D13 | Commit 이후 Lock 해제 | 새 세션에서 잠금 재획득 | 커밋과 후속 저장 완료 후 try=true | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| D14 | Rollback 이후 Lock 해제 | 오류 롤백 후 잠금 재획득 | INSERT 실패 및 저장 전 검증 실패 후 try=true | `test_spark_and_postgres` | [이번 스위트][N] | PASS |
| D15 | 저장 전 유효성 검증 실패 시 기존 결과 보존 | 건수 불일치 시 기존 물리 행 불변 | 기대 6건·실제 5건으로 예외, 두 날짜의 물리 행 동일 | `test_spark_and_postgres` | [이번 스위트][N] | PASS |

## F805 — 통합 검증

| ID | 검증 항목 | 기대값 | 실제값 | 대응 테스트 | 증거 및 로그 | 상태 |
|---|---|---|---|---|---|---|
| I01 | 정상 입력 → DAG → Spark → DB → PDF | 정상 DB 집계와 daily_report PDF, 전체 DAG success | Run `pdf-integration-d0fa9d625c` Success. 2026-11-26 입력 5건, 전체 5·기업 11=2/22=1·3행. `daily_report_20261126.pdf` 생성. | `verify_pdf_integration.main` | Airflow Run 메타 DB, PDF 볼륨, 이번 콘솔(별도 저장 없음) | PASS |
| I02 | 빈 입력 → DB → PDF | 빈 날짜 0건 전체 행 및 PDF, 전체 DAG success | Run `pdf-integration-38c64bcc53` Success. NULL 기업 합계 1행·0건, 카테고리 7개 0, 키워드·스킬 빈 배열. PDF 생성. | `verify_pdf_integration.main` | Airflow Run 메타 DB, 격리 PostgreSQL, PDF 볼륨 | PASS |
| I03 | DB 접속 실패 및 Retry | DB 접속 오류 후 총 3회 시도, 최종 실패와 후속 미실행 | Run `pdf-integration-a31af61e35`: `check_input` try 3 failed, `aggregate_and_save`·`report` upstream_failed. role LOGIN 복구, 기존 결과 보존. | `verify_pdf_integration.replay_regressions` | Airflow 메타 DB Run/Task 상태; retry 시간 가속, 실제 5분 대기 아님 | PASS |
| I04 | DB 저장 실패 및 Rollback | DB 저장 오류 후 트랜잭션 Rollback 및 기존 결과 보존 | Run `pdf-integration-479e0dc069`: `aggregate_and_save` try 3 failed. 날짜 결과와 computed_at 보존. 회귀 테스트에서 DELETE 후 첫 INSERT/중간 INSERT 실패도 전체 롤백. | `verify_pdf_integration.replay_regressions` + `test_spark_and_postgres` | Airflow 메타 DB, 격리 DB before/after; 제약 원복 확인 | PASS |
| I05 | 동일 날짜 재실행 | 동일 날짜 재실행에서 중복 없이 집계 값 유지 | Run `pdf-integration-7e478902e0` Success, id/computed_at 제외 값 동일. 사용자 직접 검증 해시 `e97056f9ad4ecfc6a7799374f72bbf99`, 행 3개 유지, ID·computed_at 갱신 및 PDF 재생성. | `verify_pdf_integration.replay_regressions` + 사용자 직접 검증 | Airflow Run 메타 DB, 격리 DB, 사용자 제공 결과 | PASS |
| I06 | DB 결과와 PDF 수치 대조 | DB·PDF 날짜·총계·기업·카테고리·키워드·스킬 값 일치 | 2026-11-26 전체 5, 기업 11=2/22=1, 카테고리 7개 합 5, Beta 2·gamma 2·alpha 1, python 2 및 다른 6개 slug 각 1. PDF 표시와 DB 대조. | 사용자 직접 값 검증 + 생성 PDF 대조 | `/opt/airflow/reports/daily_report_20261126.pdf`, 격리 DB; 추출 시 한글 글리프 일부 깨짐 | PASS |
| I07 | PDF 생성 실패 시 DB 유지 | PDF 생성 실패 후 DB 행·ID·computed_at 유지 | Run `pdf-integration-10b3061bf0`: report try 3 후 failed. 선행 task 각 1회, DB snapshot 전후 동일. | `verify_pdf_integration.main` PDF fault 주입 | Airflow TaskInstance, DB snapshot, 이번 콘솔(파일 미저장) | PASS |
| I08 | PDF 실패 시 기존 PDF 보존 | PDF 실패 뒤 기존 PDF SHA-256 유지 | 실패 전후 `e8dcf2d1fe4ed65abadcb41d4feed3c8139cfdca42fd9c13143a33643167dcbc` 동일. fault 임시 디렉터리 제거. | `verify_pdf_integration.main` PDF fault 주입 | 격리 report 볼륨 SHA-256 비교; console 미저장 | PASS |
| I09 | PDF Task 단독 Retry | report Task만 Retry 후 복구, 집계 Task와 DB 미변경 | Run `pdf-integration-bbde6f5e3a`: report try 2 Success. check_input·aggregate_and_save 각 try 1, DB snapshot 동일. | `verify_pdf_integration.main` PDF fault 복구 | Airflow TaskInstance try_number·시각 및 DB snapshot | PASS |
| I10 | 지연 데이터 수동 재실행 | 지연 기사 반영 후 Fixture와 기존 날짜 복구 | 상세 Run `pdf-integration-052d3c8a62`: 전체 5→6, Acme 2, ExampleCo 1→2, 채용 1→2, Beta 2→3, python 2→3. 복구 Run `pdf-integration-47e33da1a8` 후 기준값·타 날짜 보존. | 상세 I10 assertion + `verify_pdf_integration.replay_regressions` | 격리 DB before/after, Airflow Run 상태; console 미저장 | PASS |

[N]: <file:///%TEMP%/wekey-policy-suite.log>
[L]: <file:///%TEMP%/wekey-policy-late.log>
[Pscheduled]: <file:///%TEMP%/wekey-contract-scheduled.log>
[Pretry]: <file:///%TEMP%/wekey-contract-retry.log>
[Pcli]: <file:///%TEMP%/wekey-contract-cli-invalid.log>
[Pspark]: <file:///%TEMP%/wekey-contract-spark.log>
[Prollback]: <file:///%TEMP%/wekey-contract-rollback.log>
[M]: <file:///%TEMP%/wekey-policy-airflow-states.log>
[C]: <file:///%TEMP%/wekey-policy-concurrency.log>
