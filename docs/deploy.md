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

Cloudflare를 거치지 않는 직접 접속까지 막기 위해, 추후 GCP 방화벽 규칙에서 80 · 443의 소스 IP를
[Cloudflare IP 대역](https://www.cloudflare.com/ips/)으로만 제한한다. 이렇게 하면 서버 IP로는 열리지 않고
도메인으로만 열린다. 대역이 바뀌면 규칙도 같이 고쳐야 한다.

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

`server-setup.sh`가 하는 일: 시간대(Asia/Seoul), Docker 설치, docker 그룹, swap 2GB, 인증서 폴더(`/etc/wekey/certs`).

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

`master`에 머지된 뒤 서버에서:

```bash
cd ~/wekey && bash scripts/deploy.sh
```

`deploy.sh` 순서: 사전 확인(.env · 인증서) → DB 백업(`backups/`, 최근 7개) → `git pull --ff-only` → 빌드 →
`up -d`(backend-init이 migrate · sync_skills · sync_companies · collectstatic) → `https` 응답 확인 → 옛 이미지 정리.
어느 단계든 실패하면 멈추고 로그를 보여 준다. 코드는 그대로 두고 다시 띄우기만 하려면 `--no-pull`.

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

DB 백업 되살리기 (서비스를 멈추고 할 것):

```bash
gunzip -c backups/<파일>.sql.gz | docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

## 되돌리기 (롤백)

새 배포에서 문제가 생기면 이전 커밋으로 코드를 돌리고 다시 띄운다.

```bash
cd ~/wekey
git log --oneline -5                 # 되돌아갈 커밋 확인
git switch --detach <이전 커밋>
bash scripts/deploy.sh --no-pull     # 백업 → 빌드 → 재시작 (pull 없이)
```

- 새 배포에 DB 마이그레이션이 있었다면 코드만 돌리면 안 맞을 수 있다. 그때는 배포 직전 백업(`backups/`의
  가장 최근 파일)을 위의 되살리기 명령으로 넣는다.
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

- 로컬에서 `docker compose up`은 여전히 http(80)만 쓴다 (`nginx/nginx.conf`). 운영만 `docker-compose.prod.yml`이
  `nginx/nginx-https.conf`로 바꿔 끼운다. 경로 규칙은 `nginx/snippets/`에서 같이 쓴다.
- Cloudflare 뒤라 nginx 로그의 접속 IP는 Cloudflare IP다. 실제 IP는 `CF-Connecting-IP` 헤더에 있다.
  지금 백엔드는 접속 IP를 쓰는 기능이 없어 따로 설정하지 않았다. IP 기반 제한이나 로그가 필요해지면 nginx에
  `set_real_ip_from <Cloudflare 대역>` + `real_ip_header CF-Connecting-IP`를 넣는다. 이 헤더는 누구나 보낼 수 있으므로
  **Cloudflare 대역에서 온 요청일 때만** 믿도록 `set_real_ip_from`을 반드시 같이 쓴다.
