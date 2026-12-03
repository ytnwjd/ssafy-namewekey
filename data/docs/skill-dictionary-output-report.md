# WeKey 스킬 사전 Output Report

## MR !26 최종 사용자 환경 검증

이 절을 최종 판정 기준으로 사용한다. 아래의 Codex 보조 실행, BLOCKED 판정과 이전 매핑은 당시 환경의 이력으로 보존한다. 이번 문서 작업에서는 사용자 실행 로그와 저장소를 대조했으며 테스트를 다시 실행하지 않았다.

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

이번에 제공된 FB·RV 확정 정의 62개를 최종 기준으로 적용했다. 문서 하단에 보존한 이전 FB·RV 표와 BLOCKED 판정은 당시 번호 대응과 실행 환경을 담은 역사 기록이며, 현재 인수 조건 번호 체계 및 최종 판정에는 아래 두 표를 사용한다.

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
| FB-AC13 | 동일 기사스킬 중복 집계 방지 | PASS | test_repeated_skill_counts_once_per_article에서 RAG를 전체·기업 각각 1회 집계 |
| FB-AC14 | 중복 매칭 및 한계 명시 | PASS | Spring Data JPA·React Native·Docker Compose의 복수 매칭 및 원인을 Preview 결과에 기록 |
| FB-AC15 | ROLESCATEGORIES 관리 기준 문서화 | PASS | README와 Validator 주석에 Backend 모델·직군 시드·YAML·테스트 정합성 기준 기록 |
| FB-AC16 | Validator 100자 초과 코드 수정 | PASS | 기존 Git 검토에서 4줄 정리 및 100자 초과 줄 0개 확인 |
| FB-AC17 | 한글 Docstring 적용 | PASS | Validator·로더·공통 매처 및 Spark·PostgreSQL 검증 스크립트의 한국어 docstring 확인 |
| FB-AC18 | 후속 개선 사항 분리 | PASS | README와 아래 후속 절에서 Longest Match·문맥·계층 정책 등을 후속으로 분리 |
| FB-AC19 | Output Report 최종 갱신 | PASS | 사용자 결과·D01 승인·확정 인수 조건과 역사 이력을 이 보고서에 반영 |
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
| RV-AC04 | C언어C 언어 매칭 유지 | PASS | Preview의 C언어와 PySpark의 C언어를·C 언어로 확인 |
| RV-AC05 | CC++C# 독립 언급 집계 | PASS | 보완 테스트 `test_independent_c_family_mentions_count_once_per_article` 통과. 운영 `aggregate`에서 제목과 요약에 반복된 C·C++·C#을 전체 및 기업별 기사 수 1건, 기술별 `c`·`cpp`·`csharp` 각각 1건으로 집계 |
| RV-AC06 | CPUxC++ 경계 처리 | PASS | Preview에서 CPU·xC++ 모두 빈 결과, Spark에서 xC++ 차단 |
| RV-AC07 | 허용 조사 26개 검증 | PASS | test_each_particle_and_unconsumed_match_span에서 영문·한글·혼합 각각 26개 검증 |
| RV-AC08 | 영문 별칭 뒤 조사 허용 | PASS | PySpark에서 React를 포함한 문장과 Python 뒤 조사 26개를 검증 |
| RV-AC09 | C++로C#을.NET으로 매칭 | PASS | 보완 테스트 `test_symbol_aliases_with_korean_particles` 통과. 실제 Spark `rlike`에서 C++로·C#을·.NET으로가 각각 `cpp`·`csharp`·`dotnet`만 매칭되며, `regexp_extract`에서 .NET으로의 매칭 구간이 .NET임을 확인 |
| RV-AC10 | 조사 뒤 공백문장부호문장 끝 허용 | PASS | 조사 뒤 공백이 있는 문장, 느낌표가 있는 구간 검사, 파이썬은 문자열 끝 매칭 확인 |
| RV-AC11 | 조사 뒤 문자숫자밑줄 차단 | PASS | 파이썬은하수·리액트를2·리액트를_사용 미매칭 |
| RV-AC12 | 모든 별칭의 일반 단어 내부 부분 매칭 방지 | PASS | 공통 Unicode 경계와 Python개발자·파이썬개발자·쿼리DSL도구·ReactNative의 짧은 별칭 차단 |
| RV-AC13 | 복합 별칭 뒤 조사 처리 | PASS | C 언어로, 스프링 부트에서, Spring Data JPA로 사례 검증 |
| RV-AC14 | Strict 대소문자 정책 유지 | PASS | 공식명 37개와 변형 회귀 및 react를 사용합니다 차단 검증 |
| RV-AC15 | Non-strict 대소문자 정책 유지 | PASS | pOsTgReS·pYtHoN과 Python 조사 사례 통과 |
| RV-AC16 | 한글혼합 별칭 조사 처리 | PASS | 파이썬으로·리액트를·C언어를·오픈CV를 및 쿼리DSL 조사 사례 확인 |
| RV-AC17 | 매칭 범위에서 조사 제외 | PASS | Java matcher와 Spark regexp_extract의 영문·한글·혼합 78개 구간에서 별칭만 반환 |
| RV-AC18 | 매칭 함수 모듈 분리 | PASS | D01 A안 사용자 승인. data/spark/jobs/skill_matcher.py 배치와 운영 로더 import 확인 |
| RV-AC19 | SparkDjangoDB 의존성 없음 | PASS | 분리한 매처는 표준 라이브러리 re만 import |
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
| RV-AC30 | Data뉴스PDF 회귀 검증 | PASS | 사용자 Data 315 PASS·16 SKIP·0 FAIL, 뉴스 배치 5/5, PDF 재검증 종료 코드 0. SKIP은 PASS에서 제외 |
| RV-AC31 | 문서 및 Output Report 갱신 | PASS | 피드백 문서와 README 이력을 보존하고 최종 근거·설계 승인·인수 조건을 이 보고서에 반영 |
| RV-AC32 | Git Diff 및 변경 범위 확인 | PASS | 작업 트리와 git diff --check 확인, 이번 수정은 Output Report에 한정 |
| RV-AC33 | 한글 별칭 뒤 조사 26개 검증 | PASS | PySpark 구간 테스트에서 파이썬과 조사 26개를 각각 검증 |
| RV-AC34 | 혼합 별칭 조사 처리 | PASS | 쿼리DSL의 조사 26개 및 오픈CV를 사례 확인 |
| RV-AC35 | 미지원 복합 조사 차단 | PASS | 파이썬으로부터·Python으로부터·쿼리DSL에서부터 차단 |
| RV-AC36 | 모든 별칭의 왼쪽 경계 유지 | PASS | 초보Python은·초보파이썬·초보쿼리DSL을 및 숫자·밑줄 접두 차단 |
| RV-AC37 | 신규 오탐 회귀 검증 | PASS | 파이썬은하수·리액트개발·리액트를2·리액트를_사용 차단, 표면형 충돌 한계 기록 |

### 설계 차이와 후속 범위

최초 설계 경로는 `data/common/skill_matcher.py`였다. 실제 구현은 표준 라이브러리만 사용하는 독립 모듈을 `data/spark/jobs/skill_matcher.py`에 두고 기존 Spark 실행·마운트 경로에서 불러온다. D01 A안의 최종 사용자 승인에 따라 현재 배치를 확정했으며, 코드와 실행 환경은 기존 상태를 유지했다. 공통 모듈 배치와 재사용 구조는 공고 요구 스킬 추출을 구현할 때 후속 작업으로 재검토한다.

Preview 25개의 결과인 18 PASS, 7 MISMATCH, FP 7, FN 1은 고정된 예제의 결과다. 실제 서비스 정확도나 실제 기사·공고의 Precision, Recall, F1을 추정하는 근거로 사용하지 않는다.

이번 MR의 범위 밖 항목은 Longest Match 우선 정책, Parent 기반 중복 집계와 상위 기술 확장, 문맥 기반 기술 탐지, 미등록 별칭 추가, 복합 조사와 형태소 분석, Django 스킬 사전 DB 동기화, 스킬 검색 API, 실제 공고 요구 스킬 추출, Data Ruff 설정, 운영 DB 및 GMS 통합 검증이다.

## MR !26 추가 설계 결과

모든 등록 별칭에 한국어 조사 경계를 적용했다. 사전 YAML의 SHA-256은 작업 시작 시점과 같고 기술 130개, 별칭 361개, strict 37개 및 parent를 유지했다. `data/spark/jobs/skill_matcher.py`는 Django·Spark에 의존하지 않는 공통 정규식 생성기다. 배치와 격리 테스트가 이미 마운트하는 Spark jobs 폴더에 배치해 기존 로더 import 경로를 유지했다. `news_daily.py`의 입력 검증·빈 입력 계약과 집계 본문은 그대로다.

