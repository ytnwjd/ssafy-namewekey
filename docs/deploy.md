# 운영 배포

웹 스택(postgres · redis · backend · web)을 운영 서버 한 대에 Docker Compose로 띄운다.
데이터 파이프라인(`data/`)은 이 문서 범위 밖이다.

```
브라우저 ──https── Cloudflare (Proxied) ──https── 서버 nginx(web) ── backend(daphne) ── postgres · redis
```

| 항목 | 값 |
| --- | --- |
| 서버 | GCP Compute Engine, 서울(`asia-northeast3`), e2-medium 이상, Ubuntu 24.04 LTS, 디스크 30GB |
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

관리자 화면에서 반(16기 대전 5반)을 만들고, 반 채팅방이 생겼는지 확인한다.
팀원 가입 → 관리자 승인 흐름을 한 번 돌려 본다.

운영 계정 규칙: 루트 계정은 공유하지 않고 사람마다 따로 만든다.
비밀번호는 다른 서비스와 겹치지 않는 값으로 하고 비밀번호 관리자에만 보관한다.

## 재배포

`master`에 머지된 뒤 서버에서. **배포 폴더는 서버에 하나(`~/wekey`)만 쓴다.** compose 프로젝트 이름이 `wekey`로
고정이라 다른 폴더에서 실행해도 같은 컨테이너 · DB를 건드리는데, `backups/`와 배포 기록은 폴더마다 따로 생기기 때문이다.

```bash
cd ~/wekey && bash scripts/deploy.sh
```

`deploy.sh` 순서: 사전 확인(.env · 인증서 · `BACKUP_KEEP` · 커밋 안 된 변경 · Docker 연결) → DB 백업 → `git pull --ff-only` → 빌드 →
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
- **커밋 안 된 변경**: `git status`에 수정 · 새 파일이 있으면 멈춘다. 서버에서는 코드를 고치지 않는다.
- **기존 DB 확인**: postgres 컨테이너 · DB 볼륨 조회가 실패하면(Docker 오류) "첫 배포"로 보지 않고 멈춘다.
  컨테이너가 멈춰 있거나, 컨테이너 없이 DB 볼륨만 있으면 백업할 수 없으므로 멈추고 띄우는 명령을 안내한다.
  컨테이너 · 볼륨이 **둘 다 없을 때만** 첫 배포로 보고 백업을 건너뛴다. 기존 DB가 있으면 백업이 성공해야만 다음 단계로 간다.
- **백업**: 임시 파일(`backups/.wekey-*.partial`)에 먼저 쓰고, gzip 검사와 덤프 끝 표시 검사를 통과해야
  `wekey-<시각>-<커밋>.sql.gz`로 이름을 바꾼다. 실패하면 임시 파일은 지운다. 폴더는 `700`, 파일은 `600`.
- **`BACKUP_KEEP`**(남길 백업 개수, 기본 7)은 1~999 사이의 정수만 받는다. 아니면 백업 전에 멈춘다.
- **백업 정리**: 배포가 상태 확인까지 **성공한 뒤에만** 한다. 실패한 배포는 백업을 하나도 지우지 않는다.
  최근 `BACKUP_KEEP`개를 남기고, 그보다 오래된 것이라도 **최근 `BACKUP_KEEP`번 성공한 배포의 배포 직전 백업**은 남긴다.
  그래서 실패 · 재시도가 여러 번 반복돼도 정상 배포의 롤백 기준 백업이 밀려 지워지지 않는다.
  서버 백업으로 되돌릴 수 있는 범위는 **최근 `BACKUP_KEEP`번의 성공한 배포**까지다 (아래 롤백).
- **설정 값**: 인증서 폴더 · 도메인은 `.env`를 직접 읽지 않고 `docker compose config` 결과에서 꺼낸다.
  따옴표 · 주석 · `${변수}`를 compose와 똑같이 해석한 값이라 컨테이너가 받는 값과 어긋나지 않는다.
