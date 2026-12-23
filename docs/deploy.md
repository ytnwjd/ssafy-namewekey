# 운영 배포

웹 스택(postgres · redis · backend-init · backend · web)을 운영 서버 한 대에 Docker Compose로 띄운다.
기업 뉴스 수집은 `news` 프로필로 ([기업 뉴스 수집](#기업-뉴스-수집-news-프로필)), 통합 검색은 `search` 프로필로
([통합 검색](#통합-검색-search-프로필)) 같이 띄울 수 있다.
Airflow · HDFS 배치 파이프라인은 범위 밖이고, 서버에서 따로 띄우는 Bluesky 집계 · GH Archive 갱신 · 공고 적재 절차는 아래에 있다.

```
브라우저 ──https── Cloudflare (Proxied) ──https── 서버 nginx(web) ── backend(daphne) ── postgres · redis
```

| 항목 | 값 |
| --- | --- |
| 서버 | GCP Compute Engine, 서울(`asia-northeast3`), 웹 스택만이면 e2-medium(4GB) 이상, 트렌드 기능(Bluesky · GH Archive)까지 켜면 메모리 8GB(e2-standard-2) 이상. Ubuntu 24.04 LTS, 디스크 30GB |
| 도메인 | Cloudflare DNS의 A 레코드, **Proxied(주황 구름)** |
| HTTPS | Cloudflare SSL/TLS **Full (strict)** + **Origin 인증서** (15년, 갱신 없음) |
| 배포 브랜치 | `master` |

## 처음 한 번

### 1. 서버 만들기 (GCP 콘솔)

1. VM 만들기: 위 사양, 방화벽에서 **HTTP 트래픽 허용 · HTTPS 트래픽 허용** 체크
2. VPC 네트워크 → IP 주소에서 VM의 외부 IP를 **고정(Static)으로 승격**
3. 결제 → 예산 및 알림에서 예산 알림 걸기

방화벽은 GCP VPC 방화벽으로 22 · 80 · 443만 연다. compose에서 publish하는 포트는 web의 80 · 443뿐이고
postgres · redis · backend는 내부 네트워크만 쓴다. 새 서비스에 `ports:`를 추가하지 않는다.

Cloudflare를 거치지 않는 직접 접속을 막기 위해 (2026-12-13 적용) GCP 방화벽 규칙에서 80 · 443의 소스 IP를
[Cloudflare IP 대역](https://www.cloudflare.com/ips/)으로만 제한한다. 이렇게 하면 서버 IP로는 열리지 않고
도메인으로만 열린다 (Cloudflare WAF · 위조 헤더 차단도 우회할 수 없다). 대역이 바뀌면 규칙도 같이 고쳐야 한다.

- VPC 네트워크 → 방화벽 → `default-allow-http` · `default-allow-https`의 소스 IPv4 범위를 `0.0.0.0/0`에서
  [ips-v4](https://www.cloudflare.com/ips-v4/) 목록으로 바꾼다 (22번 SSH 규칙은 건드리지 않는다)
  - **`0.0.0.0/0`을 지웠는지** 꼭 본다. 대역을 추가만 하면 그대로 열려 있다. 허용 규칙은 하나만 맞아도 통과하므로
    80 · 443을 `0.0.0.0/0`에 여는 다른 규칙도 없어야 한다
- 확인: 내 컴퓨터에서 `curl -sk --max-time 8 --resolve wekey.<도메인>:443:<서버 IP> https://wekey.<도메인>/`이
  시간 초과로 실패하고, 도메인 주소는 그대로 열리면 된다

### 2. Cloudflare

1. DNS → Records → Add record: Type `A`, Name `wekey`, IPv4 = 고정 IP, **Proxied**
2. SSL/TLS → 개요: 암호화 모드 **Full (strict)** (`Flexible`이면 무한 리다이렉트)
3. SSL/TLS → 에지 인증서: **Always Use HTTPS** 켜기
4. SSL/TLS → 원본 서버 → **인증서 만들기**: 호스트 이름 `wekey.<도메인>`, 15년
   - 원본 인증서 → `origin.pem`, 개인 키 → `origin.key`
   - **개인 키는 이 화면에서만 볼 수 있다.** 커밋 · Notion · 메신저에 올리지 않는다
5. 보안 → WAF → 사용자 지정 규칙: URI 경로가 `/django-admin`으로 시작하고 IP가 관리자 IP가 아니면 차단

### 3. 서버 준비

콘솔의 SSH 버튼으로 접속한 뒤:

```bash
sudo apt-get update && sudo apt-get install -y git
git clone <레포 주소> wekey && cd wekey
git switch master
sudo bash scripts/server-setup.sh
exit   # 다시 접속해야 docker 그룹이 적용된다
```

`server-setup.sh`가 하는 일: 시간대(Asia/Seoul), Docker 설치, docker 그룹, swap 2GB, 인증서 폴더(`/etc/wekey/certs`),
배포 잠금 파일(`/var/lib/wekey/deploy.lock`). 중간에 실패해도 다시 실행하면 이어서 맞춘다 (swap 파일도 새로 만든다).

인증서 넣기 (Cloudflare 화면 내용을 붙여 넣기). `echo "..." >` 처럼 명령에 키를 직접 쓰면 셸 기록
(`~/.bash_history`)에 남으므로 편집기로 붙여 넣는다:

```bash
sudo nano /etc/wekey/certs/origin.pem
sudo nano /etc/wekey/certs/origin.key
sudo chmod 600 /etc/wekey/certs/origin.pem /etc/wekey/certs/origin.key
```

인증서 폴더는 root만 열 수 있어서 일반 계정 셸에서는 `origin.*` 같은 `*`가 펼쳐지지 않는다. 파일 이름을 그대로 적는다.

### 4. `.env`

```bash
cp .env.example .env
chmod 600 .env
nano .env
```

| 키 | 값 |
| --- | --- |
| `SECRET_KEY` | 32자 이상 무작위: `python3 -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `ALLOWED_HOSTS` | `wekey.<도메인>` (첫 값이 배포 스크립트의 확인 주소) |
| `CSRF_TRUSTED_ORIGINS` | `https://wekey.<도메인>` |
| `COOKIE_SECURE` | `true` (refresh 쿠키도 Secure. HTTPS가 아니면 새로고침 때 로그아웃) |
| `POSTGRES_PASSWORD` | 강한 무작위 값. **DB 볼륨이 만들어진 뒤 바꾸면 접속 실패** |
| `GMS_API_KEY` | SSAFY GMS 키. 비우면 AI 기능(준비 플랜, 자기소개서, 자료 AI 초안 · 태그 추천)만 막히고 나머지는 그대로 |
| `COMPOSE_FILE` | 주석 풀기: `docker-compose.yml:docker-compose.prod.yml` |
| `CERT_DIR` | 기본 `/etc/wekey/certs`면 그대로 |

> **`COMPOSE_FILE`을 꼭 넣는다.** 빠지면 서버에서 `docker compose up`이나 `restart`를 직접 칠 때 http 설정으로
> 떠서 443이 닫히고 Cloudflare에서 521이 난다. `deploy.sh`는 이 값과 상관없이 항상 운영 설정을 쓴다.

### 5. 첫 배포

```bash
bash scripts/deploy.sh
```

### 6. 초기 데이터

```bash
docker compose exec backend python manage.py createsuperuser   # 루트 계정
```

반(16기 대전 5반)은 마이그레이션(`backend/apps/accounts/migrations/0002_seed_initial_classroom.py`)이 만든다.
관리자 화면에서 반과 반 채팅방이 있는지 확인한다.
팀원 가입 → 관리자 승인 흐름을 한 번 돌려 본다.

운영 계정 규칙: 루트 계정은 공유하지 않고 사람마다 따로 만든다.
비밀번호는 다른 서비스와 겹치지 않는 값으로 하고 비밀번호 관리자에만 보관한다.

## 재배포

`master`에 머지된 뒤 서버에서. **배포 폴더는 서버에 하나(`~/wekey`)만 쓴다.** compose 프로젝트 이름이 `wekey`로
고정이라 다른 폴더에서 실행해도 같은 컨테이너 · DB를 건드리는데, `backups/`와 배포 기록은 폴더마다 따로 생기기 때문이다.

```bash
cd ~/wekey && bash scripts/deploy.sh
```

`deploy.sh` 순서: 사전 확인(.env · 인증서 · `BACKUP_KEEP` · 커밋 안 된 변경 · Docker 연결) → DB 백업 → `git pull --ff-only` →
**설정 다시 확인**(받은 코드의 compose 파일 · .env · 인증서 · 도메인) → 빌드(backend 이미지에 커밋 라벨) →
`up -d`(backend-init이 migrate · sync_skills · sync_companies · collectstatic) → 상태 확인 → (성공한 뒤에만) 오래된 백업 · 옛 이미지 정리.
어느 단계든 실패하면 멈추고 로그를 보여 준다. 코드는 그대로 두고 다시 띄우기만 하려면 `--no-pull`.

마지막 줄의 결과 표시:

| 표시 | 뜻 | 종료 코드 |
| --- | --- | --- |
| `DEPLOY_SUCCEEDED / CLEANUP_SUCCEEDED` | 배포 · 정리 모두 성공 | 0 |
| `DEPLOY_SUCCEEDED / CLEANUP_FAILED` | 서비스는 새 버전으로 정상. 백업 · 이미지 정리만 실패 (다음 배포 때 다시 정리) | 0 |
| `DEPLOY_FAILED` | 배포 실패. 백업은 지우지 않는다 | 1 |

- **동시 실행 금지**: 서버에 하나 있는 `/var/lib/wekey/deploy.lock`을 잡은 배포 하나만 진행하고, 두 번째는 바로
  멈춘다. 폴더 · 계정이 달라도 같은 파일을 쓰고, DB 복원(`restore-db.sh`)도 같은 잠금을 쓴다.
  잠금은 `flock -n`이라 기다리지 않는다. 배포 중에 배포나 복원을 또 실행하면(반대도 같다) 아무것도 바꾸지 않고
  "다른 배포나 DB 복원이 진행 중입니다"로 바로 끝난다. 잠금은 프로세스가 끝나면(실패 · Ctrl+C 포함) 자동으로 풀린다.
- **커밋 안 된 변경**: `git status`에 수정 · 새 파일이 있으면 멈춘다. 서버에서는 코드를 고치지 않는다.
- **기존 DB 확인**: postgres 컨테이너 · DB 볼륨 조회가 실패하면(Docker 오류) "첫 배포"로 보지 않고 멈춘다.
  컨테이너가 멈춰 있거나, 컨테이너 없이 DB 볼륨만 있으면 백업할 수 없으므로 멈추고 띄우는 명령을 안내한다.
  컨테이너 · 볼륨이 **둘 다 없을 때만** 첫 배포로 보고 백업을 건너뛴다. 기존 DB가 있으면 백업이 성공해야만 다음 단계로 간다.
- **백업**: 임시 파일(`backups/.wekey-*.partial`)에 먼저 쓰고, gzip 검사와 덤프 끝 표시 검사를 통과해야
  `wekey-<배포 ID>-<롤백 기준 커밋>.sql.gz`로 이름을 바꾼다. 실패하면 임시 파일은 지운다. 폴더는 `700`, 파일은 `600`.
  백업은 DB만이다. 업로드 파일(media)은 아래 "DB와 업로드 파일"을 본다.
- **이미지 커밋 라벨**: 빌드할 때 배포 커밋을 backend 이미지 라벨(`org.wekey.commit`)로 남긴다.
  재시작 뒤 서비스 중인 backend 컨테이너의 라벨이 배포 커밋인지 확인한다.
- **롤백 기준 커밋**: git HEAD가 아니라 **배포 전에 서비스 중이던 backend 이미지의 커밋**이다.
  `git pull` 뒤 빌드가 실패하면 HEAD만 새 커밋으로 앞서 나가고 서비스는 예전 이미지 그대로다. 그 상태에서 다시 배포해도
  백업 · 롤백 기준은 실제 서비스 버전으로 남는다. 라벨이 없는 예전 이미지(이 변경 뒤 첫 배포 한 번)는 HEAD로 기록하고 경고한다.
- **`BACKUP_KEEP`**(남길 백업 개수, 기본 7)은 1~999 사이의 정수만 받는다. 아니면 백업 전에 멈춘다.
- **백업 정리**: 배포가 상태 확인까지 **성공한 뒤에만** 한다. 실패한 배포는 백업을 하나도 지우지 않는다.
  최근 `BACKUP_KEEP`개를 남기고, 그보다 오래된 것이라도 **최근 `BACKUP_KEEP`번 성공한 배포의 배포 직전 백업**은 남긴다.
  그래서 실패 · 재시도가 여러 번 반복돼도 정상 배포의 롤백 기준 백업이 밀려 지워지지 않는다.
  서버 백업으로 되돌릴 수 있는 범위는 **최근 `BACKUP_KEEP`번의 성공한 배포**까지다 (아래 롤백).
- **설정 값**: 인증서 폴더 · 도메인은 `.env`를 직접 읽지 않고 `docker compose config` 결과에서 꺼낸다.
  따옴표 · 주석 · `${변수}`를 compose와 똑같이 해석한 값이라 컨테이너가 받는 값과 어긋나지 않는다.
- **배포 기록**: `backups/deploy-history.tsv`에 배포마다 고유한 **배포 ID**(`<시각>-<무작위 6자리>`)로 줄을 남긴다.
  시각은 초 단위(`YYYYmmdd-HHMMSS`), 무작위 6자리는 `/dev/urandom` 3바이트를 16진수로 바꾼 값이다(`$RANDOM` 아님).
  잠금 때문에 배포는 한 번에 하나만 돈다. 앞 배포가 바로 끝나 같은 초에 다음 배포가 시작되더라도 ID가 겹칠 확률은
  약 1,680만분의 1(2^24)이다.
  `start`(롤백 기준 커밋 · 배포 직전 백업) → 성공하면 `ok`, 백업 이후 어느 단계에서든 실패하면 `failed`,
  배포는 성공했는데 정리만 실패하면 `cleanup_failed`.
  칸: 시각 · 상태 · 롤백 기준 커밋(서비스 중이던 이미지) · 배포 직전 백업 · 배포 커밋 · 배포 ID · 배포 전 git HEAD.
  뒤 칸이 없는 예전 줄도 그대로 읽힌다 (예전 줄의 셋째 칸은 git HEAD). 롤백할 때 이 파일을 본다.
- **상태 확인**: 관리자 로그인 화면은 DB가 끊겨도 200이 나와서 아래를 모두 따로 확인한다.
  0. 서비스 중인 backend 이미지의 커밋 라벨 = 배포 커밋
  1. `https` 관리자 로그인 화면 200 (nginx → backend, 최대 60초 기다림. curl 대기 시간 포함)
  2. 대표 API `GET /api/v1/job-roles/` 200 (로그인 없이 열리는 API. nginx → backend → DB)
  3. backend 컨테이너에서 `SELECT 1`, `migrate --check` (적용 안 된 마이그레이션이 있으면 실패)
  4. Redis 채널 레이어로 메시지를 보내고 다시 받기 (채팅 실시간 전달이 쓰는 길. Redis가 죽으면 실패)
- **이미지 정리**: 이름이 없어진 옛 이미지 중 이 compose 프로젝트 라벨인 것만 지운다. 프로젝트 이름은
  `docker compose config` 결과에서 읽으므로(기본 `wekey`) 이름이 바뀌어도 필터가 같이 따라간다.
  같은 서버의 다른 이미지와 빌드 캐시는 건드리지 않는다.

## 배포 후 확인

- [ ] `http://` 로 열면 `https://` 로 이동
- [ ] 로그인 후 새로고침해도 로그인 유지
- [ ] 위키 편집 · 저장
- [ ] 채팅 실시간 송수신 (`wss://`)
- [ ] 파일 업로드 (6MB 제한)
- [ ] `/media/...` 직접 접근 404
- [ ] `/django-admin`, `/api/docs/` 는 관리자만
- [ ] 브라우저 콘솔 에러 없음
- [ ] (news 프로필을 켰으면) 기업 상세 '최근 뉴스'에 기사가 보임
- [ ] (search 프로필을 켰으면) 통합 검색에 위키 · 자료 · 공고 결과가 나옴

## 기업 뉴스 수집 (news 프로필)

`.env`에 `COMPOSE_PROFILES=news`를 넣으면 배포 때 아래 세 서비스가 같이 뜬다. 빼면 뜨지 않는다.

| 서비스 | 하는 일 |
| --- | --- |
| `news-db` | 뉴스 DB. 서비스 DB와 따로 있고, 처음 뜰 때 `data/postgres/init.sql`로 테이블을 만든다 (볼륨 `newsdata`) |
| `news-collector` | `data/main.py`. 뉴스 DB `company` 테이블의 기업마다 네이버 API를 검색하고 RSS도 모아 뉴스 DB에 저장한다. `NEWS_COLLECT_INTERVAL_SECONDS`(기본 600초)마다 반복 |
| `news-sync` | backend 이미지로 `sync_company_news`를 돌린다. 숨기지 않은 서비스 기업을 뉴스 DB `company`에 넣고(사용자가 추가한 기업 포함), 최근 30일 기사를 서비스 DB(`company_news`)로 복사한다. `NEWS_SYNC_INTERVAL_SECONDS`(기본 600초)마다 반복, 실패해도 다음 주기에 다시 한다 |

처음 켤 때 서버 `.env`에 넣을 값 (`.env.example` 참고):

```bash
COMPOSE_PROFILES=news
NEWS_POSTGRES_PASSWORD=<서비스 DB와 다른 무작위 값>
NAVER_CLIENT_ID=<네이버 검색 API>      # 비우면 RSS만 모은다
NAVER_CLIENT_SECRET=<네이버 검색 API>
```

그다음 평소처럼 `bash scripts/deploy.sh`. 확인:

```bash
docker compose logs --tail=20 news-collector   # 수집원마다 fetched · inserted 요약
docker compose logs --tail=5 news-sync          # "최근 30일 기사 N건 → 기업 뉴스 N건"
```

- 뉴스 DB는 배포 전 백업 대상이 아니다. 지워져도 다음 수집부터 다시 쌓인다.
- 사용자가 기업을 추가하면 다음 `news-sync` 때 뉴스 DB에 들어가고, 그다음 수집부터 기사가 잡힌다 (최대 20분쯤). 기업이 늘면 네이버 API 호출도 늘어난다 (기업 수 × 하루 144회).
- 이 경로는 Flink를 거치지 않아 기사 분류(`category`)가 모두 '기타'로 들어간다.

## 통합 검색 (search 프로필)

`.env`의 `COMPOSE_PROFILES`에 `search`를 넣으면(뉴스도 쓰면 `news,search`) 배포 때 아래 두 서비스가 같이 뜬다.

| 서비스 | 하는 일 |
| --- | --- |
| `elasticsearch` | 검색 엔진. nori 한국어 분석기가 든 이미지(`data/elasticsearch`)로 빌드한다. 바깥 포트는 열지 않는다 (볼륨 `esdata`) |
| `search-sync` | backend 이미지로 `rebuild_search_index`(위키 · 자료 · 공고 인덱스)와 `sync_activity_index`(반 활동 인덱스)를 돌린다. 시작할 때 한 번, 그 뒤 `SEARCH_REINDEX_INTERVAL_SECONDS`(기본 3600초)마다 반복하고, 실패해도 다음 주기에 다시 한다 |

평소 변경은 backend가 저장할 때 바로 인덱스에 반영한다. `search-sync`는 SQL로 들어온 공고나 빠진 변경을 맞춘다.

처음 켤 때 서버 `.env`에 넣을 값 (`.env.example` 참고):

```bash
COMPOSE_PROFILES=search                         # 뉴스도 쓰면 news,search
ELASTICSEARCH_URL=http://elasticsearch:9200
SEARCH_ES_HEAP=512m                             # ES 힙 크기 (기본 512m)
SEARCH_REINDEX_INTERVAL_SECONDS=3600            # 전체 재색인 주기(초, 기본 3600)
```

`ELASTICSEARCH_URL`을 비우면 검색 API만 503(`SEARCH_UNAVAILABLE`)을 돌려주고 나머지 기능은 그대로다.
그다음 평소처럼 `bash scripts/deploy.sh`. 확인:

```bash
docker compose logs --tail=10 search-sync      # "wiki: N건 색인" 같은 종류별 요약
docker compose exec elasticsearch curl -fsS 'http://localhost:9200/_cat/indices/wekey-*?v'
```

- 검색 인덱스는 배포 전 백업 대상이 아니다. 지워져도 다음 `search-sync` 때 서비스 DB에서 다시 만든다.

## 채용 공고 적재 (Wanted 실제 데이터)

Spark는 로컬 데이터 스택에만 있다. 수집 · 정제 · 직군 추론 · Export 검증은 로컬 Airflow DAG
`wekey_wanted_jobs_pipeline`으로 한다. 운영 서버에는 로컬에서 검증한 Export만 넘긴다.

`service_import_approved=false`인 데이터는 운영 서비스 DB에 자동으로 넣지 않는다. 데이터 이용 · 공유 권한도 따로 확인한다.

아래 명령의 기대 건수(`--expect-jobs` · `--expect-relations`)는 현재 Wanted v001 검증 배치 기준이다.
격리 검증은 공고 160건 · 기술 관계 149개, 운영 적재는 적재 대상 153건 · 기술 관계 145개(5-2)다.
다른 배치를 넣을 때는 그 배치에서 검증한 값으로 바꾼다.

### 1. 로컬 Export

`data/docs/jobs-wanted-pipeline.md`에 따라 DAG를 실행한다. 마지막 `export_and_verify` 태스크 로그의
`PREDICTION_PATH:` 값(HDFS 예측 경로)을 `PREDICTION_PATH` 환경 변수에 넣고, Spark 실행 환경에서 결과를 내보낸다.

```bash
PREDICTION_PATH=<export_and_verify 로그의 HDFS 경로>
spark-submit data/spark/jobs/jobs_export.py --mode export --input "$PREDICTION_PATH" > jobs_export.txt
```

`JOB_RECORD=` 줄 수와 `EXPORT_COMPLETE=` 건수가 같아야 한다 (현재 배치는 160건).

넘길 파일은 세 개다.

- `jobs_export.txt`: 정제 · 직군 추론을 마친 채용 공고
- `role_model.json`: 추론에 쓴 모델 메타데이터. 실제로 추론에 쓴 모델과 같아야 한다
- `SHA256SUMS.txt`: 두 파일의 SHA256 체크섬

```bash
sha256sum jobs_export.txt role_model.json > SHA256SUMS.txt
sha256sum -c SHA256SUMS.txt
```

원본 CSV는 커밋하지 않는다.

### 2. 격리 DB 검증

Wanted 전용 검증 DB에 연결된 Django 환경에서만 실행한다. 운영 backend 컨테이너에서는 실행하지 않는다.

- PostgreSQL DB `wekey_jobs_demo`, 사용자 `wekey_jobs`. 명령이 실제 연결의 DB 이름과 사용자도 검사한다
- 이름 검사와 별개로, 실제 접속 대상과 계정 권한이 운영 DB와 분리돼 있는지 직접 확인한다
- 전용 DB 설정과 마이그레이션을 마친 backend 환경에서 실행한다
- dry-run과 저장 모두 `--isolated`를 붙인다

```bash
python manage.py import_job_postings jobs_export.txt --isolated --expect-jobs 160 --expect-relations 149
```

dry-run은 트랜잭션 안에서 적재를 검증한 뒤 롤백한다. 기존 Wanted 공고가 없는 격리 DB에서는 다음처럼 나온다.

```text
input=160 inserted=160 existing=0 skipped=0 roles_filled=0 relations_inserted=149 relations_total=149 saved=False
```

격리 DB에 실제로 저장해야 할 때만 `--save`를 붙인다.

```bash
python manage.py import_job_postings jobs_export.txt --isolated --expect-jobs 160 --expect-relations 149 --save
```

### 3. 적재 정책 (격리 검증 전용)

`--isolated`를 붙였을 때만 적용한다. 운영 적재 정책은 5-1을 본다.

| 항목 | 기준 |
| --- | --- |
| 입력 기록 | `source=wanted` · `data_origin=real` · `dataset_purpose=demo` · `service_import_approved=false`. 하나라도 다르면 전체 실패 |
| 적재 대상 | `posting_import_allowed`를 따른다. `review_required`는 값만 보존하고 적재 여부에는 쓰지 않는다 |
| 게시일 | 원본에 없으면 null로 보존 |
| 경력 조건 | 해석할 수 없으면 null로 보존 |
| 마감 공고 | 적재한다. 노출은 조회 조건으로 거른다 |
| 문자열 길이 | 모델 상한(근무지 100자, 학력 200자 등) 안인지 검사만 하고 줄이지 않는다 |
| 스킬 | 검증된 후보만 저장. DB에 없는 slug가 있으면 전체 실패 |
| 필수 · 우대 | 둘 다 있으면 필수 |
| 직군 | `predicted_role`을 `job_roles`에 저장. 없으면 빈 배열 |
| 공고 중복 | `(source, source_id)` 기준 |
| 기존 공고 | 직군이 비어 있을 때만 채운다 |
| 합성 공고 | 새로 넣지 않는다. 지우는 것은 `--replace-synthetic`을 줄 때만 (4번) |
| 검증 | DB의 Wanted 공고 · 기술 관계가 입력과 정확히 같아야 한다 |

다시 실행해도 공고와 기술 관계가 중복으로 생기지 않는다.
모델이나 스킬 사전이 바뀌어 관계가 달라지면 따로 갱신 정책이 필요하다.

### 4. 기존 합성 공고 교체 (격리 DB 전용)

Wanted 공고를 넣으면서 기존 합성 공고를 지우려면 `--replace-synthetic`을 붙인다. 붙이지 않으면 합성 공고는 지우지 않는다.

이 옵션을 쓰면 `source=synthetic`인 공고와 거기에 연결된 스크랩 · 매칭 점수 · 기술 관계가 함께 지워진다.
삭제와 Wanted 공고 적재는 한 트랜잭션이라 검증에 실패하면 모두 롤백되고, 적재 대상이 0건이면 삭제를 거부한다.

#### 4-1. 교체 Dry-run

전용 격리 DB 환경에서 실행한다 (연결 조건은 2번과 같다).

```bash
python manage.py import_job_postings jobs_export.txt \
    --source wanted \
    --isolated \
    --replace-synthetic \
    --expect-jobs 160 \
    --expect-relations 149
```

`--save`가 없으면 합성 공고 삭제와 Wanted 공고 적재를 모두 롤백한다.
결과의 `synthetic_removed` · `scraps_removed` · `match_scores_removed`로 지워질 공고 · 스크랩 · 매칭 점수 수를 확인한다.

#### 4-2. 격리 DB 저장

dry-run 결과와 삭제 대상을 확인했고 격리 DB 교체가 승인됐을 때만 실행한다. 이 명령은 운영 서비스 DB에 쓰지 않는다.

```bash
python manage.py import_job_postings jobs_export.txt \
    --source wanted \
    --isolated \
    --replace-synthetic \
    --expect-jobs 160 \
    --expect-relations 149 \
    --save
```

### 5. 운영 서비스 반영

운영 적재는 `--isolated` 없이 실행하고, 아래 5-1 정책을 따른다.
Wanted 원본 · 파생 데이터의 이용 권한과 서비스 적재 정책을 확인하고, 승인된 Export만 운영 DB에 넣는다.

#### 5-1. 운영 적재 정책

| 항목 | 운영 정책 |
| --- | --- |
| 입력 기록 | `source`가 `--source` 값(`wanted` 또는 `synthetic`)과 같고 `dataset_purpose=demo` |
| 적재 대상 | `posting_import_allowed`이고 `posting_review_required`가 아닌 공고 |
| 마감 공고 | 상시 채용이 아니고 마감일이 지났으면 제외 |
| 등록일 누락 | 적재 시각 사용 |
| 경력 조건 누락 | 원문에서 추출하고, 추출하지 못하면 경력 무관 |
| 근무지 | 30자를 넘으면 앞의 시 · 구만 사용 |
| 학력 | 30자를 넘으면 줄임표로 줄인다 |
| 기존 공고 | 직군이 비어 있을 때만 채우며 등록일은 유지 |
| 기술 관계 | DB에 없는 스킬 slug가 있으면 전체 실패 |
| 합성 공고 교체 | `--replace-synthetic`을 명시한 경우만 수행 |
| 검증 실패 | 전체 트랜잭션 롤백 |

경력 조건 추출 예시:

- 경력 3년 이상: 경력 3년 이상
- 신입-경력 5년: 경력 무관, 0~5년
- 추출할 수 없는 경우: 경력 무관

#### 5-2. 운영 적재 Dry-run

운영 DB 접속 대상, 백업 상태, Export 체크섬을 먼저 확인한다.
`--replace-synthetic`은 기존 합성 공고와 거기에 연결된 스크랩 · 매칭 점수 · 기술 관계를 함께 지운다.

12/22 시연 배치의 첫 운영 적재는 입력 160건 중 적재 대상 153건, 제외 7건, 기술 관계 145개였다.

```bash
docker compose exec -T backend python manage.py import_job_postings - \
    --source wanted \
    --replace-synthetic \
    --expect-jobs 153 \
    --expect-relations 145 \
    < jobs_export.txt
```

결과에서 적재 대상 · 제외 건수, 기술 관계 수, `synthetic_removed` · `scraps_removed` · `match_scores_removed`,
`saved=False`를 확인한다. dry-run은 모든 변경을 롤백한다.
마감일 판정은 실행 시각에 따라 달라지므로, 이전 적재 건수와 다르면 원인을 확인한 뒤 진행한다.

#### 5-3. 운영 DB 저장

dry-run 결과와 삭제 대상을 확인했고 운영 반영이 승인됐을 때만 실행한다.

```bash
docker compose exec -T backend python manage.py import_job_postings - \
    --source wanted \
    --replace-synthetic \
    --expect-jobs 153 \
    --expect-relations 145 \
    --save \
    < jobs_export.txt
```

이미 Wanted 공고가 있으면 `inserted` 대신 `existing`으로 집계될 수 있다. 다시 실행해도 기존 공고의 등록일과 기술 관계는
덮어쓰지 않는다. 기존 데이터와 입력의 공고나 기술 관계가 다르면 검증에 실패하므로, 그때는 따로 갱신 정책을 정해야 한다.

#### 5-4. 매칭 점수 재계산

운영 적재가 성공한 뒤 실행한다.

```bash
docker compose exec backend python manage.py refresh_all_job_matches --save
```

### 6. 추천 직군 모델 확인

마이페이지 추천 직군(`method: spark_ml`)은 공고 적재와 별개로 모델 메타데이터가 필요하다.

승인된 `role_model.json`을 서버에 두고, 배포할 때 셸 환경 변수 `WEKEY_ENABLE_ROLE_MODEL=1`을 붙인다.
`.env`에 넣는 값이 아니다. 그러면 `deploy.sh`가 `docker-compose.roles.yml`을 더해 파일을 backend의
`/app/role_model.json`에 읽기 전용으로 붙이고, 상태 확인 때 모델을 읽을 수 있는지도 본다.
파일 위치는 `WEKEY_ROLE_MODEL_PATH`로 바꿀 수 있다 (기본 `backend/role_model.json`).

```bash
WEKEY_ENABLE_ROLE_MODEL=1 bash scripts/deploy.sh
```

켠 뒤에는 재배포 · DB 복원(`restore-db.sh`) 때마다 같은 값을 붙인다. 빠지면 backend가 모델 없이 다시 뜬다.
`.env`의 `COMPOSE_FILE`(`docker-compose.yml:docker-compose.prod.yml`)로 `docker compose up`을 직접 치면
`docker-compose.roles.yml`이 빠진다.

보유 기술이 등록된 계정으로 다음 API를 호출해 응답의 `method`가 `spark_ml`인지 확인한다.

```text
GET /api/v1/users/me/recommended-roles/
```

이 확인은 모델 연결 검증일 뿐, 채용 공고 운영 DB 적재 승인을 뜻하지 않는다.

## 자주 쓰는 명령

```bash
docker compose ps
docker compose logs -f --tail=100 backend
docker compose restart backend
docker compose exec backend python manage.py shell
docker system df          # 디스크 확인
```

백업은 VM 디스크(`backups/`)에만 있어서 VM이 사라지면 같이 사라진다.
발표 전 · 큰 배포 전에는 내 컴퓨터로도 받아 둔다 (내 컴퓨터에서 실행):

```bash
gcloud compute scp <VM 이름>:~/wekey/backups/<파일>.sql.gz . --zone asia-northeast3-a
```

## DB와 업로드 파일(media)

| | DB | 업로드 파일 (`/app/media`, Docker 볼륨 `wekey_media`) |
| --- | --- | --- |
| 자동 백업 | 배포마다 (`deploy.sh`) | 없음 |
| 배포 · 재시작 | migrate만 | 건드리지 않음 (볼륨은 `down -v`를 하지 않는 한 남는다) |
| DB 되살리기 · 취소 | 바뀐다 | **건드리지 않는다** |

- 앱은 한 번 저장한 업로드 파일을 지우지 않는다 (저장 직후 DB 저장이 실패한 경우만 지운다).
  그래서 DB를 예전 시점으로 되살려도 **DB가 가리키는 파일은 모두 남아 있다.** 백업 뒤에 올라온 파일은 DB에서 가리키지 않는
  파일로 남을 뿐 화면에는 영향이 없다. 정리는 하지 않는다 (디스크 사용량이 문제가 될 때 따로 정한다).
- 파일을 지우는 기능이 생기면 이 정책을 다시 본다: DB를 되살렸을 때 가리키는 파일이 없을 수 있다.
- VM 디스크가 사라지는 경우에 대비해 발표 전에는 업로드 파일도 받아 둔다 (서버에서 만든 뒤 위처럼 `gcloud compute scp`):

  ```bash
  cd ~/wekey
  f="backups/media-$(date +%Y%m%d_%H%M%S).tar.gz"
  # 컨테이너는 읽기만 하고 파일은 내 셸이 쓴다: 파일 주인이 root가 되지 않고 umask 077로 600이 된다
  (umask 077 && docker run --rm -v wekey_media:/media:ro alpine tar czf - -C /media . > "$f")
  # 검증: 압축이 온전한지, 볼륨의 파일 수와 백업 안의 파일 수가 같은지
  gzip -t "$f" && tar tzf "$f" | grep -vc '/$'
  docker run --rm -v wekey_media:/media:ro alpine sh -c 'find /media -type f | wc -l'
  ls -l "$f"    # -rw------- 이어야 한다
  ```

  `-v "$PWD/backups":/out`처럼 폴더를 컨테이너에 붙여 쓰면 파일 주인이 root(권한 644)가 되어, 다음 배포의
  백업 권한 정리(`chmod 600`)가 실패하고 일반 계정으로 지울 수도 없다. 그래서 표준 출력으로 받는다.

**내 컴퓨터로 받은 백업 다루기**: DB · 업로드 백업에는 사용자 이메일 · 비밀번호 해시 · 업로드 파일이 모두 들어 있다.
- 서버의 `backups/`는 폴더 `700` · 파일 `600`(내 계정만)이다. 받은 파일도 내 컴퓨터에서 `chmod 600` 한다.
- 클라우드 동기화 폴더(iCloud · Google Drive 등)나 메신저 · Notion · 레포에 두지 않는다.
- 다음 백업을 받거나 발표 · 시연이 끝나면 내 컴퓨터의 옛 백업은 지운다(휴지통까지 비운다).
  서버 쪽 DB 백업은 `deploy.sh`가 개수에 맞춰 정리하고, media 백업은 자동 정리 대상이 아니라 받은 뒤 서버에서도 직접 지운다.

## DB 백업 되살리기

`scripts/restore-db.sh`로 한다. **지금 DB는 지우지 않는다.** 이번 작업만 쓰는 별도 DB(`wekey_restore_<시각>`)를 새로 만들어
넣고 검증한 뒤, 이름만 바꿔 전환한다. 지금 DB는 `wekey_before_<시각>`으로 남는다. 배포와 같은 잠금을 쓴다.

```bash
cd ~/wekey
bash scripts/restore-db.sh backups/<되살릴 파일>.sql.gz
```

| 단계 | 하는 일 | 실패하면 |
| --- | --- | --- |
| 1. 사전 확인 | gzip 검사, 덤프 끝 표시, 커밋 안 된 변경, **backend 이미지 커밋 = git HEAD**(다르면 HEAD로 다시 빌드), 쓸 DB 이름(63자 이하, 이미 있거나 조회가 실패하면 멈춤) | 멈춤. 서비스 · 이미지 그대로 |
| 2. 넣기 | `CREATE DATABASE wekey_restore_<시각>`(이미 있으면 실패, 지우지 않음) 후 `psql -v ON_ERROR_STOP=1 --single-transaction` | 이번에 만든 DB만 지우고 멈춤. 서비스 그대로 |
| 3. 검증 | 아래 무결성 검사 + HEAD 이미지로 `migrate --check`, 그다음 `yes` 입력 | 멈춤. 서비스 그대로 |
| 4. 전환 | web · backend 멈춤 → 두 DB 이름 바꾸기를 한 트랜잭션으로 | 이름은 안 바뀜. 원래 DB · 원래 이미지로 다시 띄우고 확인 |
| 5. 확인 | **backend만** HEAD 이미지로 띄워 `SELECT 1` · `migrate --check` · 이미지 커밋 → 통과하면 web 시작 → **HTTP 확인** | backend 실패: 자동으로 원래 DB로 되돌림 (아래) |

**1. 이미지와 코드 맞추기**: 롤백으로 `git switch --detach <커밋>`을 해도 Docker 이미지는 그대로라, 그냥 두면 버전 A의 DB를
버전 B의 이미지로 검증하게 된다. 그래서 backend 이미지의 커밋 라벨(`org.wekey.commit`)이 지금 HEAD와 다르면 HEAD로
다시 빌드하고, 검증(`migrate --check`, `RESTORE_MIGRATE=1`의 migrate)과 전환 뒤 backend 모두 그 이미지로 실행한다.
빌드하는 동안 지금 서비스 중인 backend 컨테이너는 그대로 돌고, 전환 전에 멈추면 이미지 이름표를 원래 이미지로 되돌린다.

**3. 무결성 검사** (전환 전에, 되살린 DB에 대고):

- 덤프에 핵심 테이블(`django_migrations`, `app_user`)이 들어 있는지
- **테이블별 행 수**: 덤프 파일의 테이블마다 데이터 줄 수와 되살린 DB의 `count(*)`가 모두 같은지 (다르면 차이를 보여 주고 멈춤)
- **확장**: 덤프가 만든 확장(`vector` 등)이 모두 있는지
- **제약 조건 수**: PK · UNIQUE · FK · CHECK · EXCLUDE 개수가 덤프와 같은지
- **마이그레이션**: HEAD가 백업보다 새 마이그레이션을 가지면 멈춘다. 롤백이면 코드를 먼저 그 배포의 롤백 기준 커밋으로
  돌린 뒤 다시 실행한다 (아래 롤백). 데이터만 되살리고 코드는 지금 그대로 쓰려면
  `RESTORE_MIGRATE=1 bash scripts/restore-db.sh <파일>`: 되살린 DB에 HEAD 이미지의 마이그레이션을 적용한 뒤 전환한다.

**5. 확인이 실패하면**: web을 열기 전이라 새 DB에 사용자 쓰기가 없었으므로, 스크립트가 바로 원래 DB로 이름을
되돌리고(`wekey` → `wekey_failed_<시각>`, `wekey_before_<시각>` → `wekey`), backend 이미지도 원래 이미지로 되돌려 띄운다.
되돌린 서비스도 **backend `SELECT 1` · `migrate --check` → web 시작 → HTTP 확인**을 똑같이 통과해야 `RESTORE_REVERTED`로 끝난다.
하나라도 실패하면 web을 멈추고 `RESTORE_REVERT_FAILED`.

**web · backend는 `up -d --no-deps`로 띄운다.** `docker compose start web`은 의존 관계를 따라 backend-init까지 실행하는데,
그 컨테이너가 다른 버전 이미지로 남아 있으면 방금 넣은 DB에 그 버전의 migrate가 적용된다 (격리 환경에서 확인한 문제).

**HTTP 확인**: 서버 안에서 `https://<도메인>`(443)으로 관리자 로그인 화면 200(최대 60초)과 대표 API `GET /api/v1/job-roles/` 200(최대 10초). 모두 합쳐 최대 약 70초.
컨테이너 시작 명령의 성공만으로는 성공 · 되돌림을 표시하지 않는다.

결과는 마지막 줄 표시와 종료 코드로 알 수 있다:

| 표시 | 종료 코드 | 상태 · 할 일 |
| --- | --- | --- |
| `RESTORE_SUCCEEDED` | 0 | 새 DB로 서비스 중 (backend · HTTP 확인 통과). 이전 DB는 `wekey_before_<시각>` |
| `RESTORE_ABORTED` | 1 | 전환 전에 멈춤. 서비스 DB · 이미지는 그대로 (이름 바꾸기 실패로 멈춘 경우는 다시 띄운 서비스의 HTTP 확인까지 통과) |
| `RESTORE_REVERTED` | 2 | 새 DB 확인 실패 → 원래 DB · 원래 이미지로 되돌렸고 HTTP 확인도 통과. 들어온 DB는 `wekey_failed_<시각>` |
| `RESTORE_REVERT_FAILED` | 3 | 되돌리기나 되돌린 서비스 확인이 실패. **web은 멈춘 상태**(사용자 쓰기 없음). 아래 "되돌리기가 실패했을 때" |
| `RESTORE_WEB_FAILED` | 4 | 새 DB · backend는 정상, web 시작이나 HTTP 확인만 실패. web은 멈춘 상태(사용자 접속 없음). `docker compose logs web` 확인 후 `docker compose up -d --no-deps web` → `bash scripts/restore-db.sh --check` |

- 3번에서 보여 주는 사용자 수 같은 숫자는 백업 전에 화면에서 본 값과 비교한 뒤 `yes`를 입력한다.
- **`yes` 확인이 생략되는 경우는 하나뿐이다**: 명령 앞에 `RESTORE_YES=1`을 직접 붙였을 때.
  - 답은 표준 입력이 아니라 터미널(`/dev/tty`)에서만 받는다. 파이프(`echo yes |`)로는 넘어가지 않고,
    cron 등 터미널이 없는 실행은 답을 못 받아 **취소**된다.
  - `.env`는 이 값을 읽지 않는다. `RESTORE_YES`는 `.env` · crontab · 다른 스크립트에 넣지 않는다.
    `sudo`는 기본으로 환경 변수를 넘기지 않으므로 `RESTORE_YES=1 sudo ...`로도 생략되지 않는다(배포 · 복원은 sudo 없이 실행).
  - 사람이 화면의 숫자를 이미 확인한 뒤 같은 명령을 다시 돌릴 때만 쓴다.
- DB 이름이 있는지 조회하는 명령 자체가 실패하면 "없음"으로 보지 않고 멈춘다.

### 되살리기 취소

성공한 뒤에 되살린 DB에 문제가 있으면 남겨 둔 이전 DB로 되돌린다. 되살리기와 같은 스크립트 · 같은 안전장치를 쓴다:

```bash
bash scripts/restore-db.sh --undo wekey_before_<시각>
```

1. 사전 확인: 배포 잠금, 커밋 안 된 변경, backend 이미지 커밋 = HEAD(다르면 다시 빌드), 되돌아갈 DB가 있는지(조회 실패와 없음을 나눔),
   남겨 둘 이름(`wekey_undone_<시각>`)이 비어 있는지
2. **지금 DB 백업**: `backups/before-undo-<시각>.sql.gz`. 되살린 뒤 쌓인 사용자 데이터가 여기와 `wekey_undone_<시각>`에 남는다.
   백업이 실패하거나 gzip · 덤프 끝 표시 검사를 통과하지 못하면 되돌리지 않고 멈춘다 (`deploy.sh` 정리에서 지우지 않는 이름)
3. 되돌아갈 DB에 HEAD 이미지로 `migrate --check` → `yes` 입력
4. · 5. 전환과 확인은 되살리기와 같다 (backend 확인 실패면 자동으로 다시 되돌리고, 되돌린 서비스도 HTTP까지 확인)

종료 코드 · 표시도 위 표와 같다.

### 되돌리기가 실패했을 때 (`RESTORE_REVERT_FAILED`)

web은 멈춰 있어 사용자 쓰기는 없다. 스크립트가 마지막에 보여 준 DB 이름을 보고 원래 DB를 `wekey`로 돌린 뒤,
`--check`로 서비스 확인까지 통과해야 끝난다. **`wekey_*`는 지우지 않는다.**

```bash
docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d postgres -l'     # 1. DB 이름 확인
# 2. (이름이 아직 안 돌아갔을 때만) 두 이름을 한 트랜잭션으로 바꾼다
docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 --single-transaction -U "$POSTGRES_USER" -d postgres \
  -c "ALTER DATABASE wekey RENAME TO wekey_failed_<시각>" -c "ALTER DATABASE wekey_before_<시각> RENAME TO wekey"'
git switch --detach <원래 서비스 커밋>       # 3. 코드를 원래 DB의 커밋으로
GIT_SHA=$(git rev-parse HEAD) docker compose build backend
docker compose up -d --no-deps backend       # backend-init(migrate)은 돌리지 않는다
docker compose up -d --no-deps web           # start web은 backend-init까지 실행하므로 쓰지 않는다
bash scripts/restore-db.sh --check           # 4. SERVICE_OK가 나와야 끝 (잠금을 잡고 backend DB · HTTP · Redis 확인)
```

**남은 DB 정리**: `wekey_before_<시각>` · `wekey_failed_<시각>` · `wekey_undone_<시각>`은 자동으로 지우지 않는다.
DB 하나가 서비스 DB만큼 디스크를 쓰므로, 복원 후 **며칠(발표 · 시연이 끝날 때까지) 문제가 없으면** 지운다. 지운 DB는 되돌릴 수 없다:

```bash
docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d postgres -l'   # 이름 확인
docker compose exec -T postgres sh -c 'dropdb -U "$POSTGRES_USER" wekey_before_<시각>'
```

## 되돌리기 (롤백)

새 배포에서 문제가 생기면 **그 배포의 롤백 기준 커밋(배포 전에 서비스 중이던 이미지)과 직전 백업**으로 돌린다.
둘 다 `backups/deploy-history.tsv`의 그 배포 `start` 줄에 있다. git HEAD는 빌드 실패 등으로 서비스 버전과 다를 수 있어 쓰지 않는다.
가장 최근 파일이 아니라 그 줄에 적힌 백업을 쓴다. 문제 배포 뒤 다시 배포했다면(`--no-pull` 포함) 가장 최근 파일은
이미 마이그레이션이 적용된 뒤의 백업이기 때문이다.

```bash
cd ~/wekey
bash scripts/restore-db.sh --list
# 시각 · 롤백 기준 커밋 · 백업 파일이 남아 있는지(있음/없음) · 그 배포의 결과(ok/failed) · 배포 직전 백업
```

**라벨이 없던 예전 이미지에서 처음 배포한 줄은 주의한다.** 그 배포는 서비스 중이던 이미지에 커밋 라벨이 없어서
롤백 기준 커밋 칸에 실제 서비스 버전 대신 그때의 git HEAD가 들어갔다(배포 화면에 "커밋 라벨이 없어" 경고가 나온 배포).
그 전에 빌드가 실패해 HEAD만 앞서 나가 있었다면 이 값이 실제 서비스 버전보다 새 커밋일 수 있다. 이 줄로 롤백할 때는
`git log --oneline`과 그 배포 직전 배포 기록(`deploy-history.tsv`의 앞 `ok` 줄의 배포 커밋 칸)을 비교해 실제로 서비스되던
커밋을 확인한 뒤 그 커밋으로 돌린다. 라벨이 붙은 뒤의 배포는 해당하지 않는다.

**되돌릴 수 있는 범위**: 백업은 최근 `BACKUP_KEEP`개(기본 7)와 최근 `BACKUP_KEEP`번 성공한 배포의 직전 백업만 남는다. 백업이 "없음"인 배포는 서버 백업으로
되돌릴 수 없고, 내 컴퓨터에 받아 둔 사본이 있을 때만 그 파일을 `backups/`에 올려서 쓴다. 롤백을 시작하기 전에
고른 줄이 "있음"인지 먼저 본다. 더 오래 남기려면 `BACKUP_KEEP=14 bash scripts/deploy.sh`처럼 늘린다.

1. 마이그레이션이 없던 배포면 코드만 돌린다.

   ```bash
   git switch --detach <롤백 기준 커밋>
   bash scripts/deploy.sh --no-pull
   ```

2. 마이그레이션이 있던 배포면 코드를 먼저 롤백 기준 커밋으로 돌리고(`git switch --detach <롤백 기준 커밋>`),
   위의 "DB 백업 되살리기"로 **그 줄의 백업 파일**을 넣은 뒤 `bash scripts/deploy.sh --no-pull`을 한다.
   `restore-db.sh`는 backend 이미지를 그 커밋으로 다시 빌드해 검증 · 전환하므로, 버전 B 이미지로 버전 A DB를
   검증하거나 의도하지 않은 마이그레이션이 적용되지 않는다. 롤백에서는 `RESTORE_MIGRATE=1`을 쓰지 않는다.
   이어서 `deploy.sh --no-pull`이 web까지 그 커밋으로 다시 빌드한다. 이때 만드는 새 백업은 되살린 상태의 백업이라 문제없다.

- 원인을 고친 커밋이 `master`에 머지되면 `git switch master` 후 평소처럼 `deploy.sh`를 실행한다.

## 문제 해결

| 증상 | 원인 · 조치 |
| --- | --- |
| 무한 리다이렉트 | Cloudflare SSL/TLS가 `Flexible` → `Full (strict)` |
| 526 Invalid SSL certificate | 서버에 Origin 인증서가 없거나 호스트 이름 · 경로가 틀림 |
| 521 / 522 | Cloudflare가 서버에 못 붙음: VM 꺼짐, 443 방화벽, web 컨테이너 안 뜸 |
| 502 Bad Gateway | backend가 안 떴거나 죽음: `docker compose logs backend backend-init` |
| 400 Bad Request | `ALLOWED_HOSTS`에 도메인 누락 |
| CSRF 403 | `CSRF_TRUSTED_ORIGINS`에 `https://` 빠짐 |
| 새로고침하면 로그아웃 | https가 아니거나 `COOKIE_SECURE` 설정 문제 |
| 빌드 중 `Killed` | 메모리 부족: `swapon --show` 확인, 필요하면 VM 사양 올리기 |

## 참고

- **로그와 인증 정보**: WebSocket은 JWT를 쿼리(`?token=...`)로 보낸다. 그래서
  - nginx 액세스 로그는 모든 경로에서 쿼리를 뺀 경로만 남기고, Referer도 쿼리를 뺀 주소만 남긴다 (`no_query` 형식).
    `Authorization` · `Cookie` 헤더는 남기지 않는다.
  - nginx error log는 upstream 오류 때 요청 줄과 Referer를 쿼리째 남긴다. `/ws/`는 error log를 `crit` 이상만 남겨
    토큰이 든 줄이 쓰이지 않게 했다 (연결 실패는 액세스 로그의 502와 backend 로그로 본다).
    다른 경로는 Referer에 토큰이 든 주소가 올 일이 없어(프론트 주소에 토큰을 넣지 않음) 기본 수준 그대로 둔다.
  - daphne 액세스 로그는 쿼리까지 남겨서 끈다 (`--access-log /dev/null`, `backend/Dockerfile`). 접속 기록은 nginx 액세스 로그로 본다.
    Django 앱 로그(`Not Found: /경로` 등)는 쿼리 없이 경로만 남기고 요청 헤더는 남기지 않는다.
  - 합성 토큰(쿼리 · Referer · `Authorization` · `Cookie`)으로 요청해 nginx(액세스 · 오류) · backend 로그에 남지 않는 것을 확인했다
    (`/ws/` 502 포함). `/api/` 등 다른 경로는 upstream 오류 때 nginx error log에 쿼리(검색어 등)가 남을 수 있다.
  - 근본 정리(토큰을 쿼리 대신 첫 메시지 등으로 넘기기)는 후속 작업이다.
- 로컬에서 `docker compose up`은 여전히 http(80)만 쓴다 (`nginx/nginx.conf`). 운영만 `docker-compose.prod.yml`이
  `nginx/nginx-https.conf`로 바꿔 끼운다. 경로 규칙은 `nginx/snippets/`에서 같이 쓴다.
- Cloudflare 뒤라 nginx 로그의 접속 IP는 Cloudflare IP다. 실제 IP는 `CF-Connecting-IP` 헤더에 있다.
  nginx는 클라이언트가 보낸 `X-Forwarded-For`를 이어 붙이지 않고 `$remote_addr`(Cloudflare IP)로 덮어써서
  backend에 넘긴다. 로그의 마지막 칸(`$http_x_forwarded_for`)은 클라이언트가 보낸 값 그대로라 참고만 한다.
  지금 백엔드는 접속 IP를 쓰는 기능이 없어 따로 설정하지 않았다. IP 기반 제한이나 로그가 필요해지면 nginx에
  `set_real_ip_from <Cloudflare 대역>` + `real_ip_header CF-Connecting-IP`를 넣는다. 이 헤더는 누구나 보낼 수 있으므로
  **Cloudflare 대역에서 온 요청일 때만** 믿도록 `set_real_ip_from`을 반드시 같이 쓴다.
  Django가 믿는 프록시 헤더는 `X-Forwarded-Proto` 하나뿐이고 nginx가 항상 `$scheme`으로 덮어쓴다.
  운영 주소에 위조 헤더를 보내 확인한 결과 (2026-12-13, Cloudflare 경유):
  - `X-Forwarded-Proto: http` · `X-Forwarded-For` · `X-Forwarded-Host` · `X-Real-IP` · `Forwarded`: 모두 평소와 같은 200 응답.
    리다이렉트나 Host 오류가 없다 (nginx가 덮어쓰고, Django는 `X-Forwarded-Host`를 쓰지 않는다)
  - `CF-Connecting-IP` 위조: Cloudflare가 403(error 1000)으로 막는다. 그래서 Cloudflare를 거친 요청의 이 헤더는 믿을 수 있다
  - 서버 IP로 직접 붙으면 Cloudflare를 거치지 않아 WAF와 이 헤더 차단을 우회할 수 있다. 처음에는 열려 있어서
    (API 200, 위조한 `CF-Connecting-IP`도 통과) 같은 날 GCP 방화벽 80 · 443을 Cloudflare 대역으로만 제한했고,
    이후 서버 IP 직접 접속은 시간 초과, 도메인 접속은 정상인 것을 확인했다.

## Bluesky 실시간 집계

Kafka · Flink · 수집기를 서비스와 **다른 Compose 프로젝트(`wekey-bluesky`)** 로 띄운다. 같은 프로젝트로 띄우면
`deploy.sh`의 `--remove-orphans`가 재배포 때 지운다. 메모리를 2.5GB쯤 써서 8GB 이상 서버에서만 켠다.
서비스를 먼저 배포한 뒤(`bluesky_skill_mention` 테이블이 있어야 한다) 켠다.

```bash
cd ~/wekey
bsky() { docker compose -p wekey-bluesky -f docker-compose.bluesky.yml -f docker-compose.bluesky.standalone.yml --profile bluesky "$@"; }
BSKY_SERVICES="bluesky-zookeeper bluesky-kafka bluesky-kafka-init bluesky-checkpoint-init bluesky-jobmanager bluesky-taskmanager bluesky-job-submit bluesky-collector"
bsky build bluesky-jobmanager bluesky-collector
bsky up -d $BSKY_SERVICES
bsky ps -a --format '{{.Service}}'   # bluesky-로 시작하는 서비스만 나와야 한다
```

`up -d`에는 서비스 이름을 꼭 적는다. 이름 없이 띄우면 설정이 섞였을 때(`COMPOSE_FILE` 등) 웹 · PostgreSQL · Redis까지
`wekey-bluesky` 프로젝트로 한 벌 더 떠서 포트와 공유 네트워크의 컨테이너 이름이 충돌한다.
`bsky`와 `BSKY_SERVICES`는 그 터미널에서만 유지된다. 새로 접속하면 앞의 세 줄을 다시 실행한다.

```bash
bsky exec -T bluesky-jobmanager curl -fsS http://localhost:8081/jobs/overview   # state가 RUNNING
bsky stop $BSKY_SERVICES                                                        # 끄기 (데이터는 남는다)
```

서비스를 재배포해도 이 컨테이너는 그대로 돈다. `data/`의 Bluesky 코드가 바뀌었을 때만 `bsky build`부터 다시 한다.

**VM이나 JobManager가 재시작되면 Flink Job은 저절로 돌아오지 않는다.** `jobs`가 비어 있으면 체크포인트로 복원한다.

```bash
CP=$(bsky exec -T bluesky-jobmanager sh -c 'ls -td /opt/flink/checkpoints/*/chk-*/ | head -1'); CP=${CP%/}; echo "$CP"
bsky exec -T bluesky-jobmanager python3 /opt/flink/usrlib/consumer/bluesky_submit.py --restore "$CP"
```

## GitHub 트렌드 스냅샷

`docker-compose.prod.yml`이 `data/.gh-output`을 backend에 읽기 전용으로 붙이므로 따로 할 일은 없다.

- 호스트 경로: `data/.gh-output/latest.json`
- backend 경로: `/opt/gh-output/latest.json`
- 스냅샷이 없어도 서비스는 정상으로 뜬다. 폴더가 없으면 배포 때 Docker가 만든다.
- `refresh-gharchive.sh`가 새 스냅샷을 검증한 뒤 임시 파일에 쓰고 `latest.json`을 원자적으로 교체한다.
  갱신할 때 컨테이너를 재시작하지 않아도 된다.

아래 첫 갱신을 돌린 뒤, 배포하는 사람이 서버에서 파일 권한과 backend에서 읽히는지 확인한다.

```bash
ls -l data/.gh-output/latest.json                                       # -rw-r--r-- 이어야 한다
docker compose exec backend test -r /opt/gh-output/latest.json && echo ok
```

수집 · 집계 · 갱신 정책은 [GH Archive 운영 문서](../data/GHARCHIVE.md)를 본다.

### 서버에서 매시간 갱신

`scripts/refresh-gharchive.sh`가 Spark 컨테이너 하나를 잠깐 띄워 최근 48시간을 수집 · 집계하고 `latest.json`을 바꾼다.
Airflow · HDFS는 필요 없다. 서비스 compose와 따로 돌아서 `deploy.sh`와 서로 영향이 없다.

- 원본이 1시간 단위로 올라와서 화면의 기준 시각은 현재보다 1~2시간 늦다.
- 메모리는 최대 2GB로 제한한다. **메모리 4GB 서버에서는 켜지 않는다** (8GB 이상).
- 언어 조회(요청 최대 200번) 때문에 한 번에 30분쯤 걸린다. 앞 실행이 안 끝났으면 다음 실행은 건너뛴다.
- 실패하거나 언어를 하나도 확인하지 못하면(토큰 만료 등) 기존 스냅샷이 그대로 남는다.
- 원본 · Parquet · 언어 캐시는 Docker 볼륨 `wekey-gharchive`에 두고, 48시간이 지난 원본 · Parquet은 지운다.

1. GitHub 토큰(공개 저장소 읽기 전용)을 서버의 `data/.env`에 넣는다. 루트 `.env`에 넣으면 backend 컨테이너에도
   전달되므로 넣지 않는다. 토큰이 만료되면 같은 곳에서 바꾼다.

   ```bash
   cd ~/wekey
   touch data/.env && chmod 600 data/.env
   nano data/.env    # GHARCHIVE_GITHUB_TOKEN=<토큰>
   ```

2. 한 번 직접 돌려 확인한다. 마지막에 `완료:`가 나와야 한다.

   ```bash
   nohup bash scripts/refresh-gharchive.sh > ~/gharchive.log 2>&1 &
   grep -E "GH_|중단|Error|완료" ~/gharchive.log
   ```

3. 매시 20분에 돌도록 등록한다. 로그는 마지막 실행 것만 남는다.

   ```bash
   (crontab -l 2>/dev/null; echo '20 * * * * bash $HOME/wekey/scripts/refresh-gharchive.sh > $HOME/gharchive.log 2>&1') | crontab -
   crontab -l
   ```

끄려면 `crontab -e`에서 그 줄을 지운다. 이미지를 다시 만들려면 `docker image rm wekey-gharchive:3.5.4` 후 다시 실행한다.