영문·한글·혼합, 공백·기호 포함 별칭 모두 기존 Unicode 왼쪽 경계와 `PARTICLE_RIGHT_BOUNDARY`를 사용한다. 오른쪽은 기존 단어 경계 또는 허용 조사 하나와 그 뒤의 단어 경계다. 조사 26개를 길이 내림차순·동률 사전순으로 정렬하며, 긍정형 전방 탐색으로 조사 자체는 매칭 구간에서 제외한다. strict는 기존 대소문자 정책을 유지한다. 단독 `C`의 `(?![+#])` 예외로 C++와 C#에 c가 중복 매칭되지 않는다.

등록 별칭인 파이썬·리액트·자바·도커·쿠버네티스·C언어·C 언어·C++·C#은 요청된 조사 결합 예문에서 매칭됐다. `리액트와 뷰`는 react만, `스프링에서 지원합니다`와 `깃으로 버전을 관리합니다`는 빈 결과였다. 단독 `뷰`·`스프링`·`깃`이 현재 사전에 없으므로 세 결과는 조사 처리 결함으로 분류하지 않았다. `오픈CV를`와 `쿼리DSL`의 조사 결합을 별도로 확인했다.

PostgreSQL 테스트는 기존 SQL 데이터 그대로 쓴다. `C++`·`C#`의 c 기대값을 제거했고, 회사 22가 연결된 별도 기사의 `파이썬은`을 포함해 회사 22의 Python 2건, 전체 3건을 기대한다. 전체 Top 10에는 javascript가 다시 포함된다. 이번 환경에서는 해당 DB assertion을 실행하지 못했다.

### 동일한 탐색 25건 재실행

`../skill_matching_preview.sh`의 25개 입력과 의미상 기대값을 읽어 변경 없이 실행했다. 수정 전 수치는 사용자 로그 `../skill_matching_preview.txt`에서 확인했다.

| 구분 | PASS | MISMATCH | FP | FN |
| --- | ---: | ---: | ---: | ---: |
| 수정 전 사용자 실행 | 12 | 13 | 11 | 3 |
| 수정 후 실제 Spark SQL | 18 | 7 | 7 | 1 |

C++·C# 단독 및 문장 네 건에서 c 오탐이 사라졌고, `React를`과 `파이썬은` 두 건의 미탐이 해결됐다. 남은 FP 7건은 `Go to school`의 go, `Spring is coming`의 spring, `Spring Data JPA`의 jpa와 spring, `React Native`의 react, `LLM in international law`의 llm, `Docker Compose`의 docker다. FN 한 건은 strict 대소문자 정책상 미등록 표기인 `I use spring framework`다.

### 실행 증거

| 실제 실행 | 종료 코드 | 결과 |
| --- | ---: | --- |
| `python -B -m common.skill_dictionary`, `python -B -m unittest -v tests.test_skill_dictionary` (`data/`) | 0 / 0 | 130개, 검색 정규화 충돌 0, 단위 테스트 17개 통과 |
| `python -B -m pytest -q -p no:cacheprovider tests` (`data/`) | 1 | `pytest` 부재, 수집 전 차단 |
| `python -B tests/batch/verify_skill_dictionary_spark.py` (`data/`, jobs 경로 설정) | 1 | 실제 모듈 import 중 `psycopg` 부재 |
| 로더 본문과 실제 공통 생성기로 패턴을 생성해 Java 21·Spark 3.5.4에서 로컬 실행 | 0 | 사전 130 패턴과 레거시 1 패턴 컴파일, Java와 Spark 전체 매칭 각 304건, 조사 제외 구간 각 78건, 원본 탐색 25건 |
| R12·기존 배치 격리 Compose `config --quiet` | 0 / 0 | 두 구성 정적 확인 |
| `docker ps -a`, `docker volume ls`, 두 격리 Compose의 `ps -a` | 모두 1 | Docker 엔진 named pipe 접근 거부. R12·기존 뉴스 배치·PDF 실행과 리소스 상태 조회 BLOCKED |

보조 진단에서 생산 로더의 본문은 분리해 읽었고 공통 생성기는 실제 모듈을 import했다. JVM으로 넘긴 패턴은 그대로 사용했다. 저장된 PySpark 러너 전체나 JDBC 집계·저장을 대체하는 근거로 계산하지 않았다.

### RV-AC01~37

기존 FB-AC01~25 표의 판정은 19 PASS, 6 BLOCKED로 유지한다. C 경계와 한글 조사 관련 FB 증거는 위 최신 결과를 우선한다. FB와 RV를 합친 관리 항목은 총 62개다. RV-AC12는 영문 한정에서 영문·한글·혼합 별칭 결합 차단으로, RV-AC13은 복합 별칭 조사 결합으로, RV-AC16은 한글·혼합 조사 결합 정상 탐지로 갱신했다. 나머지 기존 RV 번호의 원문 정의는 작업 트리와 제공 자료에서 찾지 못해, 아래에서는 제공 요구를 기준으로 검증 증거를 번호에 대응했다.

| ID | 판정 | 검증 근거 |
| --- | --- | --- |
| RV-AC01 | PASS | YAML SHA-256 시작 값과 동일 |
| RV-AC02 | PASS | CLI 및 고정 목록 130·361·37과 parent 검증 |
| RV-AC03 | PASS | 공통 생성기를 기존 Spark jobs 마운트로 제공 |
| RV-AC04 | PASS | 영문 판별 함수나 별도 영문 분기 없음 |
| RV-AC05 | PASS | Unicode 문자·숫자·밑줄 경계 유지 |
| RV-AC06 | PASS | 오른쪽 대안 정렬과 26개 집합 확인 |
| RV-AC07 | PASS | Java matcher와 Spark에서 별칭 구간에 조사 미포함 |
| RV-AC08 | PASS | 단독 C는 매칭하고 C++·C#에서는 c 제외 |
| RV-AC09 | PASS | 공식 strict 37개와 다른 대소문자 변형 회귀 |
| RV-AC10 | PASS | non-strict Python과 legacy 누락 필드 회귀 |
| RV-AC11 | PASS | 영문 별칭 조사 26개 각각 실제 엔진 확인 |
| RV-AC12 | PASS | 영문·한글·혼합 별칭의 일반 단어 결합 차단 |
| RV-AC13 | PASS | 복합 별칭 조사 결합 확인. C 언어·Spring Data JPA의 등록 문자열을 사용 |
| RV-AC14 | PASS | C++로·C#을과 단어 경계 회귀 |
| RV-AC15 | PASS | 조사 뒤 숫자·밑줄·문자가 붙으면 차단 |
| RV-AC16 | PASS | 한글 및 혼합 별칭 조사 결합 정상 탐지. 단독 미등록 표현은 별도 기록 |
| RV-AC17 | PASS | JSON 호환 형태의 기존 YAML 로드 및 비불리언 거부 5종 보조 검사 |
| RV-AC18 | PASS | 빈 파일·주석·빈 목록 3종 보조 검사 |
| RV-AC19 | PASS | 사전 Java 정규식 130개 컴파일 |
| RV-AC20 | PASS | 기존 정상·실패 매칭과 신규 사례 포함 Spark SQL 304건 |
| RV-AC21 | PASS | 한글 조사 미등록 전제 분석 및 사전 보존 |
| RV-AC22 | PASS | 탐색 원본 25개 입력·의미 기대값을 그대로 실행 |
| RV-AC23 | PASS | 탐색 18 PASS·7 MISMATCH, FP 7·FN 1과 원인 기록 |
| RV-AC24 | PASS | 사전 unittest 17개 및 CLI |
| RV-AC25 | BLOCKED | 생산 모듈 전체 import와 저장된 PySpark 집계 테스트는 psycopg 부재 |
| RV-AC26 | BLOCKED | Data 전체 pytest는 pytest 부재 |
| RV-AC27 | BLOCKED | 격리 PostgreSQL은 Compose 정적 확인 후 Docker 엔진 접근 거부 |
| RV-AC28 | BLOCKED | 기존 뉴스 배치와 PDF 통합은 엔진 접근 거부 |
| RV-AC29 | PASS | R12 기대값 검토, 기존 fixture 파일 보존 |
| RV-AC30 | PASS | v2 지침·README·Output Report 갱신, 한글 조사 단일 처리 후속에서 제거 |
| RV-AC31 | PASS | 미커밋 기존 변경과 Git 브랜치·HEAD 보존, diff 및 문법 검사 |
| RV-AC32 | BLOCKED | Docker 엔진 권한으로 실행 중 리소스 목록 확인 불가 |
| RV-AC33 | PASS | 한글 별칭 파이썬과 허용 조사 26개를 각각 확인 |
| RV-AC34 | PASS | 혼합 별칭 쿼리DSL에 조사 26개, 오픈CV에 를 결합 확인 |
| RV-AC35 | PASS | 파이썬으로부터·Python으로부터·쿼리DSL에서부터 차단 |
| RV-AC36 | PASS | 초보Python은·초보파이썬·초보쿼리DSL을 및 숫자·밑줄 왼쪽 결합 차단 |
| RV-AC37 | PASS | 파이썬은하수·리액트개발·숫자/밑줄 결합 차단, 표면형 충돌 한계 기록 |