- **배포 기록**: `backups/deploy-history.tsv`에 배포마다 고유한 **배포 ID**(`<시각>-<무작위 6자리>`)로 줄을 남긴다.
  `start`(배포 전 커밋 · 배포 직전 백업) → 성공하면 `ok`, 백업 이후 어느 단계에서든 실패하면 `failed`,
  배포는 성공했는데 정리만 실패하면 `cleanup_failed`. 칸: 시각 · 상태 · 배포 전 커밋 · 배포 직전 백업 · 배포 커밋 · 배포 ID.
  ID 칸이 없는 예전 줄도 그대로 읽힌다. 롤백할 때 이 파일을 본다.
- **상태 확인**: 관리자 로그인 화면은 DB가 끊겨도 200이 나와서 아래를 모두 따로 확인한다.
  1. `https` 관리자 로그인 화면 200 (nginx → backend, 최대 60초 기다림)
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

## DB 백업 되살리기

`scripts/restore-db.sh`로 한다. **지금 DB는 지우지 않는다.** 별도 DB(`wekey_restore`)에 먼저 넣고 검증한 뒤,
이름만 바꿔 전환한다. 지금 DB는 `wekey_before_<시각>`으로 남는다.

```bash
cd ~/wekey
bash scripts/restore-db.sh backups/<되살릴 파일>.sql.gz
```

| 단계 | 하는 일 | 실패하면 |
| --- | --- | --- |
| 1. 파일 · 이름 검사 | gzip 검사, 덤프 끝 표시, 쓸 DB 이름(63자 이하, 이미 있는 이름이면 멈춤) | 멈춤. 서비스 그대로 |
| 2. 넣기 | 빈 `wekey_restore`에 `psql -v ON_ERROR_STOP=1 --single-transaction` (pipefail) | `wekey_restore`만 지우고 멈춤. 서비스 그대로 |
| 3. 검증 | 아래 무결성 검사 + 지금 코드와 마이그레이션이 맞는지(`migrate --check`), 그다음 `yes` 입력 | 멈춤. 서비스 그대로 |
| 4. 전환 | web · backend 멈춤 → 두 DB 이름 바꾸기를 한 트랜잭션으로 | 이름은 안 바뀜. 원래 DB로 서비스를 다시 시작 |
| 5. 확인 | **backend만** 먼저 띄워 `SELECT 1` · `migrate --check` → 통과하면 web 시작 | 자동으로 원래 DB로 되돌림 (아래) |

**3. 무결성 검사** (전환 전에, 되살린 DB에 대고):

- 덤프에 핵심 테이블(`django_migrations`, `app_user`)이 들어 있는지
- **테이블별 행 수**: 덤프 파일의 테이블마다 데이터 줄 수와 되살린 DB의 `count(*)`가 모두 같은지 (다르면 차이를 보여 주고 멈춤)
- **확장**: 덤프가 만든 확장(`vector` 등)이 모두 있는지
- **제약 조건 수**: PK · UNIQUE · FK · CHECK · EXCLUDE 개수가 덤프와 같은지
- **마이그레이션**: 지금 코드가 백업보다 새 마이그레이션을 가지면 멈춘다. 롤백이면 코드를 먼저 그 배포 전 커밋으로
  돌린 뒤 다시 실행한다 (아래 롤백). 데이터만 되살리고 코드는 지금 그대로 쓰려면
  `RESTORE_MIGRATE=1 bash scripts/restore-db.sh <파일>`: 되살린 DB에 지금 코드의 마이그레이션을 적용한 뒤 전환한다.

**5. 확인이 실패하면**: web을 열기 전이라 새 DB에 사용자 쓰기가 없었으므로, 스크립트가 바로 원래 DB로 이름을
되돌리고(`wekey` → `wekey_failed_<시각>`, `wekey_before_<시각>` → `wekey`) 서비스를 다시 띄운다.

결과는 마지막 줄 표시와 종료 코드로 알 수 있다:

| 표시 | 종료 코드 | 상태 · 할 일 |
| --- | --- | --- |
| `RESTORE_SUCCEEDED` | 0 | 새 DB로 서비스 중. 이전 DB는 `wekey_before_<시각>` |
| `RESTORE_ABORTED` | 1 | 전환 전에 멈춤. 서비스 DB는 그대로 |
| `RESTORE_REVERTED` | 2 | 새 DB 확인 실패 → 원래 DB로 되돌려 서비스 중. 되살린 DB는 `wekey_failed_<시각>`으로 남음 |
| `RESTORE_REVERT_FAILED` | 3 | 되돌리기도 실패. **web은 멈춘 상태**(사용자 쓰기 없음). DB 목록을 보고 아래 "되살리기 취소"로 직접 되돌린다 |
| `RESTORE_WEB_FAILED` | 4 | 새 DB는 정상, web만 시작 실패. `docker compose logs web` 확인 후 `docker compose start web` |

- 3번에서 보여 주는 사용자 수 같은 숫자는 백업 전에 화면에서 본 값과 비교한 뒤 `yes`를 입력한다.

### 되살리기 취소

성공한 뒤에 되살린 DB에 문제가 있으면 남겨 둔 이전 DB로 이름을 되돌린다.
**web을 다시 연 뒤로는 새 DB에 사용자 데이터가 쌓인다.** 되돌리면 그 데이터는 `wekey_failed`에만 남으므로,
먼저 지금 DB를 백업해 둔다.

```bash
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB"' | gzip > backups/before-undo-$(date +%Y%m%d_%H%M%S).sql.gz
docker compose stop web backend
docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 --single-transaction -U "$POSTGRES_USER" -d postgres \
  -c "ALTER DATABASE wekey RENAME TO wekey_failed" -c "ALTER DATABASE wekey_before_<시각> RENAME TO wekey"'
docker compose start backend web
```

`wekey_failed`가 이미 있으면 `wekey_failed_<시각>`처럼 다른 이름을 쓴다.

**남은 DB 정리**: `wekey_before_<시각>` · `wekey_failed_<시각>`은 자동으로 지우지 않는다. DB 하나가 서비스 DB만큼
디스크를 쓰므로, 복원 후 **며칠(발표 · 시연이 끝날 때까지) 문제가 없으면** 지운다. 지운 DB는 되돌릴 수 없다:

```bash
docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d postgres -l'   # 이름 확인
docker compose exec -T postgres sh -c 'dropdb -U "$POSTGRES_USER" wekey_before_<시각>'
```

## 되돌리기 (롤백)

새 배포에서 문제가 생기면 **그 배포 직전 커밋과 직전 백업**으로 돌린다. 둘 다 `backups/deploy-history.tsv`의
그 배포 `start` 줄에 있다. `backups/`의 가장 최근 파일을 고르지 않는다: 문제 배포 뒤에 다시 배포했다면
(`--no-pull` 포함) 마이그레이션이 적용된 뒤의 백업이 가장 최근 파일이다.

```bash
cd ~/wekey
bash scripts/restore-db.sh --list
# 시각 · 배포 전 커밋 · 백업 파일이 남아 있는지(있음/없음) · 그 배포의 결과(ok/failed) · 배포 직전 백업
```

**되돌릴 수 있는 범위**: 백업은 최근 `BACKUP_KEEP`개(기본 7)와 최근 `BACKUP_KEEP`번 성공한 배포의 직전 백업만 남는다. 백업이 "없음"인 배포는 서버 백업으로
되돌릴 수 없고, 내 컴퓨터에 받아 둔 사본이 있을 때만 그 파일을 `backups/`에 올려서 쓴다. 롤백을 시작하기 전에
고른 줄이 "있음"인지 먼저 본다. 더 오래 남기려면 `BACKUP_KEEP=14 bash scripts/deploy.sh`처럼 늘린다.

1. 마이그레이션이 없던 배포면 코드만 돌린다.

   ```bash
   git switch --detach <배포 전 커밋>
   bash scripts/deploy.sh --no-pull
   ```

2. 마이그레이션이 있던 배포면 코드를 먼저 그 배포 전 커밋으로 돌리고(`git switch --detach <배포 전 커밋>`),
   위의 "DB 백업 되살리기"로 **그 줄의 백업 파일**을 넣은 뒤 `bash scripts/deploy.sh --no-pull`을 한다.
   코드를 먼저 돌려야 `restore-db.sh`의 마이그레이션 검사(3단계)를 통과한다.
   이때 `deploy.sh`가 만드는 새 백업은 되살린 상태의 백업이라 문제없다.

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
