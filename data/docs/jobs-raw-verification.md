# 합성 채용 Raw 검증 기록

이 문서는 Wanted 실제 데이터로 전환하기 전, 합성 데이터 배치로 Raw 수집·업로드를 검증한 기록이다.
현재 파이프라인과 Wanted 기준 배치 결과는 [Wanted 실제 채용 공고 DAG](jobs-wanted-pipeline.md)를 본다.

## 검증 환경과 데이터

- 검증일: 2026-12-19~20
- 격리 Hadoop: 3.4.1
- Docker 네트워크: `wekey-jobs-hdfs-net`
- Spark 읽기 검증: 3.5.4 / Python 3.10.12
- 로컬 환경: Windows Git Bash / Python 3.10.1 / JDK 17
- 데이터: synthetic / demo / presentation_v001
- 배치 ID: `20261219T084406Z`
- Raw: 1,003건
- 발표용 평가 기준일: 2026-12-24 / Asia/Seoul
- `service_import_approved=false`

HDFS 배치 경로:

`/raw/jobs/source=synthetic/collected_date=2026-12-19/batch_id=20261219T084406Z`

## 확인된 결과

| 검증 | 결과 |
| --- | --- |
| HDFS CLI·WebHDFS 쓰기·읽기 | 원본 바이트 일치 |
| Raw 업로드 | 파일 2개, 최종 FSCK HEALTHY |
| 동일 배치 재적재 | 거부, 기존 파일·디렉터리 보존 |
| HDFS 클라이언트·업로더 테스트 | 70 passed, 63 subtests passed |
| Spark Raw 읽기 | 1,003건, 기본 스키마·배치 메타데이터 검사 통과 |
| Raw와 정답 키 연결 | 기존 895 + 발표용 108, 누락·추가 0 |
| 날짜 평가 | 1,003건 성공, 발표용 108건 필드 불일치 0 |
| 날짜 집계 | 활성 773, 마감 206, 예정 12, 마감일 미상 12 |
| 경력 평가 | 1,003건 성공, 오류·보류 0, 비교 불일치 0 |
| 스킬 래퍼 회귀 | 1,003건 처리, 불변식 오류 0, 발표용 108건 비교 통과 |
| 동기화 후 전체 회귀 | 194 passed, 579 subtests passed |
| 로컬 ML 체크포인트 | 13개 모두 기준 해시 일치 |

194 passed는 위 개별 테스트를 모두 포함한 전체 실행 결과이므로, 위 숫자와 더하지 않는다.

## 품질 한계

기존 895건의 의미적 기술명 감사에서 미등록 이름 포함 212행과
등록 기술 차이 100행을 확인했다. 두 집계는 중첩될 수 있다.

등록 기술 차이는 중첩 매칭 57건, 축약 별칭 미지원 31건,
엄격 대소문자 정책 차이 12건으로 분류했다.
미등록 기술명은 15종이다.

래퍼의 검토 사유 0건은 의미 정확도 100%나 서비스 반영 승인이 아니다.
체크포인트 해시 일치는 모델 성능·학습 승인 검증이 아니다.

## 아직 검증하지 않은 범위

이 기록 이후 정제·저장·Airflow 연결은 Wanted 실제 데이터 기준으로 구현했다.

- Spark 정제 모듈 통합 실행과 배치별 Parquet 저장은 `data/spark/jobs/jobs_process_impl.py`에,
  Airflow 연결은 `wekey_wanted_jobs_pipeline` DAG에 구현했다.
  Wanted 기준 배치(기준일 2026-12-22, 160건) 결과는 [기준 검증 결과](jobs-wanted-pipeline.md#기준-검증-결과)에 있다.
- 수정된 마지막 태스크(`export_and_verify`)는 계약 수준에서만 검증했고, Airflow 전체 재실행은 아직 하지 않았다.
- 정제 배치는 같은 출력 경로가 있으면 덮어쓰지 않고 실패하도록 구현했지만, 이 재실행 보호를 실환경에서 따로 검증한 기록은 없다.
- 서비스 DB 적재는 `import_job_postings` 명령으로 수동 실행하며, 절차와 정책은
  [deploy.md 채용 공고 적재 (Wanted 실제 데이터)](../../docs/deploy.md#채용-공고-적재-wanted-실제-데이터)를 따른다.
- 실제 동시 업로드 경합과 실환경 장애 복구 전체 시나리오는 아직 검증하지 않았다.

기존 Fixture DAG의 검증 결과를 Wanted 파이프라인의 통합 검증 결과로 대신 사용하지 않는다.