조사와 일반어의 표면형이 같을 때 문맥에 따라 오탐할 수 있다. 예를 들어 붙여 쓴 `Python보다`는 `보다`의 품사나 문장 의도와 관계없이 Python으로 검출된다. 연속·복합 조사, 한국어 형태소 판별, 기술명 문맥 판별, parent 계층 확장 집계, 최장 구간 매칭, 공식명과 안전 별칭의 대소문자 정책 분리, 공고 추출 환경별 Adapter, 실제 뉴스·채용 공고 기반 Precision·Recall·F1은 후속이다. 역사 섹션의 단일 한글 조사 미탐 설명은 당시 정책을 기록한 것이다.

변경 파일은 `data/spark/jobs/skill_matcher.py`, `data/spark/jobs/news_daily.py`, 두 Spark/DB 검증 스크립트, `data/README.md`, `skills-feedback-v2.md`, 이 보고서다. 운영 DB와 외부 API는 호출하지 않았고 브랜치 생성·커밋·푸시·머지·리베이스 및 Docker 리소스 변경은 수행하지 않았다.

## MR !26 피드백 반영

기준 HEAD는 `9270186`, 작업 브랜치는 `feature/data-skill-dictionary`다. 시작 시 추적 파일의 변경은 없었고 기존 미추적 `skills.md`를 보존했다. 아래 R01~R16, AC01~AC32 및 R12의 결과는 당시 계약과 실행 환경의 기록이다. 그 기록의 “`is_strict`는 Spark 미사용”, “공식명 제외” 및 일부 매칭·순위 결과는 이번 피드백 이전 상태를 뜻한다. 이번 변경의 결과는 FB-AC 표에서 별도로 판정한다.

| 변경 파일 | 변경 이유 |
| --- | --- |
| `skills-feedback.md` | 이번 MR의 작업 지침 분리 |
| `data/config/skills.yaml` | 기존 별칭 334개에 공식명 27개 추가, 스킬과 메타데이터 보존 |
| `data/spark/jobs/news_daily.py` | `is_strict` 대소문자 제어, 누락 호환, 비불리언 거부, 후속 TODO |
| `data/common/skill_dictionary.py` | Django 독립 관리 원칙, 한글 docstring, 100자 초과 4줄 정리 |
| `data/tests/test_skill_dictionary.py` | 공식명 및 strict 수 검증, 전체 별칭 361개 확인, 축약형 제외 유지 |
| `data/tests/batch/verify_skill_dictionary_spark.py` | 기존 사례 유지 및 기대값 갱신, strict 양·음성, 호환, 타입, 기사 중복 회귀 추가 |
| `data/tests/batch/verify_skill_dictionary_postgres.py` | C의 새 중첩과 전체 Top 10 기대값 조정, fixture 데이터 보존 |
| `data/README.md`, 이 보고서 | 적용 정책, 관리 원칙, 실행 증거와 후속 범위 기록 |

공식명 추가 27개는 Go, C, Swift, Dart, Rust, Spring, Flask, Express, Hibernate, STOMP, React, Angular, Sass, Vite, Oracle, Spark, Airflow, Hive, Pandas, RAG, Transformers, Azure, Jest, Cypress, Git, Swagger, Playwright다. 최종 기술 130개(기존 108, 분리 22), strict 37개, 일반 93개, 별칭 361개다. Spark는 strict 기술에서 모든 별칭의 대소문자를 구분하며, false 또는 누락은 기존 `(?iu)`를 유지한다. 공통 검증기는 필드 누락을 계속 거부한다.

실제 Spark SQL 전체 집합 비교에서 `Spring Data JPA`는 spring·jpa·spring-data-jpa, `React Native`는 react·react-native로 매칭됐다. GitHub에는 git이 매칭되지 않았다. `RAG`는 매칭되고 영어 `rag`는 제외됐다. 소문자 docker·redux 일반 문구와 `Cisco IOS`는 이전의 오탐이 사라졌다. `LLM in international law`와 등록 철자가 그대로 나타나는 일반어는 여전히 오탐 가능성이 있다. 한국어 조사 결합 미탐도 재현했다.

공식 별칭 `C`와 기존 Unicode 단어 경계를 함께 사용하면 `(C++)`는 c·cpp, `(C#)`는 c·csharp로 매칭된다. `xC++`, `xC#`는 여전히 미매칭이다. 따라서 R12 통합 테스트의 기업 11 기대 목록에 c를 추가했고, 전체 동률 상위 10개에서 javascript가 밀려나는 순위를 반영했다. 기업 22의 javascript 인식 기대값을 유지했다. 두 SQL fixture와 소형 YAML fixture는 그대로다.

### FB-AC01~25

| ID | 판정 | 검증 근거 |
| --- | --- | --- |
| FB-AC01 | PASS | 기준 HEAD·현재 브랜치·초기 추적 상태 확인, `skills.md` 보존, 별도 지침 작성 |
| FB-AC02 | PASS | 기준 YAML 대조와 고정 목록 테스트로 기술 130개 및 기존 108·분리 22 확인 |
| FB-AC03 | PASS | strict true 37·false 93, 기술별 비별칭 필드가 기준 HEAD와 동일 |
| FB-AC04 | PASS | 기존 별칭 334개의 값·순서 보존, 공식명 27개만 정확한 철자로 추가 |
| FB-AC05 | PASS | 별칭 361개, NFC·trim·casefold 중복 거부, 검색 정규화 교차 충돌 0 |
| FB-AC06 | PASS | 실제 JVM 및 Spark SQL에서 strict 공식명 37개 양성 |
| FB-AC07 | PASS | 같은 엔진에서 미등록 대소문자 변형 37개 음성 |
| FB-AC08 | PASS | 명시적 strict 별칭과 PostgreSQL·Python 등 일반 별칭의 대소문자 차이 확인 |
| FB-AC09 | PASS | 레거시 누락 플래그로 생성한 패턴이 Spark SQL에서 혼합 대소문자에 매칭 |
| FB-AC10 | PASS | 로더 본문 진단에서 문자열·정수·null·리스트·매핑 5종 거부, 공통 검증기의 필수 필드 테스트 통과 |
| FB-AC11 | PASS | 사전 130개 패턴을 실제 Java `Pattern.compile`로 컴파일. 레거시 패턴 1개도 별도 컴파일 |
| FB-AC12 | PASS | 실제 Spark SQL에서 C++·C#·.NET·Node.js·Socket.IO 기호 및 접두 경계 확인 |
| FB-AC13 | PASS | Git과 GitHub 경계, Java와 JavaScript 경계 확인 |
| FB-AC14 | PASS | Spring Data JPA, React Native의 중첩과 기존 독립 언급 사례 확인 |
| FB-AC15 | PASS | RAG 양성, 소문자 rag·docker·redux와 Cisco IOS 음성, LLM 잔존 오탐 기록 |
| FB-AC16 | PASS | 안전한 한글 별칭 인식과 조사 결합 미탐, 제외 약어 및 표현 유지 |
| FB-AC17 | BLOCKED | 실제 `aggregate` 중복 검증을 추가했다. 보조 실행에서 Windows PySpark 워커가 EOF로 종료돼 assertion에 도달하지 못했다 |
| FB-AC18 | PASS | 빈 파일·주석만 있는 파일·빈 목록 처리와 기존 스키마·parent 검증 유지 |
| FB-AC19 | PASS | Validator 독립 관리 계약, 100자 이하 정리, 한글 docstring, README·TODO와 후속 범위 검토 |
| FB-AC20 | BLOCKED | 사전 unittest 17개는 통과. 전체 Data 및 기존 배치 pytest는 모듈 부재로 실행 0개 |
| FB-AC21 | BLOCKED | 저장된 PySpark 테스트는 전체 모듈 import 중 `psycopg` 부재로 실행 0개. JVM Spark SQL 보조 검증은 191건 통과 |
| FB-AC22 | BLOCKED | 실제 사전 PostgreSQL 격리 통합은 Compose 정적 검증 성공, Docker 엔진 접근 거부로 실행 0개 |
| FB-AC23 | BLOCKED | 기존 뉴스 배치 및 PDF 통합은 Docker 엔진 접근 거부로 실행 0개 |
| FB-AC24 | BLOCKED | 접근 거부로 현재 컨테이너·볼륨 상태 목록을 수집하지 못함. 기존 fixture·볼륨·서비스를 변경하는 명령은 실행하지 않음 |
| FB-AC25 | PASS | Git diff 공백·작업 범위 확인 및 보고 이력 보존 |

