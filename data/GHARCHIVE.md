# GitHub 공개 활동

- UTC 매시 15분, 해당 정각에서 2시간 앞선 시각을 종료 경계로 사용한다. 예를 들어 12:15 실행은 10:00 미만까지 수집한다.
- 첫 실행은 48개 시간별 gzip 파일을 받는다. 필요한 저장 공간과 WebHDFS의 NameNode, DataNode 접근성을 먼저 확인한다. 수집 원본에 공개 사용자 정보가 포함될 수 있어 외부에 배포하지 않는다. 보존 기간과 삭제는 운영자가 결정한다.
- /raw/gharchive/dt=YYYY-MM-DD/ 및 /processed/gharchive/v2/ 사용. 시간별 수집 재실행은 기존 원본과 성공한 Parquet을 재사용한다. 매 실행마다 전체 48시간의 이벤트 ID 중복을 제거한다.
- 최근 24시간과 직전 24시간의 공개 이벤트 수를 비교한다. 이전 값 0이면 증감률은 null이다. 언어는 GitHub GraphQL의 공개 저장소 primaryLanguage를 조회하고 숫자 ID 일치 및 공개 여부를 검증한다. 두 구간에 같은 매핑을 사용하며 이벤트 수로 집계한다(언어별 코드 작성량은 아님). 확인 불가 언어는 unknown으로 분리하며 스타 집계에서는 제외하지 않는다.
- 100개씩 조회하고 SQLite에 성공 7일, 명시적 미확인 24시간 캐시한다. 일시 장애는 기존 캐시로 보완하며, 요청당 지연 2초, 최대 200회, 잔여 포인트 100 미만이면 중단한다. 토큰이 없으면 캐시만 사용한다. 토큰은 환경 변수 GHARCHIVE_GITHUB_TOKEN으로 전달하고 Git과 로그에 남기지 않는다.
- data/.gh-metadata 폴더는 Airflow 실행 계정이 쓸 수 있어야 한다. 캐시는 배치 전용이며 서비스에는 마운트하지 않는다. v1 Parquet은 수정하지 않는다. v2의 _SUCCESS 없는 경로는 자동 삭제하지 않고 중단한다.
- WatchEvent started 건수를 집계한다. 순증, 누적 스타 및 GitHub 공식 순위와 다르다.
- https://www.gharchive.org/ 및 https://docs.github.com/en/rest/using-the-rest-api/github-event-types

## 연결

기존 배치 Compose 실행 명령의 -f docker-compose-batch.yml 뒤에 -f docker-compose.gharchive.yml을 추가한다(data 디렉터리). 서비스 Compose에는 루트의 docker-compose.gharchive.yml을 기존 설정 뒤에 추가한다. data/.gh-output 폴더는 Airflow 실행 계정이 쓸 수 있어야 한다. 배치와 서비스가 다른 호스트라면 동일한 공유 저장소를 양측 경로에 마운트한다. raw 및 processed 데이터는 이 폴더에 저장하지 않는다.
기존 Airflow DAG 폴더에 gharchive_dags.py, gharchive_job.py, gharchive_metadata.py를 함께 마운트한다. 기본 WEBHDFS_URL=http://namenode:9870, GH_FS=hdfs://namenode:8020, GH_MASTER=local[2]이며 워커에 requests, spark-submit 및 Java가 필요하다. 기본 구성은 신뢰하는 격리 네트워크를 가정한다.
먼저 gharchive_spark를 활성화하고 gharchive_collect를 활성화한다. 종료 시각 수동 지정 예시는 {"end":"2026-12-20T00:00:00Z"}이다. 로컬 검증 스크립트는 운영 서비스를 시작하지 않는다. 수집 DAG 성공과 별개로 Spark DAG 성공도 확인한다. 실패 시 이전 latest.json을 유지하며 화면에 기준 시각을 표시한다.
GET /api/v1/trends/github/ 는 서비스 공통 인증 정책을 따르며 스냅샷이 없으면 빈 결과를 반환한다.
