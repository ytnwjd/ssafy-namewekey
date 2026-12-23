# 채용 공고 Raw 배치 계약

## 적용 범위

채용 공고 CSV를 원본 문자열 그대로 Raw JSONL로 수집하고 HDFS에 적재한다.
현재 지원 출처는 `wanted`(`SUPPORTED_SOURCES`), 데이터 출처 구분은 `real`(`DATA_ORIGINS`)이고,
데이터 용도는 `demo` 또는 `test`다. 실제 서비스 반영 승인은 별도로 관리한다.

기존 `jobs_daily.py`와 이를 실행하는 `jobs_pipeline_daily`, `jobs_process_daily`는 Work24·Fixture 기반이다.
이 문서의 Raw는 해당 작업에 연결하지 않고 `wekey_wanted_jobs_pipeline`이 처리한다.
뉴스 집계 계약인 `batch-contract.md`와도 별도 계약이다.

## 입력 및 Envelope

- CSV 컬럼 이름과 순서는 `data/common/job_schema.py`의 `RAW_CSV_COLUMNS`를 따른다.
- Payload의 19개 필드는 문자열로 보존한다.
- CSV 구조 오류는 수집 단계에서 거부한다.
- 빈 값, 날짜, 경력 등의 의미 검증은 후속 정제 단계에서 수행한다.
- Envelope에는 공고 식별자, 데이터 출처·용도·버전, 배치 ID,
  유입 시각, 원본 파일명, 논리 행 번호와 payload를 기록한다.
- 여러 줄 CSV 필드의 물리 줄 번호와 논리 행 번호를 구분한다.
- 기존 Work24 Raw와 `schema_version=1`이 같아도 구조는 호환되지 않는다.
  출처·데이터셋·필드 구조를 함께 확인해야 한다.

## 수집 명령

저장소 루트에서 실행한다. 아래 대문자 값은 실제 값으로 바꾼다.
`INPUT_MANIFEST_SHA256`은 입력 Manifest 파일 자체의 예상 해시다.

```bash
python -B -m data.collector.collect_jobs_csv \
  --input INPUT_CSV \
  --manifest INPUT_MANIFEST \
  --manifest-sha256 INPUT_MANIFEST_SHA256 \
  --dataset-version DATASET_VERSION \
  --dataset-purpose demo \
  --output-root OUTPUT_ROOT
```

고정 시각을 전달하려면 `--batch-id`와 `--ingested-at`을 함께 사용한다.
배치 ID는 UTC `YYYYMMDDTHHMMSSZ`, 유입 시각은 UTC ISO8601이다.
수집일 파티션은 배치 유입 시각을 Asia/Seoul로 변환해 결정한다.

## 출력 및 무결성

데모 배치 경로:

`raw/jobs/source=wanted/collected_date=YYYY-MM-DD/batch_id=BATCH_ID/`

테스트 배치는 로컬 출력 루트의 `test` 하위로 분리한다.

배치 파일:

- `jobs.jsonl`
- `collection_manifest.json`

입력 Manifest와 CSV의 건수·크기·해시를 검증한다.
기존 배치를 덮어쓰지 않으며 Lock과 임시 경로를 사용한다.
해시 비교는 기준값에 대한 무결성 확인이며 별도의 출처 인증은 아니다.

## HDFS 업로드

먼저 로컬 배치를 검증한다.
여기의 해시는 입력 Manifest가 아니라 생성된 `collection_manifest.json`의 해시다.

```bash
python -B -m data.collector.upload_jobs_raw \
  --batch-dir LOCAL_BATCH_DIRECTORY \
  --manifest-sha256 COLLECTION_MANIFEST_SHA256 \
  --dry-run
```

실제 업로드에는 `--dry-run`을 빼고 `--namenode-url`과 `--hdfs-user`를 지정한다.
검증에 사용한 WebHDFS 주소는 격리 Docker 네트워크 내부의
`http://namenode:9870`이며 사용자명은 `hadoop`이다.

WebHDFS의 DataNode 리다이렉트 주소에도 접근할 수 있는 환경에서 실행한다.
호스트에서 NameNode에 연결된다는 사실만으로 업로드 가능을 판단하지 않는다.

업로드는 Lock 획득, 임시 경로 저장, 원본 바이트 재조회 비교,
최종 경로 확정, 최종 비교, Lock 해제 순서로 진행한다.
기존 목적지가 있으면 재적재를 거부한다.

## 정제 모듈과 후속 연결

- `job_dates.py`: 명시적 기준일에 따른 날짜 판정
- `job_career.py`: 원본 경력 문구와 숫자 범위 대조
- `job_sections.py`: 자격요건·우대사항 구역 분리
- `job_skills.py`: 구역별 기술 검출과 보수적인 검토 대상 표시

기술 사전은 `data/config/skills.yaml`을 기준으로 한다.
별칭·대소문자·중첩 매칭 정책을 임의로 변경하지 않는다.
부정·OR 처리는 지원하는 표현에 한정되며 완전한 자연어 의미 해석이 아니다.
미등록 기술과 미지원 별칭은 자동으로 관계를 생성하지 않는다.

공통 정제 모듈은 Wanted Raw용 Spark 작업 `data/spark/jobs/jobs_process_impl.py`(진입점 `jobs_process.py`)에 연결되어 있다.
이 작업은 `job_dates`, `job_career`, `job_skills`를 사용하고, `job_sections`는 `job_skills`가 내부에서 사용한다.
정제 결과는 `processed/jobs/source=wanted/.../reference_date=...` 경로에 Parquet로 저장하며, 같은 경로가 이미 있으면 덮어쓰지 않고 실패한다.

Airflow 연결은 `wekey_wanted_jobs_pipeline` DAG가 맡는다. 수집·업로드, 정제, 직군 예측, Export 검증까지 수행하고 서비스 DB에는 자동으로 적재하지 않는다.
서비스 DB 적재는 `backend/apps/jobs/management/commands/import_job_postings.py`로 수동 실행한다.
실행 방법과 적재 정책은 [Wanted 실제 채용 공고 DAG](jobs-wanted-pipeline.md)를 따른다.

기존 `jobs_daily.py`의 제목 기반 스킬 추출과 overwrite 저장은
이 구역별 추출·배치 보호 구현과 별개다.