### 이번 실행 증거

| 실행 명령 또는 진단 | 종료 코드 | 결과 |
| --- | ---: | --- |
| `python -B -m common.skill_dictionary` (`data/`) | 0 | `Validated 130 skills (0 potential search collisions)` |
| `python -B -m unittest -q tests.test_skill_dictionary` (`data/`) | 0 | 17개 성공, 실패 0 |
| `python -B -m pytest -q -p no:cacheprovider tests` (`data/`) | 1 | `No module named pytest`, 실행 0 |
| `python -B -m pytest -q -p no:cacheprovider tests/test_batch_window.py tests/test_daily_report.py tests/test_period_compare.py tests/test_commentary.py` (`data/`) | 1 | 같은 의존성 문제, 실행 0 |
| `PYTHONPATH`에 `data/spark/jobs`를 추가하고 `python -B tests/batch/verify_skill_dictionary_spark.py` (`data/`) | 1 | `ModuleNotFoundError: No module named 'psycopg'`, 실행 0 |
| 로더 본문에서 생성한 패턴을 임시 Java 소스로 전달, `java -Djava.io.tmpdir=<temp> -Dfile.encoding=UTF-8 --add-exports=java.base/sun.nio.ch=ALL-UNNAMED -cp "<spark-jars>/*" <temp>/DictionaryReview.java` 실행 | 0 | 사전 130개와 레거시 1개 컴파일, Java 및 실제 Spark SQL에서 고유 문자열 191건 각각 성공, 실패 0 |
| `python -B -`로 실제 `aggregate` 본문과 로컬 PySpark를 호출한 보조 진단 | 1 | Python 워커 EOF로 집계 assertion 미도달 |
| `docker ps -a`, `docker volume ls` | 1 | Docker 설정 읽기와 엔진 named pipe 접근 거부. 시작 상태 목록 조회 BLOCKED |
| `docker compose -p wekey-skill-dictionary-feedback-r12 -f data/tests/batch/compose.skill-dictionary.yml config --quiet` 및 동일 인자의 `ps -a` | 0 / 1 | 정적 설정 통과, 엔진 접근 거부 |
| `docker compose -p wekey-skill-dictionary-feedback-batch -f docker-compose-batch.yml -f tests/batch/compose.fixture.yml config --quiet` (`data/`) 및 동일 인자의 `ps -a` | 0 / 1 | GMS 비활성·fixture 설정 정적 통과, 엔진 접근 거부. 뉴스 및 PDF 미실행 |

이번 런타임은 Windows Python 3.12, PyYAML 6.0.2, Java 21, Spark 3.5.4다. 보조 실행은 운영 로더 함수의 AST를 분리해 실제 PyYAML로 읽고, 생산 패턴을 수정 없이 Spark의 `rlike`에 전달했다. 전체 모듈을 불러오는 테스트나 PostgreSQL 통합 실행을 대신하지 않는다. 재검증에는 Docker 엔진 접근이 가능한 격리 환경과 기존 프로젝트의 `psycopg`·`pytest`가 필요하다. 아래 R12 및 배치 격리 실행 절차를 사용하되 기존 프로젝트와 겹치지 않는 이름으로 실행한다.

후속 과제는 공식명과 안전 별칭의 대소문자 정책 분리, Go/C 문맥 판별, 최장 구간 매칭, 한글 조사 처리, 실제 뉴스·공고 표본의 Precision·Recall·F1 평가다. 이번 변경은 운영 DB·외부 API를 사용하지 않았다. Docker 리소스를 생성·정지·삭제하지 않았고 기존 볼륨을 보존했다.

FB 인수 조건은 PASS 19개, BLOCKED 6개다. 작업 브랜치와 HEAD는 시작과 동일하다. `git status --short --branch`는 추적 파일 8개 수정과 미추적 `skills-feedback.md`·`skills.md`를, `git diff --stat`은 추적 파일 8개를 표시했다. `git diff --check`는 종료 코드 0이었고, 미추적 신규 지침의 공백과 수정한 Python의 문법도 확인했다. 커밋·푸시·머지·리베이스는 없었다.

## 최종 리뷰 R08~R16

| ID | 반영 결과 | 검증 및 남은 사항 |
| --- | --- | --- |
| R08 | `data/README.md`에 실제 130개 사전, 기존 108개·분리 22개 및 SSOT 기록 | 이전 빈 사전 설명 제거 |
| R09 | 일반 검증은 빈 목록 허용, 출시 사전은 고정 목록 130개 검증, 후속 Django 동기화는 빈 입력 거부로 문서화 | 검증 모듈 보존 및 기존 테스트 재실행 PASS |
| R10 | alias 간 충돌 검사 유지, name·slug·alias 검색 순위 및 충돌은 후속 API로 보류 | CLI에서 검색 정규화 교차 충돌 0건 |
| R11 | 전체 사전에서 제외 표현 16개를 `alias_key`로 검사. 기존 slug별 제외·허용 검증 유지 | 수정 후 단위 테스트 16개, 하위 사례 143개 PASS |
| R12 | 전용 Compose와 합성 기사로 실제 130개 사전의 집계·저장 검증 | 사용자 실행에서 1개 통합 테스트가 15개 인수 조건을 모두 통과 |
| R13 | 읽기 전용 마운트의 임시 디렉터리 생성 문제를 쓰기 가능한 컨테이너 임시 경로로 복사해 해결 | 환경 조치 완료 및 사용자 재검증 성공. 테스트의 임시 경로 이식성 개선은 후속 |
| R14 | 사용자 제공 전체 모듈 import·130개 로딩 결과로 AC26 갱신 | PASS, R11 이전 실행 증거 |
| R15 | 사용자 제공 기존 배치·PDF 실행 결과로 AC31 갱신. 이전 차단 및 해결 과정 보존 | PASS, 소형 fixture 기반이며 R12와 별개 |
| R16 | README에 7개 필드, 디렉터리, CLI·테스트, 매칭 한계, fixture별 검증 범위와 후속 작업 기록 | README 및 링크 검토 완료 |

### 변경 파일

| 파일 | 변경 |
| --- | --- |
| [data/README.md](../README.md) | 사전 계약과 검증 범위 문서화 |
| [tests/test_skill_dictionary.py](../tests/test_skill_dictionary.py) | NFC·trim·casefold 기준 전체 사전 제외 별칭 회귀 검사 |
| [tests/batch/compose.skill-dictionary.yml](../tests/batch/compose.skill-dictionary.yml) | 독립 프로젝트, 내부 네트워크, PostgreSQL 및 로컬 Spark 러너 정의 |
| [tests/batch/skill_dictionary.fixture.sql](../tests/batch/skill_dictionary.fixture.sql) | 합성 기사 6개, 기업 5개, 전용 DB 확인용 표식 |
| [tests/batch/verify_skill_dictionary_postgres.py](../tests/batch/verify_skill_dictionary_postgres.py) | 실제 로더·JDBC·Spark 집계·트랜잭션 저장과 결과 조회 검증 |
| 이 보고서 | 사용자 실행 증거, 현재 실행 결과, AC 및 R12 판정 갱신 |

### 사용자 제공 검증 증거

사용자 실행 환경은 Airflow 2.10.5, Python 3.10.16, Java 17, Spark 3.5.4, pytest 9.2.0, PostgreSQL 16이었다. 아래 결과는 R11 변경 전 사용자 실행 기록이다.

