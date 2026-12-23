# GitHub 공개 활동

- `gharchive_collect`는 UTC 기준 매시 15분에 실행되며, 그 시각의 정각에서 2시간 전을 수집 종료 시각(미포함)으로 쓴다. 예: 12:15 실행은 10:00 이전 데이터까지 수집한다.
- 첫 실행은 48개 시간별 gzip 파일을 받는다. 필요한 저장 공간과 WebHDFS의 NameNode, DataNode 접근성을 먼저 확인한다. 수집 원본에 공개 사용자 정보가 포함될 수 있어 외부에 배포하지 않는다. Airflow 경로의 HDFS 원본 보존 기간과 삭제는 운영자가 결정한다. 서버 단독 갱신 스크립트는 48시간이 지난 원본과 Parquet을 스스로 지운다(아래 [운영 스냅샷 배포](#운영-스냅샷-배포)).
- 원본은 `/raw/gharchive/dt=YYYY-MM-DD/`, 집계용 Parquet은 `/processed/gharchive/v2/`에 저장한다. 시간별 수집을 다시 실행하면 이미 받은 원본과 성공한 Parquet을 재사용한다. 매 실행마다 전체 48시간의 이벤트 ID 중복을 제거한다.
- 최근 24시간과 직전 24시간의 공개 이벤트 수를 비교한다. 직전 24시간 값이 0이면 증감률은 null이다. 언어는 GitHub GraphQL로 공개 저장소의 `primaryLanguage`를 조회하고, 숫자 ID 일치와 공개 여부를 검증한다. 두 구간에 같은 매핑을 쓰며 이벤트 수로 집계한다(언어별 코드 작성량이 아니다). 확인할 수 없는 언어는 unknown으로 분리한다. unknown 언어도 스타 집계에는 포함한다.
- 저장소 언어는 100개씩 조회한다. 조회 결과는 SQLite에 캐시한다. 성공한 결과는 7일, GitHub가 확인 불가로 응답한 저장소는 24시간 보관한다. 일시 장애는 기존 캐시로 보완하며, 요청당 2초씩 지연하고 최대 200회까지 요청한다. 잔여 포인트가 100 미만이면 중단한다. 토큰이 없으면 캐시만 사용한다. 토큰은 환경 변수 `GHARCHIVE_GITHUB_TOKEN`으로 전달하고 Git과 로그에 남기지 않는다.
- `data/.gh-metadata` 폴더는 Airflow 실행 계정이 쓸 수 있어야 한다. 캐시는 배치 전용이며 서비스에는 마운트하지 않는다. v1 Parquet은 수정하지 않는다. v2 경로에 `_SUCCESS` 없이 남은 결과가 있으면 지우지 않고 작업을 실패로 끝낸다.
- 스타는 `WatchEvent`(`started`) 건수로 집계한다. 순증, 누적 스타, GitHub 공식 순위와는 다르다.
- 참고: [GH Archive](https://www.gharchive.org/), [GitHub 이벤트 유형](https://docs.github.com/en/rest/using-the-rest-api/github-event-types)

## Compose 연결

배치: `data/`에서 기존 배치 Compose 실행 명령의 `-f docker-compose-batch.yml` 뒤에 `-f docker-compose.gharchive.yml`을 추가한다. DAG 파일(`gharchive_dags.py`, `gharchive_job.py`, `gharchive_metadata.py`)은 이미 `airflow/dags/`에 있어 배치 Compose가 함께 마운트한다. `docker-compose.gharchive.yml`은 scheduler에 `.gh-output`(`/opt/gh-output`), `.gh-metadata`(`/opt/gh-metadata`) 마운트와 `GH_METADATA_CACHE=/opt/gh-metadata/cache.sqlite3`, `GHARCHIVE_GITHUB_TOKEN`을 추가한다.

서비스: 로컬 서비스 Compose에는 루트의 `docker-compose.gharchive.yml`을 기존 설정 뒤에 추가한다. 운영 서비스는 `docker-compose.prod.yml`에 스냅샷 마운트가 있어 별도 Compose 파일을 추가하지 않는다.

- `data/.gh-output` 폴더는 Airflow 실행 계정이 쓸 수 있어야 한다. 배치와 서비스가 다른 호스트라면 같은 공유 저장소를 양쪽 경로에 마운트한다. raw와 processed 데이터는 이 폴더에 저장하지 않는다.
- 기본값은 `WEBHDFS_URL=http://namenode:9870`, `GH_FS=hdfs://namenode:8020`, `GH_MASTER=local[2]`이다. 워커에는 `requests`, `spark-submit`, Java가 필요하다. 기본 구성은 신뢰하는 격리 네트워크를 가정한다.
- `gharchive_spark`를 먼저 활성화한 뒤 `gharchive_collect`를 활성화한다. 종료 시각을 직접 지정하려면 `{"end":"2026-12-20T00:00:00Z"}`처럼 conf를 넘긴다.
- 로컬 검증 스크립트는 운영 서비스를 시작하지 않는다. 수집 DAG와 별개로 Spark DAG가 성공했는지도 확인한다. 실패하면 이전 `latest.json`을 유지하며 화면에는 기준 시각을 표시한다.
- `GET /api/v1/trends/github/`는 서비스 공통 인증 정책을 따르며, 스냅샷이 없으면 빈 결과를 반환한다.

## 통합 기술 비교 (서비스 API)

`GET /api/v1/trends/skills/comparison/`은 공통 스킬 사전의 slug로 시장(채용 공고) · 개발자(Bluesky · GitHub) · 우리 반 지표를 나란히 보여 준다. GitHub 지표는 이 문서의 최신 스냅샷을 쓴다. 계산 기준은 `backend/apps/trends/skill_comparison.py`에 있다.

- Bluesky 지표를 Elasticsearch에도 색인할 때만 운영 활성화 전에 Bluesky ES 인덱스 템플릿을 설치한다. 운영 overlay는 ES 없이 PostgreSQL에만 집계한다([data/README.md](README.md#elasticsearch-템플릿-적용)).
- GH Archive 원본과 메타데이터 캐시를 Git에 올리지 않는다.

## 운영 스냅샷 배포

- 운영 배포 스크립트의 기존 Compose 파일 조합을 그대로 사용한다.
- 운영 backend는 `data/.gh-output`을 `/opt/gh-output`에 읽기 전용으로 마운트한다.
- 스냅샷 디렉터리가 없으면 Compose가 생성한다. 파일이 없어도 서비스는 정상 기동하며 GitHub API는 빈 결과를 반환한다.
- 운영 서버에서 Airflow와 HDFS는 필요 없다. 서버 단독 갱신을 쓰면 Spark 컨테이너 하나만 잠깐 띄운다.
- 서버 단독 갱신: `scripts/refresh-gharchive.sh`가 Spark 컨테이너를 띄워 최근 48시간을 수집·집계하고 `latest.json`을 바꾼다. 원본 · Parquet · 언어 캐시는 Docker 볼륨 `wekey-gharchive`에 두고, 48시간이 지난 원본과 Parquet은 지운다. 토큰 위치, cron 등록, 서버 메모리 조건은 [운영 배포 문서](../docs/deploy.md)의 "서버에서 매시간 갱신"을 따른다.
- 자동 생성된 디렉터리의 소유권과 권한은 운영자가 확인한다. 배치 또는 파일 전달 계정에는 쓰기 권한을, backend 실행 계정에는 읽기 권한을 부여한다.
- 배치와 서비스가 다른 호스트라면 공유 저장소를 사용하거나 완료된 스냅샷만 운영 서버에 전달한다.
- 파일 전달 시 같은 디렉터리의 임시 파일에 먼저 저장하고 JSON 및 집계 계약을 검증한 뒤 `latest.json`으로 원자적 교체한다.
- 갱신 실패 시 기존 정상 스냅샷을 유지한다. 스냅샷 파일 교체에는 backend 재시작이 필요하지 않다.
- 최초 마운트 설정 반영에는 기존 운영 배포 절차에 따른 backend 컨테이너 재생성이 필요하다.
- 오래된 스냅샷은 집계 기준 시각과 지연 상태로 구분한다. 잘못된 스냅샷 또는 읽기 오류는 GitHub API에서 HTTP 503으로 처리한다.
- 원본 이벤트, 메타데이터 캐시 및 GitHub 토큰은 운영 스냅샷 디렉터리에 배포하지 않는다.
