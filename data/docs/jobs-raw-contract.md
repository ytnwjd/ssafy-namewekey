\# 합성 채용 공고 Raw 배치 계약



\## 적용 범위



합성 CSV를 원본 문자열 그대로 Raw JSONL로 수집하고 HDFS에 적재한다.

현재 지원 출처는 synthetic이며 데이터 용도는 demo 또는 test다.

실제 서비스 반영 승인은 별도로 관리한다.



기존 jobs\_daily.py 및 jobs\_pipeline\_daily는 Work24·Fixture 기반이다.

이 문서의 합성 Raw를 해당 작업에 직접 연결하지 않는다.

뉴스 집계 계약인 batch-contract.md와도 별도 계약이다.



\## 입력 및 Envelope



\- CSV 컬럼 이름과 순서는 data/common/job\_schema.py의 RAW\_CSV\_COLUMNS를 따른다.

\- Payload의 19개 필드는 문자열로 보존한다.

\- CSV 구조 오류는 수집 단계에서 거부한다.

\- 빈 값, 날짜, 경력 등의 의미 검증은 후속 정제 단계에서 수행한다.

\- Envelope에는 공고 식별자, 데이터 출처·용도·버전, 배치 ID,

&#x20; 유입 시각, 원본 파일명, 논리 행 번호와 payload를 기록한다.

\- 여러 줄 CSV 필드의 물리 줄 번호와 논리 행 번호를 구분한다.

\- 기존 Work24 Raw와 schema\_version=1이 같아도 구조는 호환되지 않는다.

&#x20; 출처·데이터셋·필드 구조를 함께 확인해야 한다.



\## 수집 명령



저장소 루트에서 실행한다. 아래 대문자 값은 실제 값으로 바꾼다.

INPUT\_MANIFEST\_SHA256은 입력 Manifest 파일 자체의 예상 해시다.



```bash

python -B -m data.collector.collect\_jobs\_csv \\

&#x20; --input INPUT\_CSV \\

&#x20; --manifest INPUT\_MANIFEST \\

&#x20; --manifest-sha256 INPUT\_MANIFEST\_SHA256 \\

&#x20; --dataset-version DATASET\_VERSION \\

&#x20; --dataset-purpose demo \\

&#x20; --output-root OUTPUT\_ROOT

```



고정 시각을 전달하려면 --batch-id와 --ingested-at을 함께 사용한다.

배치 ID는 UTC YYYYMMDDTHHMMSSZ, 유입 시각은 UTC ISO8601이다.

수집일 파티션은 배치 유입 시각을 Asia/Seoul로 변환해 결정한다.



\## 출력 및 무결성



데모 배치 경로:



`raw/jobs/source=synthetic/collected\_date=YYYY-MM-DD/batch\_id=BATCH\_ID/`



테스트 배치는 로컬 출력 루트의 test 하위로 분리한다.



배치 파일:

\- jobs.jsonl

\- collection\_manifest.json



입력 Manifest와 CSV의 건수·크기·해시를 검증한다.

기존 배치를 덮어쓰지 않으며 Lock과 임시 경로를 사용한다.

해시 비교는 기준값에 대한 무결성 확인이며 별도의 출처 인증은 아니다.



\## HDFS 업로드



먼저 로컬 배치를 검증한다.

여기의 해시는 입력 Manifest가 아니라 생성된 collection\_manifest.json의 해시다.



```bash

python -B -m data.collector.upload\_jobs\_raw \\

&#x20; --batch-dir LOCAL\_BATCH\_DIRECTORY \\

&#x20; --manifest-sha256 COLLECTION\_MANIFEST\_SHA256 \\

&#x20; --dry-run

```



실제 업로드에는 --dry-run을 빼고 --namenode-url과 --hdfs-user를 지정한다.

검증에 사용한 WebHDFS 주소는 격리 Docker 네트워크 내부의

http://namenode:9870이며 사용자명은 hadoop이다.



WebHDFS의 DataNode 리다이렉트 주소에도 접근할 수 있는 환경에서 실행한다.

호스트에서 NameNode에 연결된다는 사실만으로 업로드 가능을 판단하지 않는다.



업로드는 Lock 획득, 임시 경로 저장, 원본 바이트 재조회 비교,

최종 경로 확정, 최종 비교, Lock 해제 순서로 진행한다.

기존 목적지가 있으면 재적재를 거부한다.



\## 정제 모듈과 후속 연결



\- job\_dates.py: 명시적 기준일에 따른 날짜 판정

\- job\_career.py: 원본 경력 문구와 숫자 범위 대조

\- job\_sections.py: 자격요건·우대사항 구역 분리

\- job\_skills.py: 구역별 기술 검출과 보수적인 검토 대상 표시



기술 사전은 data/config/skills.yaml을 기준으로 한다.

별칭·대소문자·중첩 매칭 정책을 임의로 변경하지 않는다.

부정·OR 처리는 지원하는 표현에 한정되며 완전한 자연어 의미 해석이 아니다.

미등록 기술과 미지원 별칭은 자동으로 관계를 생성하지 않는다.



현재 공통 정제 모듈을 합성 Raw용 Spark 작업에 연결하는 단계는 미완료다.

배치별 Parquet 저장·재실행 보호, Airflow 연결, 서비스 임포터도 후속 작업이다.

기존 jobs\_daily.py의 제목 기반 스킬 추출과 overwrite 저장을

신규 구역별 추출·배치 보호 구현으로 간주하지 않는다.
