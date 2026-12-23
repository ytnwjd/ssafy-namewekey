# WeKey 스킬 사전 Output Report

## MR !26 최종 사용자 환경 검증

이 절을 최종 판정 기준으로 사용한다. 이전 작업 환경의 보조 실행과 BLOCKED 판정은 아래 [이전 기록 요약](#이전-기록-요약)에 정리했다. 이번 문서 작업에서는 사용자 실행 로그와 저장소를 대조했으며 테스트를 다시 실행하지 않았다. 표의 로그 파일은 사용자 로컬 실행 로그이며 저장소에 포함하지 않는다.

### 실제 실행 결과

| 검증 | 사용자 실행 결과 | 로그 |
| --- | --- | --- |
| 스킬 사전·Validator | 기술 130개, 별칭 361개, strict 37개, non-strict 93개, 정규화 충돌 0건. unittest 17/17 PASS | `mr26_step01_validation.txt`, `mr26_step01_retry.txt` |
| Java·PySpark | 사전 패턴 Java 컴파일 130/130, PySpark 12/12. 실제 운영 매처와 `load_skills` import, 조사 26개 및 매칭 범위에서 조사 제외, 기사별 중복 집계 방지 검증 | `mr26_step01_validation.txt` |
| PySpark 보완 검증 | RV-AC05·RV-AC09 대상 2/2 PASS, 42.336초, `TEST_EXIT_CODE=0`. 기존 PySpark 12/12 실행과 별도 | `mr26_step08_supplementary.txt` |
| PostgreSQL | 격리 스킬 집계·저장 테스트 1/1, 40.296초 | `mr26_step02_postgres.txt` |
| 뉴스 배치 | 격리 회귀 테스트 5/5, 53.350초 | `mr26_step03_news_regression.txt` |
| PDF 통합 | 최종 종료 코드 0. PDF 재시도, 기존 파일 보존, DB 롤백, 동일 입력 재실행 멱등성 확인 | `mr26_step04_retry.txt` |
| 전체 Data | 331개 수집, **315 PASS · 0 FAIL · 16 SKIP**, 하위 사례 153 PASS, 7.37초, 종료 코드 0 | `mr26_step05_retry.txt` |

전체 Data 환경은 Python 3.10.16, pytest 9.2.0, feedparser 6.0.14, confluent-kafka 2.16.2다. `RUN_DB_TESTS=1`과 테스트 DB 접속 정보가 설정되지 않아 `test_repository_integration.py` 12개, `test_seed.py` 4개가 SKIP됐다. 이 16개는 PASS 수에 포함하지 않았으며 격리 스킬 집계 검증과도 별개다.

### 환경 문제와 해결 이력

- 읽기 전용 마운트에서 `TemporaryDirectory` 생성이 실패했다. 쓰기 가능한 컨테이너 임시 디렉터리로 복사한 뒤 Validator 17/17을 확인했다.
- PDF 통합 첫 실행은 fixture의 DAG가 Paused인 상태에서 타임아웃됐다. 신규 격리 환경에서 DAG를 활성화해 재검증했고, 종료 코드 0을 확인한 뒤 DAG를 Paused로 복원했다.
- 전체 Data 첫 수집은 `feedparser`와 `confluent-kafka` 부재로 수집 오류 4건을 기록했다. 기존 `requirements.txt`에 선언된 패키지를 임시 컨테이너에 설치해 재실행했다. 기존 이미지와 소스 코드는 유지됐다.
- 사용자 정리 로그 `mr26_step06_cleanup.txt` 기준으로 테스트 전용 Compose 프로젝트 3개와 컨테이너 14개를 정지했다. 실행 중인 테스트 컨테이너는 0개이며 테스트 볼륨 9개와 네트워크 7개를 보존했다. 기존 실행 컨테이너 3개를 유지했고 Docker 리소스 삭제는 없었다.
- 보완 검증에서 hostname 이름 해석 실패, `NativeCodeLoader`의 내장 Java 구현 사용, `MacAddressUtil`의 임의 바이트 사용, `SparkStringUtils`의 실행 계획 출력 잘림, 닫히지 않은 소켓 `ResourceWarning`이 기록됐다. 모두 테스트 성공과 종료 코드 0을 막지 않은 비치명적 경고다.

### 판정 요약과 정정

이번에 제공된 FB·RV 확정 정의 62개를 최종 기준으로 적용했다. 이전 FB·RV 표와 BLOCKED 판정은 당시 번호 대응과 실행 환경의 기록이며, 현재 인수 조건 번호 체계와 최종 판정에는 아래 두 표만 사용한다.

| 집합 | PASS | 조건부 PASS | FAIL | BLOCKED | NOT RUN |
| --- | ---: | ---: | ---: | ---: | ---: |
| FB-AC01~25 | 25 | 0 | 0 | 0 | 0 |
| RV-AC01~37 | 37 | 0 | 0 | 0 | 0 |
| 합계 | **62** | **0** | **0** | **0** | **0** |

RV-AC05와 RV-AC09는 직접 실행 근거가 없어 이전에 NOT RUN으로 기록했다. 사용자 환경의 보완 검증 2/2 통과에 따라 두 항목을 PASS로 갱신했다. D01 A안 승인에 따른 RV-AC18 PASS를 유지했다. Data 테스트는 기존 315 PASS, 16 SKIP, 하위 사례 153 PASS이며 SKIP은 PASS 집계에서 제외했다.

### FB 최종 판정

| ID | 인수 조건 | 판정 | 검증 근거 |
| --- | --- | --- | --- |
| FB-AC01 | Strict 37개 공식 명칭 등록 | PASS | test_strict_official_names에서 37개 공식명의 별칭 등록 확인 |
| FB-AC02 | 누락 공식 별칭 27개 추가 | PASS | 기준 HEAD 9270186의 YAML과 비교해 누락 공식명 27개 추가 확인 |
| FB-AC03 | 기존 별칭 보존 및 총 361개 | PASS | 기준 YAML의 기존 334개 값·순서 보존 및 최종 361개 확인 |
| FB-AC04 | 기존 스킬 130개 유지 | PASS | CLI와 출시 목록 테스트에서 기존 108개·분리 22개 확인 |
| FB-AC05 | category, roles, parent, is_strict 유지 | PASS | 기준 YAML과 비별칭 필드 대조. strict 37개·non-strict 93개 유지 |
| FB-AC06 | 정규화 및 검색 충돌 0건 | PASS | Validator 정규화 중복 검사와 CLI 검색 충돌 0건 |
| FB-AC07 | Strict 공식 명칭 대소문자 구분 | PASS | PySpark에서 공식명 37개 양성과 미등록 대소문자 변형 음성 확인 |
| FB-AC08 | Strict 전체 별칭 대소문자 구분 | PASS | 공통 패턴의 기술별 대안 전체에 동일 플래그 적용. Spring Framework·Docker Engine 변형 차단 |
| FB-AC09 | Non-strict 대소문자 무관 매칭 | PASS | PySpark의 pOsTgReS·pYtHoN·PYTHON3 사례 통과 |
| FB-AC10 | is_strict 누락 시 하위 호환 | PASS | test_loader_missing_flag_and_invalid_types에서 누락 필드와 sAmPlE 매칭 확인 |
| FB-AC11 | 잘못된 is_strict 타입 거부 | PASS | 같은 테스트에서 문자열·정수·null·리스트·매핑을 ValueError로 거부 |
| FB-AC12 | C++, C#, .NET 및 경계 처리 | PASS | test_punctuation_boundaries에서 C++·C#·.NET 및 접두 경계 확인 |
| FB-AC13 | 동일 기사·스킬 중복 집계 방지 | PASS | test_repeated_skill_counts_once_per_article에서 RAG를 전체·기업 각각 1회 집계 |
| FB-AC14 | 중복 매칭 및 한계 명시 | PASS | Spring Data JPA·React Native·Docker Compose의 복수 매칭 및 원인을 Preview 결과에 기록 |
| FB-AC15 | ROLES·CATEGORIES 관리 기준 문서화 | PASS | README와 Validator 주석에 Backend 모델·직군 시드·YAML·테스트 정합성 기준 기록 |
| FB-AC16 | Validator 100자 초과 코드 수정 | PASS | 기존 Git 검토에서 4줄 정리 및 100자 초과 줄 0개 확인 |
| FB-AC17 | 한글 Docstring 적용 | PASS | Validator·로더·공통 매처 및 Spark·PostgreSQL 검증 스크립트의 한국어 docstring 확인 |
| FB-AC18 | 후속 개선 사항 분리 | PASS | README와 아래 후속 절에서 Longest Match·문맥·계층 정책 등을 후속으로 분리 |
| FB-AC19 | Output Report 최종 갱신 | PASS | 사용자 결과·D01 승인·확정 인수 조건과 이전 기록 요약을 이 보고서에 반영 |
| FB-AC20 | Validator 전체 단위 테스트 | PASS | mr26_step01_retry.txt의 Validator unittest 17/17 통과 |
| FB-AC21 | Java 정규식 130개 컴파일 | PASS | mr26_step01_validation.txt의 test_all_patterns_compile_in_java에서 130개 통과 |
| FB-AC22 | 실제 Spark rlike 검증 | PASS | 운영 로더를 import한 사용자 PySpark 스크립트 12/12와 rlike 양성·음성 사례 통과 |
| FB-AC23 | 격리 PostgreSQL 통합 검증 | PASS | mr26_step02_postgres.txt의 실제 사전 집계·저장 테스트 1/1 |
| FB-AC24 | 뉴스 배치 회귀 검증 | PASS | mr26_step03_news_regression.txt의 격리 뉴스 배치 5/5 |
| FB-AC25 | Git Diff 및 변경 범위 검증 | PASS | git diff와 작업 트리 확인, 이번 변경은 보고서 한 파일이며 git diff --check 통과 |

### RV 최종 판정

| ID | 인수 조건 | 판정 | 검증 근거 |
| --- | --- | --- | --- |
| RV-AC01 | C 단독 별칭 매칭 | PASS | PySpark와 기존 Preview에서 C가 c로 매칭 |
| RV-AC02 | C++에서 C 오탐 방지 | PASS | PySpark와 Preview에서 C++는 cpp만 매칭 |
| RV-AC03 | C#에서 C 오탐 방지 | PASS | PySpark와 Preview에서 C#은 csharp만 매칭 |
| RV-AC04 | C언어·C 언어 매칭 유지 | PASS | Preview의 C언어와 PySpark의 C언어를·C 언어로 확인 |
| RV-AC05 | C·C++·C# 독립 언급 집계 | PASS | 보완 테스트 `test_independent_c_family_mentions_count_once_per_article` 통과. 운영 `aggregate`에서 제목과 요약에 반복된 C·C++·C#을 전체 및 기업별 기사 수 1건, 기술별 `c`·`cpp`·`csharp` 각각 1건으로 집계 |
| RV-AC06 | CPU·xC++ 경계 처리 | PASS | Preview에서 CPU·xC++ 모두 빈 결과, Spark에서 xC++ 차단 |
| RV-AC07 | 허용 조사 26개 검증 | PASS | test_each_particle_and_unconsumed_match_span에서 영문·한글·혼합 각각 26개 검증 |
| RV-AC08 | 영문 별칭 뒤 조사 허용 | PASS | PySpark에서 React를 포함한 문장과 Python 뒤 조사 26개를 검증 |
| RV-AC09 | C++로·C#을·.NET으로 매칭 | PASS | 보완 테스트 `test_symbol_aliases_with_korean_particles` 통과. 실제 Spark `rlike`에서 C++로·C#을·.NET으로가 각각 `cpp`·`csharp`·`dotnet`만 매칭되며, `regexp_extract`에서 .NET으로의 매칭 구간이 .NET임을 확인 |
| RV-AC10 | 조사 뒤 공백·문장부호·문장 끝 허용 | PASS | 조사 뒤 공백이 있는 문장, 느낌표가 있는 구간 검사, 파이썬은 문자열 끝 매칭 확인 |
| RV-AC11 | 조사 뒤 문자·숫자·밑줄 차단 | PASS | 파이썬은하수·리액트를2·리액트를_사용 미매칭 |
| RV-AC12 | 모든 별칭의 일반 단어 내부 부분 매칭 방지 | PASS | 공통 Unicode 경계와 Python개발자·파이썬개발자·쿼리DSL도구·ReactNative의 짧은 별칭 차단 |
| RV-AC13 | 복합 별칭 뒤 조사 처리 | PASS | C 언어로, 스프링 부트에서, Spring Data JPA로 사례 검증 |
| RV-AC14 | Strict 대소문자 정책 유지 | PASS | 공식명 37개와 변형 회귀 및 react를 사용합니다 차단 검증 |
| RV-AC15 | Non-strict 대소문자 정책 유지 | PASS | pOsTgReS·pYtHoN과 Python 조사 사례 통과 |
| RV-AC16 | 한글·혼합 별칭 조사 처리 | PASS | 파이썬으로·리액트를·C언어를·오픈CV를 및 쿼리DSL 조사 사례 확인 |
| RV-AC17 | 매칭 범위에서 조사 제외 | PASS | Java matcher와 Spark regexp_extract의 영문·한글·혼합 78개 구간에서 별칭만 반환 |
| RV-AC18 | 매칭 함수 모듈 분리 | PASS | D01 A안 사용자 승인. data/spark/jobs/skill_matcher.py 배치와 운영 로더 import 확인 |
| RV-AC19 | Spark·Django·DB 의존성 없음 | PASS | 분리한 매처는 표준 라이브러리 re만 import |
| RV-AC20 | 기존 load_skills 인터페이스 유지 | PASS | 운영 load_skills(path)가 기존 slug→Java 정규식 매핑을 반환하고 130개 로드 |
| RV-AC21 | 기존 Fixture 및 입력 계약 유지 | PASS | 기존 fixture 보존, 누락 strict 필드와 빈 파일·주석·빈 목록 검증 이력 및 뉴스 배치 5/5 |
| RV-AC22 | 실제 Spark 모듈 Import | PASS | mr26_step01_validation.txt에서 실제 skill_matcher와 news_daily.load_skills를 import한 테스트 12/12 |
| RV-AC23 | Java 정규식 130개 검증 | PASS | 사용자 PySpark 테스트의 실제 JVM Pattern.compile에서 사전 패턴 130개 통과 |
| RV-AC24 | 실제 Spark rlike 매칭 | PASS | 사용자 PySpark 12/12 및 JVM Spark SQL의 전체 매칭 집합 304건 검증 |
| RV-AC25 | 기사별 동일 스킬 1회 집계 | PASS | PySpark에서 제목·요약의 반복 RAG를 전체·기업별 각각 1회 집계 |
| RV-AC26 | PostgreSQL Top N 집계 검증 | PASS | mr26_step02_postgres.txt에서 Top 10, 순서, DB 저장 결과 및 멱등성 검증 |
| RV-AC27 | 기존 Preview 25개 비교 검증 | PASS | 원본 입력과 기대값으로 수정 전후 비교 완료. 수정 후 18 PASS·7 MISMATCH, FP 7·FN 1 |
| RV-AC28 | 사전 데이터 수량 유지 | PASS | YAML SHA-256 유지 확인과 기술 130개·별칭 361개·strict 37개 검증 |
| RV-AC29 | FB 인수 조건 번호 및 근거 정정 | PASS | 확정 정의 25개로 FB 최종 표의 번호와 근거를 정정 |
| RV-AC30 | Data·뉴스·PDF 회귀 검증 | PASS | 사용자 Data 315 PASS·16 SKIP·0 FAIL, 뉴스 배치 5/5, PDF 재검증 종료 코드 0. SKIP은 PASS에서 제외 |
| RV-AC31 | 문서 및 Output Report 갱신 | PASS | README 이력을 보존하고 최종 근거·설계 승인·인수 조건을 이 보고서에 반영 |
| RV-AC32 | Git Diff 및 변경 범위 확인 | PASS | 작업 트리와 git diff --check 확인, 이번 수정은 Output Report에 한정 |
| RV-AC33 | 한글 별칭 뒤 조사 26개 검증 | PASS | PySpark 구간 테스트에서 파이썬과 조사 26개를 각각 검증 |
| RV-AC34 | 혼합 별칭 조사 처리 | PASS | 쿼리DSL의 조사 26개 및 오픈CV를 사례 확인 |
| RV-AC35 | 미지원 복합 조사 차단 | PASS | 파이썬으로부터·Python으로부터·쿼리DSL에서부터 차단 |
| RV-AC36 | 모든 별칭의 왼쪽 경계 유지 | PASS | 초보Python은·초보파이썬·초보쿼리DSL을 및 숫자·밑줄 접두 차단 |
| RV-AC37 | 신규 오탐 회귀 검증 | PASS | 파이썬은하수·리액트개발·리액트를2·리액트를_사용 차단, 표면형 충돌 한계 기록 |

### 설계 차이와 후속 범위

최초 설계 경로는 `data/common/skill_matcher.py`였다. 실제 구현은 표준 라이브러리만 사용하는 독립 모듈을 `data/spark/jobs/skill_matcher.py`에 두고 기존 Spark 실행·마운트 경로에서 불러온다. D01 A안의 최종 사용자 승인에 따라 현재 배치를 확정했으며, 코드와 실행 환경은 기존 상태를 유지했다. 공통 모듈 배치와 재사용 구조는 공고 요구 스킬 추출을 구현할 때 후속 작업으로 재검토한다.

Preview 25개의 결과인 18 PASS, 7 MISMATCH, FP 7, FN 1은 고정된 예제의 결과다. 실제 서비스 정확도나 실제 기사·공고의 Precision, Recall, F1을 추정하는 근거로 사용하지 않는다.

이번 MR의 범위 밖 항목은 Longest Match 우선 정책, Parent 기반 중복 집계와 상위 기술 확장, 문맥 기반 기술 탐지, 미등록 별칭 추가, 복합 조사와 형태소 분석, Django 스킬 사전 DB 동기화, 스킬 검색 API, 실제 공고 요구 스킬 추출, Data Ruff 설정, 운영 DB 및 GMS 통합 검증이다. 이 중 Django 스킬 사전 동기화(`sync_skills`), 스킬 검색 API(`GET /api/v1/skills/`), 공고 요구 스킬 추출(`data/common/job_skills.py`)은 이후 별도 작업으로 구현했다.

## 이전 기록 요약

최종 판정 이전에는 Docker 엔진 접근 거부, `pytest`·`psycopg` 부재 등으로 일부 검증을 실행하지 못한 작업 환경이 있었다. 그 환경의 FB 판정(19 PASS·6 BLOCKED)과 RV 판정의 BLOCKED 항목은 위 [MR !26 최종 사용자 환경 검증](#mr-26-최종-사용자-환경-검증)의 사용자 환경 재실행으로 모두 대체됐다. 현재 판정은 FB 25 PASS, RV 37 PASS다.

이전 기록에는 "`is_strict`는 Spark에서 쓰지 않는다"는 서술이 있었으나 MR !26 피드백 이후에는 해당하지 않는다. 현재 `data/spark/jobs/skill_matcher.py`의 `build_alias_pattern`은 `is_strict`가 참이면 대소문자를 구분하고, 거짓이면 `(?iu)` 플래그로 대소문자를 무시하는 Java 정규식을 만든다.

사전 데이터 변경 이력(별칭 291개 → 334개 → 361개, strict 39개 → 37개)과 세부 매칭 사례는 Git 이력의 이전 버전 보고서에서 확인한다. 아래 R12는 실제 사전을 Spark와 PostgreSQL에서 함께 검증한 절차로, 지금도 그대로 재현할 수 있어 남겨 둔다.

## R12 실제 사전 통합 검증

사용자 로컬 실행 로그 `skill_dictionary_r12_preflight.txt`와 `skill_dictionary_r12_integration.txt`(저장소 미포함)를 확인했다. 프로젝트 `wekey-skill-dictionary-r12-1796239610-1449`에서 Compose Config와 R12 종료 코드는 모두 **0**이었다. `test_full_dictionary_with_postgres` 한 메서드가 아래 15개 인수 조건을 검사했고, 로그는 `Ran 1 test in 16.079s`와 `OK`를 기록했다.

실제 로더와 운영 `read_articles`, `read_company_terms`, `aggregate`, `lock_date`, `input_counts`, `save`를 Spark `local[2]`와 격리 PostgreSQL 16.16에서 실행했다. 초기화 로그에서 합성 기사 6개, 기업 5개, 연결 6개 적재와 기존 `003_news_stat_daily.sql`의 테이블·인덱스 생성을 확인했다.

전용 내부 네트워크 `wekey-skill-dictionary-r12-1796239610-1449_default`와 전용 볼륨 `wekey-skill-dictionary-r12-1796239610-1449_dictionary-pg`가 생성됐다. 전후 목록에서 기존 컨테이너 ID와 실행 상태가 유지됐다. 검증 컨테이너는 `Exited (0)`였고, PostgreSQL 테스트 컨테이너는 테스트 종료 후에도 `Up (healthy)`로 남았다.

| 로그 경고 | 관찰 결과 |
| --- | --- |
| `NativeCodeLoader` | 네이티브 Hadoop 라이브러리를 불러오지 못해 내장 Java 구현으로 실행 |
| `SparkStringUtils` | 크기가 큰 Spark 실행 계획의 로그 문자열이 잘림 |
| `ResourceWarning` | Python의 닫히지 않은 루프백 소켓 경고 3건. 소켓 수명 점검은 후속 |
| PostgreSQL 초기화 | `initdb`의 로컬 연결 `trust` 인증 경고. 초기화용 임시 서버가 종료된 뒤 PostgreSQL 16.16이 정상 기동 |

이 경고가 기록된 실행에서 모든 assertion이 통과했고 종료 코드는 0이었다.

| ID | 판정 | 검증 내용 및 현재 증거 |
| --- | --- | --- |
| R12-01 | PASS | preflight의 실제 `config/skills.yaml` bind와 `read_only: true`, 컨테이너의 `os.statvfs(dictionary).f_flag & os.ST_RDONLY` 확인 |
| R12-02 | PASS | 실제 `news_daily.load_skills(dictionary)` 결과에 `len(skills) == 130` 확인 |
| R12-03 | PASS | `run_day`에서 입력 건수 `(6, 6, 5)` 확인 후 JDBC 기사에 운영 Spark 집계를 실행하고 전체 기사 수 6 확인 |
| R12-04 | PASS | 각 기업의 정확한 `top_skills` 비교에서 11의 한글 `파이썬`과 22의 영문 `PyTHon PYTHON3`를 각각 `python`으로 확인 |
| R12-05 | PASS | 기업 11에 `cpp`, `csharp`, `dotnet` 존재, 접두 문자가 붙은 음성 기사를 포함한 기업 22의 정확한 목록에는 세 slug가 없음 |
| R12-06 | PASS | Java 계열 두 slug 중 기업 11에는 `java`만, 기업 22에는 `javascript`만 포함 |
| R12-07 | PASS | 반복 별칭이 있는 기업 11·22에서 `python` 각각 1건, 전체 `python` 2건 확인 |
| R12-08 | PASS | 기업 33의 Docker Compose 단독 기사에서 `docker`와 `docker-compose` 각각 1건 확인 |
| R12-09 | PASS | 기업 44의 React.js와 React Native 독립 언급에서 `react`와 `react-native` 각각 1건 확인 |
| R12-10 | PASS | 전체와 기업 5개의 기사 수 맵, 각 행의 카테고리 수·빈 키워드 및 기업별 스킬 목록 비교 |
| R12-11 | PASS | 기업 55의 후보 목록과 전체 `top_skills` 정확 비교. Python 2건 우선, 나머지 동률은 slug 오름차순, 전체 10개 |
| R12-12 | PASS | 운영 `save` 커밋 후 별도 DB 연결의 `stored(day)` 결과가 메모리 집계와 동일. 마이그레이션 적용은 초기화 로그로 확인 |
| R12-13 | PASS | 같은 날짜의 `run_day(DAY, (6, 6, 5))` 재실행 논리 결과 동일, 빈 날짜 저장 결과 유지 |
| R12-14 | PASS | `run_day(EMPTY_DAY, (0, 0, 0))`에 전체 1행, 모든 카테고리 0, 빈 스킬·키워드 목록 저장 및 확인 |
| R12-15 | PASS | `assert_fixture()`로 전용 DB·사용자·표식 12·GMS 비활성화 확인. Compose 설정과 로그에서 내부 네트워크·전용 볼륨·호스트 포트 미공개, 기존 컨테이너 ID와 상태 유지 확인 |

## R12 Git Bash 실행

Docker 엔진 접근이 허용된 Git Bash에서 실행한다. 로컬에 `postgres:16`과 `wekey-airflow-batch:2.10.5` 이미지가 준비되어 있어야 한다. 매 실행마다 새 Compose 프로젝트 이름을 사용한다. 검증 컨테이너의 종료 코드를 확인하고, PostgreSQL 서비스 상태는 `ps -a`에서 별도로 확인한다. 사용자 실행에서 PostgreSQL은 Healthy 상태로 계속 실행됐다.

```bash
# 저장소 루트에서 실행한다
export COMPOSE_DISABLE_ENV_FILE=1
project="wekey-skill-dictionary-r12-$(date +%s)-$$"
printf 'R12 project: %s\n' "$project"
compose=(docker compose -p "$project" -f data/tests/batch/compose.skill-dictionary.yml)
"${compose[@]}" config --quiet &&
  "${compose[@]}" up --no-build --pull never --exit-code-from verify-dictionary verify-dictionary
rc=$?
printf 'R12 exit=%s\n' "$rc"
"${compose[@]}" ps -a
```

기대 결과는 `test_full_dictionary_with_postgres ... ok`와 종료 코드 0이다. 새 프로젝트는 `wekey-skill-regression`과 독립적이며 PostgreSQL 포트를 호스트에 공개하지 않는다.
