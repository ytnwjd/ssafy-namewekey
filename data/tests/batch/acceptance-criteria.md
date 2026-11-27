# 8회차 배치 파이프라인 — 최종 수용 기준 원문

## F801 — 실행 검증 (13개)

| ID | 검증 항목 |
|---|---|
| A01 | DAG import |
| A02 | 스케줄 및 KST Timezone |
| A03 | catchup=False |
| A04 | max_active_runs=1 |
| A05 | DAG 60분 Timeout 설정 및 적용 범위 |
| A06 | 정상 스케줄 실행 날짜 계산 |
| A07 | 정상 수동 실행 |
| A08 | Retry 및 지연 실행에서 처리 날짜 유지 |
| A09 | CLI 인자 누락 실패 |
| A10 | 잘못된 날짜 및 UTC 형식 실패 |
| A11 | start/end 역전 실패 |
| A12 | run-date와 조회 범위 불일치 실패 |
| A13 | DB 접속 실패 및 총 3회 시도 |

## F803 — 집계 검증 (32개)

| ID | 검증 항목 |
|---|---|
| S01 | 기존 정상 Fixture 회귀 테스트 |
| S02 | 시작 경계 포함 |
| S03 | 종료 경계 제외 |
| S04 | 다중 기업 연결 |
| S05 | 기업 미연결 기사 |
| S06 | 고유 기사·기업 연결 쌍 검증 |
| S07 | 카테고리 7개 고정 |
| S08 | 미등록 카테고리 기타 처리 |
| S09 | 기업명 제외 |
| S10 | 기업 별칭 제외 |
| S11 | 키워드 대소문자 통합 |
| S12 | 키워드 앞뒤 공백 제거 |
| S13 | Unicode NFC 정규화 |
| S14 | casefold 동작 |
| S15 | 동일 기사 키워드 중복 제거 |
| S16 | 수집 시각 기준 최초 표기 |
| S17 | 기사 ID 동률 처리 |
| S18 | 배열 위치 동률 처리 |
| S19 | 파티션 변경 후 결과 재현성 |
| S20 | 키워드 Top10 및 동률 정렬 |
| S21 | 동일 기사 스킬 중복 제거 |
| S22 | 스킬 대소문자 무시 |
| S23 | Java/JavaScript 오탐 방지 |
| S24 | C++, C#, .NET 매칭 |
| S25 | summary null |
| S26 | 스킬 Top10 및 동률 정렬 |
| S27 | skill_id 미포함 |
| S28 | 빈 skills.yaml 정상 처리 및 Warning |
| S29 | 누락된 skills.yaml 실패 |
| S30 | 손상된 skills.yaml 실패 |
| S31 | 누락·손상·빈 categories.yaml 실패 |
| S32 | 빈 입력 |

## F804 — 저장 검증 (15개)

| ID | 검증 항목 |
|---|---|
| D01 | 최초 정상 저장 |
| D02 | 전체 합계 NULL company_id 중복 방지 |
| D03 | 동일 날짜 재실행 |
| D04 | id/computed_at 제외 결과 동일 |
| D05 | 사라진 기업 행 제거 |
| D06 | 기존 정상 날짜의 빈 입력 전환 |
| D07 | 다른 날짜 결과 보존 |
| D08 | DELETE 이후 강제 오류 Rollback |
| D09 | INSERT 도중 강제 오류 Rollback |
| D10 | 기존 computed_at 보존 |
| D11 | 동일 날짜 동시 저장 직렬화 |
| D12 | 다른 날짜 Lock 독립성 |
| D13 | Commit 이후 Lock 해제 |
| D14 | Rollback 이후 Lock 해제 |
| D15 | 저장 전 유효성 검증 실패 시 기존 결과 보존 |

## F805 — 통합 검증 (10개)

| ID | 검증 항목 |
|---|---|
| I01 | 정상 입력 → DAG → Spark → DB → PDF |
| I02 | 빈 입력 → DB → PDF |
| I03 | DB 접속 실패 및 Retry |
| I04 | DB 저장 실패 및 Rollback |
| I05 | 동일 날짜 재실행 |
| I06 | DB 결과와 PDF 수치 대조 |
| I07 | PDF 생성 실패 시 DB 유지 |
| I08 | PDF 실패 시 기존 PDF 보존 |
| I09 | PDF Task 단독 Retry |
| I10 | 지연 데이터 수동 재실행 |