| 검증 | 사용자 제공 결과 |
| --- | --- |
| 실제 `news_daily` import 및 실제 사전 로더 | 모듈 import 성공, 기술 130개 로드 |
| 저장된 PySpark 테스트 | 6개 통과, Java 정규식 130개 컴파일, 세부 매칭 111건 |
| 사전 단위 테스트 | 16개 통과, 하위 사례 127개 통과 |
| 기존 배치 단위 테스트 | 46개 통과 |
| 기존 뉴스 배치 통합 | 5개 통과 |
| 기존 PDF 통합 | 시나리오 9개 성공, 최종 종료 코드 0 |

읽기 전용 마운트에서는 `TemporaryDirectory`를 만들 수 없어, 쓰기 가능한 컨테이너 임시 디렉터리로 복사한 뒤 재검증에 성공했다. PDF 검증은 DAG Pause 상태에서 지연됐다. 이전 대기 Run을 종료하고 DAG를 Unpause한 뒤 검증이 성공했다. 이 과정에서 자동 스케줄 Run 1개가 추가로 실행되어 정상 종료됐고, 검증이 끝난 뒤 DAG Pause를 복원했다.

이전 Codex 런타임에서는 `psycopg`·`pytest` 부재와 Docker 파이프 접근 제한이 있었다. 기존 배치의 전체 실행 경로에 대한 현재 AC26·AC31 판정은 위 사용자 실행 증거를 따른다. 실제 130개 사전으로 집계 후 PostgreSQL에 저장하는 검증은 R12에서 별도로 관리한다.

### R11 변경 후 직접 실행

| 실행 명령 | 종료 코드 | 결과 |
| --- | ---: | --- |
| `python -B -m common.skill_dictionary` | 0 | `Validated 130 skills (0 potential search collisions)` |
| `python -B -m unittest -v tests.test_skill_dictionary` | 0 | 16개 통과 |
| 동일 unittest suite에 `TextTestResult.addSubTest` 성공 카운터를 붙여 `python -B -`로 실행 | 0 | 16개 통과, 하위 사례 143개 통과 |
| `docker compose -p wekey-skill-dictionary-r12-preflight -f data/tests/batch/compose.skill-dictionary.yml config --format json` | 0 | 실제 YAML의 읽기 전용 bind, 프로젝트 전용 내부 네트워크·볼륨, 호스트 포트 없음 확인 |
| 같은 프로젝트에서 `docker compose ... ps` | 1 | `permission denied while trying to connect to the docker API at npipe:////./pipe/docker_engine` |

위 표는 R11 변경 직후 Codex의 Python 3.12·PyYAML 6.0.2 환경 실행이다. Docker 파이프 접근 거부로 당시 R12를 로컬에서 실행하지 못했다. 기존 PySpark·배치·PDF 회귀는 R11 이전 사용자 실행이며, R11 이후 사용자가 실행한 별도 R12 결과는 아래에 기록했다.

## R12 실제 사전 통합 검증

사용자 제공 `skill_dictionary_r12_preflight.txt`와 `skill_dictionary_r12_integration.txt`를 확인했다. 프로젝트 `wekey-skill-dictionary-r12-1796239610-1449`에서 Compose Config와 R12 종료 코드는 모두 **0**이었다. `test_full_dictionary_with_postgres` 한 메서드가 아래 15개 인수 조건을 검사했고, 로그는 `Ran 1 test in 16.079s`와 `OK`를 기록했다.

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
cd ~/Desktop/ssafy/wekey-skill-dictionary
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

## 이전 리뷰 R01~R07 기록

| ID | 변경 내용 | 적용 | 변경 파일 | 검증 방법 | 결과 | 미해결 |
| --- | --- | --- | --- | --- | --- | --- |
| R01 | 공식명 복원 및 전체 이름 점검, Swagger 기술 문맥 별칭 | 완료 | `config/skills.yaml`, 두 신규 테스트 파일 | 전체 130개 공식명 대조, 단위·Spark SQL 검증 | PASS | 문맥에 따른 오탐은 아래 표 참조 |
| R02 | 필수 한글 별칭 19개 복원, 선택 후보 검토 | 완료 | `config/skills.yaml`, 두 신규 테스트 파일 | 데이터 단위 테스트, 실제 Spark SQL | PASS | Notion 문서 직접 대조는 이전과 같이 BLOCKED. 이번 리뷰에 제공된 전사 표현 사용 |
| R03 | 명시적 버전과 SCSS·MS SQL 등록 | 완료 | `config/skills.yaml`, 두 신규 테스트 파일 | 데이터 단위 테스트, 실제 Spark SQL | PASS | ES6·Java17의 범용 매칭 정책 보류 |
| R04 | 의미 모호성과 정규식 기호 경계 분리 | 완료 | `config/skills.yaml`, 두 신규 테스트 파일 | 메타데이터 단위 검증, 양·음성 문구 Spark SQL 검증 | PASS | Spark의 문맥 해석과 `is_strict` 소비는 후속 |
| R05 | 중첩·독립 언급·별칭·조사 매칭 사례 확장 | 완료 | `tests/batch/verify_skill_dictionary_spark.py` | JVM Spark 3.5.4 SQL에서 동일 사례와 130개 패턴 실행 | PASS | 저장된 PySpark 러너 실행은 R06에서 별도 BLOCKED |
| R06 | 실제 `news_daily` 전체 import와 로더 호출 | 검증 시도 | `tests/batch/verify_skill_dictionary_spark.py` | 모듈 import, 테스트 진입점, 선언 의존성 및 기존 이미지 조회 | BLOCKED | `psycopg` 부재. JVM 진단은 별도 결과 |
| R07 | 기존 배치 단위·격리 통합 회귀 | 검증 시도 | 보고서 | 기존 `pytest` 명령, 격리 Compose 서비스 설정/접근 확인 | BLOCKED | `pytest` 부재, Docker 엔진 접근 거부 |

변경 경로는 `data/` 기준이다. 두 신규 테스트 파일은 1차 구현에서 추가한 `tests/test_skill_dictionary.py`와 `tests/batch/verify_skill_dictionary_spark.py`다.

## 데이터 변경 전후

- 기술 수는 130 → 130이다. 기존 108개와 신규 22개, 7개 YAML 필드, 모든 slug·name·category·roles·parent를 1차 결과 및 고정 인수 목록과 대조했다. 정규화 후 별칭 중복과 제한적 검색 정규화 교차 충돌은 각각 0건이다.
- 별칭 수는 291 → 334다. 47개를 추가하고 4개를 제거했다. `is_strict: true`는 39개에서 37개로 바뀌었다.
- concept는 REST API 1개다. 기존 `backend/apps/accounts/signup.py`의 `validate_skills`가 `Skill.Category.CONCEPT`를 제외하는 것을 코드에서 확인했다. 가입 기능은 실행하지 않았다.

## 목록

굵게 표시한 항목이 신규 분리 22개다.

| 분류 | 수 | slug |
| --- | ---: | --- |
| language | 15 | `java`, `python`, `javascript`, `typescript`, `kotlin`, `go`, `c`, `cpp`, `csharp`, `swift`, `dart`, `rust`, `scala`, `php`, `sql` |
| backend | 22 | `spring`, `spring-boot`, `spring-security`, `jpa`, `mybatis`, `querydsl`, `django`, `drf`, `fastapi`, `flask`, `nodejs`, `express`, `nestjs`, `dotnet`, `grpc`, `graphql`, `websocket`, **`hibernate`**, **`spring-data-jpa`**, **`aspnet`**, **`socket-io`**, **`stomp`** |
| frontend | 17 | `html`, `css`, `react`, `vue`, `nextjs`, `nuxt`, `angular`, `redux`, `zustand`, `pinia`, `tanstack-query`, `tailwind`, `sass`, `webpack`, `vite`, **`redux-toolkit`**, **`vuex`** |
| mobile | 6 | `android`, `ios`, `flutter`, `react-native`, `jetpack-compose`, `swiftui` |
| database | 9 | `mysql`, `postgresql`, `oracle`, `mariadb`, `mssql`, `mongodb`, `redis`, `elasticsearch`, `dynamodb` |
| messaging | 2 | `kafka`, `rabbitmq` |
| data | 12 | `hadoop`, `spark`, `flink`, `airflow`, `hive`, `dbt`, `bigquery`, `pandas`, `numpy`, `kibana`, **`hdfs`**, **`elk-stack`** |
| ai | 15 | `pytorch`, `tensorflow`, `scikit-learn`, `huggingface`, `langchain`, `opencv`, `llm`, `rag`, `mlops`, **`keras`**, **`transformers`**, **`gpt`**, **`prompt-engineering`**, **`mlflow`**, **`kubeflow`** |
| infra | 14 | `aws`, `gcp`, `azure`, `docker`, `kubernetes`, `linux`, `nginx`, `terraform`, `tomcat`, **`ec2`**, **`s3`**, **`docker-compose`**, **`ubuntu`**, **`centos`** |
| devops | 6 | `jenkins`, `github-actions`, `gitlab-ci`, `argocd`, `prometheus`, `grafana` |
| tool | 11 | `junit`, `pytest`, `jest`, `cypress`, `git`, `github`, `jira`, `figma`, `swagger`, **`playwright`**, **`openapi`** |
| concept | 1 | `rest-api` |

