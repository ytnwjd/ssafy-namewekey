# 남의 WeKey

> **나만의 취업 열쇠.** 우리 반의 기록과 내 기술을 채용 공고에 연결하는 SSAFY 교육생 취업 준비 서비스

채용 사이트에서는 공고를 찾을 수 있지만, 그 공고가 나와 맞는지는 직접 따져 봐야 합니다.
남의 WeKey는 마이페이지의 보유 기술로 공고와 맞는 정도를 계산하고, 부족한 기술은 AI가 학습 플랜으로 정리합니다.
반이 함께 쓴 위키는 AI 자기소개서의 재료가 됩니다.

## 핵심 기능

### 1. 공고 매칭

- 보유 기술 숙련도와 희망 직군을 공고의 필수 · 우대 기술과 비교해 **0~100점**과 그 이유(맞는 기술 · 부족한 기술)를 보여 줍니다.
- 관심 있는 공고는 스크랩해 모아 둡니다.

### 2. AI 준비 플랜

- 공고 하나를 고르면 부족한 기술을 **학습 순서와 주차별 할 일**로 정리합니다.
- 플랜대로 준비하면 매칭 점수가 얼마나 오르는지 함께 보여 줍니다. 이 점수는 LLM이 아니라 서버가 계산합니다.

### 3. 반 위키 → AI 자기소개서

- 개인 위키에는 내 취업 준비 현황을, 친구 위키에는 어록 · TMI를 남깁니다. 기업 위키도 반이 같이 채웁니다.
- 섹션 단위로 편집하고, 수정 이력과 버전 비교를 볼 수 있습니다.
- 자기소개서를 쓸 때는 내 위키 · 기업 위키 · 보유 기술 · 스크랩한 공고에서 재료를 골라 AI 초안을 받습니다.

### 4. 함께 쓰는 공간

| 기능 | 내용 |
| --- | --- |
| 자료 공유 | 취업 준비 자료 게시판 |
| 실시간 채팅 | 반 채팅방, 메시지 반응 |
| 기업 정보 | 기업별 최신 뉴스와 관련 뉴스 추천 |
| 기술 트렌드 | Bluesky 실시간 기술 언급량, GitHub 언어 활동 |
| 통합 검색 | 위키 · 게시글 · 공고를 한 번에 검색 |
| 관리자 | 가입 승인, 금칙어, 공지, 반장 지정, 피드백 |

## 핵심 기술

| 영역 | 기술 |
| --- | --- |
| Frontend | Vue 3, Pinia, Vue Router, PrimeVue 4, Chart.js, Vitest |
| Backend | Django 5.2, DRF, SimpleJWT, Channels(WebSocket) + Redis, PostgreSQL |
| 검색 | Elasticsearch 8 |
| AI | GMS(OpenAI 호환) LLM: 준비 플랜, 자기소개서 초안. 하루 사용 횟수 제한과 사용 기록 |
| 데이터 | Airflow, Spark(배치 · ML), Kafka, Flink(스트림), HDFS |
| 배포 | Docker Compose, Nginx, Cloudflare, GCP Compute Engine |

### 데이터 흐름

데이터 스택(`data/`) 기준입니다. 운영 서버에는 웹 스택과 뉴스 수집 · 검색 · Bluesky · GH Archive 집계만 올라가고, 공고는 로컬에서 처리한 결과를 적재합니다.

```txt
채용 공고 ── Airflow ── HDFS ── Spark(정제 · 직군 분류 ML · 기술 추출) ── 매일 매칭 ── PostgreSQL
기업 뉴스 ── Airflow ── Kafka ── Flink ── PostgreSQL ── 관련 뉴스 추천
Bluesky ─── Kafka ── Flink(1분 · 1시간 · 24시간 윈도) ── 기술 언급량
GH Archive ─ Spark(매시간) ── 언어별 활동 집계
```

## 레포 구조

```txt
root/
├── frontend/   Vue 3 웹
├── backend/    Django API · WebSocket
├── data/       수집 · 배치 · 스트림 파이프라인
├── nginx/      웹 서버 설정
├── scripts/    배포 · 서버 스크립트
└── docs/       배포 문서 · ERD
```

## 문서

- [docs/deploy.md](docs/deploy.md): 운영 배포
- [docs/erd/erd.dbml](docs/erd/erd.dbml): ERD
- [data/README.md](data/README.md): 기업 뉴스 수집 · 배치
- [data/GHARCHIVE.md](data/GHARCHIVE.md): GH Archive 집계
- [data/docs/jobs-wanted-pipeline.md](data/docs/jobs-wanted-pipeline.md): 채용 공고 파이프라인
- [frontend/README.md](frontend/README.md): 프론트엔드 개발

## 협업 규칙

### 브랜치

- `master`: 배포 버전, `develop`: 개발 통합. 두 브랜치에는 직접 push하지 않고 MR로만 머지합니다.
- `feature/{영역}-{기능명}`, `fix/{영역}-{버그명}`: `develop`에서 분기합니다.
- `hotfix/{버그명}`: `master`에서 분기해 `master`와 `develop` 양쪽에 반영합니다.
- 영역: `fe` · `be` · `data`

작업 흐름은 `develop` 최신화 → 작업 브랜치 생성 → `develop`으로 MR → 팀원 1명 승인 후 Squash merge → 작업 브랜치 삭제 순서입니다.

### 커밋 컨벤션

```txt
type(scope): summary
```

- type: `feat` · `fix` · `refactor` · `docs` · `style` · `test` · `chore`
- scope: `fe` · `be` · `data`
- summary: 영어, 동사 원형으로 시작, 마침표 없이 간결하게 (예: `feat(data): add job posting crawler`)

## 팀

서광방위: 유수정 · 임승화
