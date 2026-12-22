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

기존 배치 Compose 실행 명령의 -f docker-compose-batch.yml 뒤에 -f docker-compose.gharchive.yml을 추가한다(data 디렉터리). 로컬 서비스 Compose에는 루트의 docker-compose.gharchive.yml을 기존 설정 뒤에 추가한다. 운영 서비스는 docker-compose.prod.yml에 스냅샷 마운트가 포함되어 있어 별도 Compose 파일을 추가하지 않는다. data/.gh-output 폴더는 Airflow 실행 계정이 쓸 수 있어야 한다. 배치와 서비스가 다른 호스트라면 동일한 공유 저장소를 양측 경로에 마운트한다. raw 및 processed 데이터는 이 폴더에 저장하지 않는다.
기존 Airflow DAG 폴더에 gharchive_dags.py, gharchive_job.py, gharchive_metadata.py를 함께 마운트한다. 기본 WEBHDFS_URL=http://namenode:9870, GH_FS=hdfs://namenode:8020, GH_MASTER=local[2]이며 워커에 requests, spark-submit 및 Java가 필요하다. 기본 구성은 신뢰하는 격리 네트워크를 가정한다.
먼저 gharchive_spark를 활성화하고 gharchive_collect를 활성화한다. 종료 시각 수동 지정 예시는 {"end":"2026-12-20T00:00:00Z"}이다. 로컬 검증 스크립트는 운영 서비스를 시작하지 않는다. 수집 DAG 성공과 별개로 Spark DAG 성공도 확인한다. 실패 시 이전 latest.json을 유지하며 화면에 기준 시각을 표시한다.
GET /api/v1/trends/github/ 는 서비스 공통 인증 정책을 따르며 스냅샷이 없으면 빈 결과를 반환한다.

## 통합 기술 비교 (서비스 API)

- `GET /api/v1/trends/skills/comparison/`: 공통 스킬 사전의 slug로 시장/개발자/우리 반을 연결한다. 승인된 로그인 사용자에게만 제공하며 임의 반 ID를 받지 않는다.
- 시장은 서비스 채용 화면과 동일한 모집 중 기준(등록일 이후, 상시/마감 미상/미마감), 필수·우대 기술별 공고 distinct 건수 / 전체 모집 공고다. 합성 공고 수를 별도 노출하며 실제 시장 통계라고 주장하지 않는다.
- 우리 반은 요청 사용자의 반에 속한 활성·승인 회원만 분모로 삼고, 기술 레벨 1 이상을 가진 distinct 회원 수를 센다. 개인 데이터는 반환하지 않는다.
- Bluesky는 현재 5분 지연 cutoff 이전 24시간의 1분 스킬별 집계 합계다. 한 게시글이 여러 기술에 해당할 수 있어 게시글 수와 동일하지 않다. 미관측 기술은 null이다. 마지막 스킬 집계 버킷이 cutoff보다 15분 이상 뒤처지면 지연으로 표시한다(수집 연결의 직접 heartbeat가 아님). 별도 `GET /api/v1/trends/bluesky/status/`는 테이블 미연결, 빈 집계, 지연을 구분한다.
- GitHub는 최신 완료 스냅샷의 24시간 이벤트에서 스킬 사전 언어명(대소문자 무시) 및 HTML/CSS에 정확히 대응하는 경우만 매핑한다. 미확인·사전 미매핑 이벤트 수는 별개로 제공하며 전체 이벤트가 분모다. 4시간 이상 지난 스냅샷은 지연으로 표시한다.
- 시장/우리 반의 비율 차이는 서로 다른 집단의 단순 비교이며 예측 점수가 아니다. 서로 다른 개발자 지표를 합산하지 않는다. 데이터 미연결이나 미관측은 null, 관측된 0은 0으로 처리한다.
- 운영 활성화 전 Bluesky ES 인덱스 템플릿을 먼저 설치하고 수집·Flink·PostgreSQL 집계 적재를 확인한다. GH Archive 원본과 메타데이터 캐시를 Git에 올리지 않는다.

## 운영 스냅샷 배포

- 운영 배포 스크립트의 기존 Compose 파일 조합을 그대로 사용한다.
- 운영 backend는 `data/.gh-output`을 `/opt/gh-output`에 읽기 전용으로 마운트한다.
- 스냅샷 디렉터리가 없으면 Compose가 생성한다. 파일이 없어도 서비스는 정상 기동하며 GitHub API는 빈 결과를 반환한다.
- 운영 서버에서 Airflow, Spark, HDFS를 함께 실행할 필요는 없다.
- 자동 생성된 디렉터리의 소유권과 권한은 운영자가 확인한다. 배치 또는 파일 전달 계정에는 쓰기 권한을, backend 실행 계정에는 읽기 권한을 부여한다.
- 배치와 서비스가 다른 호스트라면 공유 저장소를 사용하거나 완료된 스냅샷만 운영 서버에 전달한다.
- 파일 전달 시 같은 디렉터리의 임시 파일에 먼저 저장하고 JSON 및 집계 계약을 검증한 뒤 `latest.json`으로 원자적 교체한다.
- 갱신 실패 시 기존 정상 스냅샷을 유지한다. 스냅샷 파일 교체에는 backend 재시작이 필요하지 않다.
- 최초 마운트 설정 반영에는 기존 운영 배포 절차에 따른 backend 컨테이너 재생성이 필요하다.
- 오래된 스냅샷은 집계 기준 시각과 지연 상태로 구분한다. 잘못된 스냅샷 또는 읽기 오류는 GitHub API에서 HTTP 503으로 처리한다.
- 원본 이벤트, 메타데이터 캐시 및 GitHub 토큰은 운영 스냅샷 디렉터리에 배포하지 않는다.