기존 참조 9개는 `spring-boot → spring`, `spring-security → spring`, `drf → django`, `express → nodejs`, `nestjs → nodejs`, `nextjs → react`, `nuxt → vue`, `pinia → vue`, `jetpack-compose → android`다. 제거 대상으로 지정된 `swiftui`, `dynamodb`, `bigquery`, `github`와 신규 22개의 parent는 모두 `null`이다.

### 추가 및 제거 별칭 전체

| slug | 추가 | 제거 |
| --- | --- | --- |
| `cpp` | `씨쁠쁠` | — |
| `querydsl` | `쿼리DSL` | — |
| `fastapi` | `패스트API` | — |
| `nestjs` | `네스트JS` | — |
| `hibernate` | — | `Hibernate` |
| `html` | `HTML5` | — |
| `css` | `CSS3` | — |
| `vue` | `Vue2`, `Vue3`, `Vue 2`, `Vue 3` | — |
| `angular` | `앵귤러` | — |
| `redux` | `Redux` | — |
| `pinia` | `Pinia` | — |
| `tanstack-query` | `리액트 쿼리` | — |
| `tailwind` | `테일윈드` | — |
| `sass` | `SCSS` | — |
| `vite` | `Vite.js` | — |
| `ios` | `아이오에스` | — |
| `mysql` | `마이에스큐엘` | — |
| `postgresql` | `포스트그레스` | — |
| `mariadb` | `마리아DB` | — |
| `mssql` | `MS SQL` | — |
| `dynamodb` | `다이나모DB` | — |
| `hadoop` | `Hadoop`, `하둡` | — |
| `flink` | `Flink`, `플링크`, `PyFlink` | — |
| `airflow` | `에어플로우` | `Airflow` |
| `pandas` | `판다스` | — |
| `kibana` | `키바나` | — |
| `opencv` | `오픈CV` | — |
| `rag` | — | `RAG` |
| `gcp` | `Google Cloud`, `구글 클라우드` | — |
| `azure` | `애저` | `Azure` |
| `docker` | `Docker` | — |
| `linux` | `Linux` | — |
| `tomcat` | `톰캣` | — |
| `argocd` | `아르고CD` | — |
| `junit` | `제이유닛`, `JUnit5`, `JUnit 5` | — |
| `pytest` | `파이테스트` | — |
| `jest` | `제스트` | — |
| `cypress` | `사이프레스` | — |
| `swagger` | `Swagger UI`, `Swagger API` | — |

### 공식명 전수 검토와 선택 후보

- 1차에 없던 단독 공식명 가운데 Hadoop, Flink, Docker, Linux, Redux, Pinia를 복원했다. Docker와 Redux는 리뷰 결정에 따라 기술명 단독 언급의 재현율을 우선했다. 각각 부두 노동자, 재방문·재해석을 뜻하는 영문 일반 표현도 매칭된다.
- 최종 사전에서 103개 공식명이 NFC·trim·casefold 기준으로 별칭에 존재한다. 단독명이 없는 27개를 아래에 전부 분류했다.

| 분류 | 공식명 | 근거 |
| --- | --- | --- |
| 자연어 또는 직업명과 중복 | Go, C, Swift, Dart, Rust, Spring, Flask, Express, Hibernate, STOMP, React, Angular, Sass, Spark, Airflow, Hive, Pandas, Transformers, Azure, Jest, Cypress, Git, Swagger, Playwright | 동사·보통명사·형용사·문자·직업명과 겹친다. `Golang`, `Hibernate ORM`, `Apache Airflow`, `Microsoft Azure`, `Swagger UI`, `Swagger API` 등 구체적인 표기를 사용한다. Swagger UI는 Swagger 도구군의 명시적 구성요소 표기이며 REST API와 OpenAPI slug는 별도로 유지한다. |
| 제품 범위 또는 약어 중의성 | Oracle, RAG | Oracle은 회사명과 다른 Oracle 제품도 지칭하므로 `Oracle DB`·`Oracle Database`를 사용한다. 대소문자 무시 정규식에서 단독 RAG는 영어 `rag`와 구별하기 어려워 제거했다. `Retrieval-Augmented Generation`과 `검색 증강 생성`은 유지한다. 그 결과 약어만 쓰는 공고에는 미탐이 발생한다. |
| 단독 표기 판단 보류 | Vite | 로컬 검증에서 프랑스어 일반 단어와 겹치는 단독형을 제외하고 리뷰에서 지정한 `Vite.js`와 빌드 맥락형을 등록했다. 기술명만 적는 공고에서의 영향은 표본 평가 대상으로 남겼다. |

요청된 한글 별칭 19개를 모두 복원했다. 선택 후보 중 `씨쁠쁠`, `테일윈드`, `Google Cloud`, `구글 클라우드`, `앵귤러`, `판다스`를 등록했고 `Postgres`를 유지했다. 아래 후보는 문맥 없이 매칭할 때의 의미가 겹쳐 보류했다.

| 선택 후보 | 보류 근거 |
| --- | --- |
| `CPP` | C 전처리기나 다른 약어로도 쓰인다. `C++`, `C++ 언어`, `씨쁠쁠`을 사용한다. |
| `스칼라` | 수학·공학의 scalar를 뜻하기도 한다. `Scala`와 `스칼라 언어`를 유지한다. |
| `넥스트`, `컴포즈` | 넥스트는 일반 표현과 상표에도 쓰인다. 컴포즈는 Docker Compose와 카페 이름 등에도 쓰인다. `Next.js`, `Jetpack Compose` 등 기존 맥락형을 유지한다. |
| `Mongo` | 과거 Mongo 셸과 DB 자체를 모두 가리킬 수 있다. `MongoDB`와 `몽고DB`를 유지한다. |
| `스위프트`, `다트`, `러스트` | 각각 성씨·금융망, 스포츠, 동명 게임과 겹친다. 언어임을 드러내는 별칭을 사용한다. |
| `플라스크`, `하이브`, `스파크` | 각각 실험용 용기, 기업·브랜드, 자동차·일반어에 쓰인다. 프레임워크 또는 Apache를 포함한 별칭을 유지한다. |

`JS`, `TS`, `RN`, `ES`, `노드`, `뷰`, `비트`, `쿼리 작성`, `레스트`의 제외와 22개 기술 분리 매핑을 유지했다. `SCSS`는 Sass의 문법이며 원본의 통합 매핑 정책에 따라 `sass`에 등록했다. `ES6`는 JavaScript가 따르는 ECMAScript 2015 표준 버전 표기다. 표준 이름 단독 언급을 JavaScript 보유 기술 신호로 볼지 정해지면 `Java17` 등과 함께 버전 매칭 정책에서 검토한다. `Python3`, `Python 3`과 `C++`, `C#`, `.NET`, `Node.js`, `Socket.IO`의 기호를 보존했다.

### is_strict 변경 전체

| slug | 변경 전 | 변경 후 | 근거 |
| --- | --- | --- | --- |
| `cpp` | `true` | `false` | 언어명과 씨쁠쁠은 식별력이 높다. + 경계는 정규식에서 검증한다. |
| `csharp` | `true` | `false` | 언어명과 씨샵은 기술을 식별한다. # 경계는 정규식에서 검증한다. |
| `dotnet` | `true` | `false` | 점이 붙은 공식 표기와 닷넷은 기술을 식별한다. |
| `hibernate` | `false` | `true` | 동면한다는 영어 동사와 겹친다. ORM 표기와 하이버네이트를 사용한다. |
| `aspnet` | `true` | `false` | 기술 고유명이다. .NET과의 포함 관계는 정규식 경계로 검증한다. |
| `pinia` | `true` | `false` | 복원된 고유 제품명과 기존 별칭 모두 식별력이 높다. |
| `airflow` | `false` | `true` | 영어 airflow는 공기 흐름을 뜻한다. Apache Airflow와 요청된 한글 별칭을 사용한다. |
| `azure` | `false` | `true` | 영어 azure는 색을 뜻한다. Microsoft Azure와 요청된 애저를 사용한다. |
| `docker` | `false` | `true` | 공식명은 복원했으며 영어로 부두 노동자도 뜻한다. |
| `openapi` | `true` | `false` | OpenAPI와 OpenAPI Specification은 규격을 구체적으로 지칭한다. |

