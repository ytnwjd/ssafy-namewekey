# 나만의 자소설닷컴

> SSAFY 1학기 최종 관통 프로젝트. 프론트엔드·백엔드·데이터를 모노레포로 관리하고, 루트 아래 폴더 단위로 분리한다.

## 레포 구조

```txt
root/
├── frontend/
├── backend/
├── data/
├── .gitignore
└── README.md
```

## Git 관리 전략

- `master` : 최종 배포 버전 관리 (발표·제출용 안정 버전)
- `develop` : 개발 변경 사항 통합
- `master`, `develop`에는 직접 push 금지 → MR로만 머지

## 브랜치 전략

- `feature/{영역}-{기능명}` : 새 기능 개발, `develop`에서 분기 (예: `feature/data-crawl-jobs`)
- `fix/{영역}-{버그명}` : `develop`에서 발견한 버그 수정
- `hotfix/{버그명}` : 배포 후 긴급 수정, `master`에서 분기 → `master`, `develop` 양쪽에 반영
- 영역: `fe`(프론트엔드) · `be`(백엔드) · `data`(데이터 수집·정제)

### 작업 흐름

1. 작업 시작 전 `develop` 최신화 (`git pull origin develop`)
2. `develop`에서 작업 브랜치 생성
3. 작업 완료 후 `develop`으로 MR 생성
4. 팀원 1명 승인 후 Squash merge
5. 머지된 작업 브랜치는 삭제
6. 마일스톤 단위로 `develop` → `master` 머지 후 태그 (`v1.0.0`, `v1.1.0` …)

## 커밋 컨벤션

```txt
type(scope): summary

- 변경 내용 1
- 변경 내용 2
```

- type: `feat` · `fix` · `refactor` · `docs` · `style` · `test` · `chore`
- scope: `fe` · `be` · `data`
- summary: 영어, 동사 원형으로 시작, 마침표 없이 간결하게
- 예시: `feat(data): add job posting crawler`

## 영역별 문서

- [data/README.md](data/README.md) — 기업 뉴스 수집·정제·저장 모듈