`linux`는 고유 기술명으로 false를 유지했다. `redux`는 일반어와 겹치고, `vue`는 단독 `Vue`가 외국어 표현과 겹칠 수 있어 true를 유지했다. `rag`, `llm`, `swagger`, `stomp`, `gpt`, `transformers`도 약어 중의성과 맥락 확인 필요성 때문에 true를 유지했다. 예를 들어 `LLM in international law`가 `llm`으로, `Cisco IOS`가 `ios`로 매칭되는 것을 재현했다. 이 메타데이터는 현재 Spark의 매칭 결과에 영향을 주지 않는다.

## Spark 매칭 검증

각 문구에 대해 130개 패턴을 모두 평가했다. 가운데 열은 실제 Spark SQL `rlike`가 반환한 slug 집합이고, 마지막 열은 후속 longest-match의 목표다.

| 중첩 문구 | 현재 결과 | 후속 목표 |
| --- | --- | --- |
| Spring Data JPA | `jpa`, `spring-data-jpa` | `spring-data-jpa` |
| Hugging Face Transformers | `huggingface`, `transformers` | `transformers` |
| AWS EC2 | `aws`, `ec2` | `ec2` |
| AWS S3 | `aws`, `s3` | `s3` |
| GitHub Actions | `github`, `github-actions` | `github-actions` |
| SQL Server | `mssql`, `sql` | `mssql` |
| Docker Compose | `docker`, `docker-compose` | `docker-compose` |
| 도커 컴포즈 | `docker`, `docker-compose` | `docker-compose` |
| React Native | `react-native` | `react-native` |
| 리액트 네이티브 | `react`, `react-native` | `react-native` |
| Django REST Framework | `django`, `drf` | `drf` |
| Redux Toolkit | `redux`, `redux-toolkit` | `redux-toolkit` |

| 독립 언급 | 현재 결과 및 후속 보존 목표 |
| --- | --- |
| React.js, React Native | `react`, `react-native` |
| Docker, Docker Compose | `docker`, `docker-compose` |
| JPA, Spring Data JPA | `jpa`, `spring-data-jpa` |
| AWS, Amazon EC2 | `aws`, `ec2` |
| GitHub, GitHub Actions | `github`, `github-actions` |

`MS SQL`과 `리액트 쿼리`에서도 짧은 기술 패턴이 함께 매칭됐다. `파이썬은`, `스프링 부트에서`, `하둡을`, `에어플로우에서`는 현재 경계에서 미매칭이다. 일반어 `rag`, `swagger`, `airflow`, `azure`, `hibernate`, `stomp`의 테스트 문구는 미매칭이었다. Docker·Redux의 일반어 오탐은 위 정책 결정과 일치한다.

## AC01~AC32 최종 판정

AC01~AC32가 32개 PASS이며, R12-01~R12-15의 15개 PASS를 합쳐 **전체 인수 조건 47개 PASS**다. AC26과 AC31은 R11 이전 사용자 실행, R12는 R11 변경 이후 사용자 실행으로 확인했다.

| ID | 판정 | 실행 증거 |
| --- | --- | --- |
| AC01 | PASS | CLI UTF-8 로드, 잘못된 UTF-8과 안전하지 않은 객체 태그 거부 |
| AC02 | PASS | `test_rejects_invalid_root`, `test_skills_must_be_a_list` |
| AC03 | PASS | `test_each_field_is_required`, 7개 필드 각각 누락 |
| AC04 | PASS | `test_rejects_invalid_fields`, `test_rejects_non_mapping_entry`. bool과 정수 구분 |
| AC05 | PASS | 대문자·비 ASCII·양끝 및 중복 하이픈·51자 거부, 50자 허용 |
| AC06 | PASS | `test_duplicate_slug_reports_both_locations` |
| AC07 | PASS | 허용 category 및 잘못된 자료형 검증, 12개 category 대조 |
| AC08 | PASS | 역할의 타입·허용값·중복 확인 |
| AC09 | PASS | name 길이 및 공백 검증·빈 aliases/빈 원소 거부 |
| AC10 | PASS | 루트·항목·중첩 중복 YAML 키 및 미정의 필드 거부 |
| AC11 | PASS | `test_release_inventory`, 기존 108개 |
| AC12 | PASS | `test_release_inventory`, 신규 22개 |
| AC13 | PASS | 동일 테스트로 130개 및 REST API concept 1개 확인 |
| AC14 | PASS | 고정 기대 목록과 이전 사전의 slug 대조 |
| AC15 | PASS | 고정 기대 목록과 이전 사전의 category 대조 |
| AC16 | PASS | 고정 기대 목록과 이전 사전의 roles 대조 |
| AC17 | PASS | 기존 유효 parent 9개와 지정된 null 4개 재확인 |
| AC18 | PASS | 리뷰 표와 사전 수동 대조, `test_review_aliases`, Spark SQL 복원 사례. Notion 직접 대조는 BLOCKED |
| AC19 | PASS | 공식명 전수 및 선택 후보 수동 검토, `test_explicit_alias_policy`, Spark 양·음성 사례와 잔여 오탐 기록 |
| AC20 | PASS | NFC·trim·casefold 내부/교차 중복 거부. 검색 정규화 검사 교차 충돌 0건 |
| AC21 | PASS | `test_rejects_invalid_parent_graphs`에서 누락된 참조 거부 |
| AC22 | PASS | 같은 테스트에서 자기 참조 거부 |
| AC23 | PASS | 같은 테스트에서 순환 거부 및 경로 표시 |
| AC24 | PASS | `test_parent_resolution_is_order_independent` |
| AC25 | PASS | `test_release_inventory`에서 신규 22개 모두 null |
| AC26 | PASS | R11 이전 사용자 환경에서 전체 `news_daily` import와 실제 로더의 130개 로딩 성공 |
| AC27 | PASS | 보조 진단에서 기존 함수가 생성한 130개 패턴을 실제 JVM의 `Pattern.compile`로 전부 컴파일 |
| AC28 | PASS | Spark SQL에서 C++·C#·.NET·ASP.NET·Node.js·Socket.IO와 기호 경계 확인 |
| AC29 | PASS | Spark SQL에서 `pYtHoN`, `PYTHON3`, `JAVA`, `fLiNk` 인식, JavaScript의 Java 미매칭 |
| AC30 | PASS | Spark SQL에서 복원한 한글 별칭 및 대표 한글 표현 확인 |
| AC31 | PASS | R11 이전 사용자 실행에서 기존 배치 단위 46개, 뉴스 통합 5개, PDF 시나리오 9개 통과 및 최종 종료 코드 0 |
| AC32 | PASS | Spark SQL에서 중첩 및 독립 언급, 한글 조사 결합 한계 재현 |

## 이전 Codex 실행 증거 및 재현 명령

Windows, Python 3.12, PyYAML 6.0.2, PySpark 및 Spark JAR 3.5.4, Java 21.0.6을 확인했다. 기존 이미지 계약은 Spark 3.5.4와 Java 17, Python 3.10이다. 로컬 `pytest`, `psycopg`, `python-dotenv`는 발견되지 않았다. `data/requirements.txt`, `data/spark/requirements.txt`, `data/airflow/requirements.txt`를 확인했다. `docker images`는 엔진 접근 오류로 이미지 보유 여부 확인이 BLOCKED다.

아래 명령은 `data/`에서 실행했다. 실제 실행에는 호출 가능한 런타임 Python을 사용하고, 이미 설치된 로컬 PyYAML과 PySpark 경로는 `PYTHONPATH`에 유지했다.

```powershell
python -B -m common.skill_dictionary
python -B -m unittest -v tests.test_skill_dictionary
$env:PYTHONPATH = (Resolve-Path spark/jobs).Path + [IO.Path]::PathSeparator + $env:PYTHONPATH
python -B -c "import news_daily; print(news_daily.__file__); print(len(news_daily.load_skills('config/skills.yaml')))"
python -B tests/batch/verify_skill_dictionary_spark.py
python -B -m pytest -q -p no:cacheprovider tests/test_batch_window.py tests/test_daily_report.py tests/test_period_compare.py tests/test_commentary.py
python -B -m pip --disable-pip-version-check --no-cache-dir install --dry-run --no-index 'psycopg[binary]==3.2.3' pytest python-dotenv
```

```text
Validated 130 skills (0 potential search collisions)
Ran 16 tests
OK
ModuleNotFoundError: No module named 'psycopg'
No module named pytest
ERROR: No matching distribution found for psycopg==3.2.3
```

신규 사전 단위 테스트 16개는 기존 14개와 이번에 추가한 2개로 모두 통과했다. 기존 배치 `pytest`의 네 파일은 수집 전 중단했다. 저장된 PySpark 테스트는 import 단계에 멈춰 0개 실행됐다. 별도 보조 진단은 기존 `load_skills` 본문을 분리하고 저장된 테스트의 `MATCH_CASES`를 읽어 Worktree 내부에 임시 Java 소스를 생성했다. 로컬 Spark JAR를 사용한 실행 결과는 아래와 같다.

```powershell
java "-Djava.io.tmpdir=$worktreeTemp" -Dfile.encoding=UTF-8 --add-exports=java.base/sun.nio.ch=ALL-UNNAMED -cp "$sparkJars/*" "$worktreeTemp/DictionaryReview.java"
```

```text
Java Pattern: 130 compiled, 111 full-set cases passed
Spark SQL 3.5.4 rlike: 111 full-set cases passed
```

Compose에서 기존 파일을 병합한 `config --services`는 `airflow-db`, `airflow-init`, `airflow-webserver`, `postgres-fixture`, `spark-master`, `spark-worker`, `airflow-scheduler`를 확인했다. 같은 격리 프로젝트의 `ps`와 `docker images`는 `permission denied while trying to connect to the docker API at npipe:////./pipe/docker_engine`로 중단됐다. 컨테이너 시작 및 정리 작업은 실행하지 않았다.

### 이전 Codex 환경의 BLOCKED 조건

이전 Codex 실행에서 AC26과 기존 배치 단위 테스트에는 선언된 `psycopg[binary]`, `pytest`, `python-dotenv` 등이 설치된 격리 Python 환경이나 호환 오프라인 휠이 필요하다. AC31 통합에는 Docker 엔진 접근이 허용되고 기존 프로젝트 이미지가 미리 준비된 실행 환경이 필요하다.

다음 명령은 승인된 Docker 환경에서 `data/`를 기준으로 사용한다. 새 프로젝트 이름과 사용 가능한 루프백 포트를 준비한다. fixture 환경 변수를 명시하고 GMS를 비활성화하며, 미리 준비된 이미지만 사용한다.

```powershell
$env:COMPOSE_DISABLE_ENV_FILE = '1'
$env:REPORT_COMMENTARY = 'off'
$env:GMS_API_KEY = ''
$env:GMS_BASE_URL = 'http://127.0.0.1:1'
$env:NEWS_BATCH_METADATA_PASSWORD = 'fixture-metadata'
$env:NEWS_BATCH_WEBSERVER_SECRET_KEY = 'fixture-only-secret'
$env:NEWS_BATCH_POSTGRES_HOST = 'postgres-fixture'
$env:POSTGRES_DB = 'batch_fixture'
$env:POSTGRES_USER = 'batch_fixture'
$env:POSTGRES_PASSWORD = 'fixture'
$env:NEWS_BATCH_SPARK_MASTER_PORT = '18082'
$env:NEWS_BATCH_SPARK_WORKER_PORT = '18083'
$compose = @('-p', 'wekey-skilldict-review', '-f', 'docker-compose-batch.yml', '-f', 'tests/batch/compose.fixture.yml')
docker compose @compose config --services
docker compose @compose ps
# 아래부터는 이번 작업에서 실행하지 않은 격리 통합 검증
docker compose @compose up -d --no-build --pull never --wait airflow-scheduler
docker compose @compose exec -T airflow-scheduler python /opt/news-batch/tests/verify_news_daily.py
docker compose @compose exec -T -e NEWS_BATCH_INTEGRATION_VERIFY=1 airflow-scheduler python /opt/news-batch/tests/verify_pdf_integration.py
```

## 검증 모듈 자체 검토 및 후속 범위

- 기존 `UniqueKeyLoader`의 SafeLoader 기반 중복 키 거부, 일반 검증과 고정 출시 목록의 분리, 필수·미정의 필드 및 자료형 검사, bool/정수 구분, alias 위치가 포함된 오류, parent 순회와 CLI 실패 종료 코드가 기존 계약에 맞는 것을 확인했다. 교차 alias 중복 오류에 두 위치가 출력되는지 테스트를 강화했다. 검증 모듈과 기대 목록은 그대로 사용했다.
- 다음 매칭 단계에서 longest-match와 별개 위치의 독립 언급 보존, 한글 조사 결합, 일반어·약어의 문맥 판단을 검증해야 한다. 실제 공고 기반 Precision, Recall, F1은 이번 검증에서 측정하지 않았다.
- DB 동기화, 가입 검색 API 및 Flink 적용은 후속 작업이다. DB 동기화에는 slug 비교와 atomic 반영, 두 단계 parent 연결, 식별자·변경 없는 행 시각 보존, dry-run 무쓰기, 누락 경고와 삭제 방지 계약이 적용된다. 보류된 concept 20개는 실제 공고 평가를 거쳐 도입을 검토하고 가입 제외 정책을 유지한다.

### 이번 검증의 범위

R12는 운영 집계·저장 함수를 사용하는 Spark `local[2]`와 격리 PostgreSQL 통합 검증이다. 다음 항목은 이번 인수 검증 범위 밖이다.

- 실제 운영 DB 연동과 실제 GMS API 호출
- 실제 채용 공고 기반 Precision, Recall, F1 측정
- longest-match, 한글 조사 결합 개선, `is_strict` 기반 문맥 판단
- Django Skill DB 동기화, Skill 검색 API, Flink 스킬 추출
- 실제 130개 사전을 사용하는 분산 Spark 클러스터 전체 검증

읽기 전용 소스의 테스트에서도 임시 디렉터리를 쓰기 가능한 위치에 만들도록 이식성을 개선하고, 실행 로그에서 확인된 루프백 소켓의 수명을 점검하는 작업은 후속으로 남았다.

## Git 상태

브랜치는 `feature/data-skill-dictionary`이며 `origin/develop`을 추적한다. 이번 최종 검증 반영에서 수정한 파일은 `data/docs/skill-dictionary-output-report.md` 하나다. 아래 상태에는 앞선 구현의 변경도 포함된다. 기존 YAML·검증 모듈·운영 코드·테스트 코드와 미추적 `skills.md`를 보존했다.

`git diff --check`는 종료 코드 0이었고, 신규 파일 공백 검사와 Python 문법 검사도 통과했다. Git 소유권 검사에 대응해 각 Git 명령에 현재 Worktree의 `safe.directory`를 지정했다. 커밋·푸시·MR 생성, Docker 컨테이너 또는 볼륨 삭제는 없었다.

```text
## feature/data-skill-dictionary...origin/develop
 M data/README.md
 M data/config/skills.yaml
?? data/common/skill_dictionary.py
?? data/docs/skill-dictionary-output-report.md
?? data/tests/batch/compose.skill-dictionary.yml
?? data/tests/batch/skill_dictionary.fixture.sql
?? data/tests/batch/verify_skill_dictionary_postgres.py
?? data/tests/batch/verify_skill_dictionary_spark.py
?? data/tests/skill_dictionary_inventory.txt
?? data/tests/test_skill_dictionary.py
?? skills.md
```

`git diff --stat`은 추적 파일 2개에서 940줄 추가와 2줄 삭제를 표시했다. 이 중 `data/config/skills.yaml`의 911줄은 이전 작업의 변경이다. 위 상태 목록에서 미추적 파일을 별도로 확인할 수 있다.

### 커밋 대상 권장

- 전체 스킬 사전 기능을 반영할 때는 위 `data/` 산출물 10개를 함께 포함한다. 사전·검증 모듈, 기대 목록과 단위 테스트, Spark 매칭 테스트와 R12 전용 Compose·SQL·Python 테스트, README와 최종 보고서다. 이번 검증 결과만 별도 후속 커밋으로 만들 때의 변경 대상은 보고서 하나다.
- 현재 미추적 루트 `skills.md`, Worktree 밖의 사용자 실행 로그 두 개, 로컬 실행 산출물 및 Docker 리소스는 커밋 대상에서 제외하는 것을 권장한다.
