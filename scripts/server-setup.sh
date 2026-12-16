#!/usr/bin/env bash
# 새 운영 서버(Ubuntu 24.04)를 처음 한 번 준비한다. 여러 번 실행해도 결과는 같다.
#
#   sudo bash scripts/server-setup.sh
#
# 하는 일
#   1. 시간대를 Asia/Seoul로
#   2. Docker Engine + compose 플러그인 설치 (Docker 공식 apt 저장소)
#   3. 실행한 사용자를 docker 그룹에 추가 (다시 로그인해야 적용)
#   4. swap 2GB (4GB 서버에서 이미지 빌드 중 메모리 부족 방지)
#   5. 인증서 폴더 /etc/wekey/certs 만들기 (root만 읽기)
#   6. 배포 잠금 파일 /var/lib/wekey/deploy.lock (docker 그룹이 같이 씀)
#
# 방화벽은 GCP VPC 방화벽에서 22 · 80 · 443만 연다 (VM 만들 때 HTTP · HTTPS 허용 체크).
# Docker가 publish한 포트는 ufw를 우회하므로 ufw는 따로 켜지 않는다.

# 한 단계라도 실패하면 바로 멈춘다
set -euo pipefail

SWAP_SIZE="${SWAP_SIZE:-2G}"
CERT_DIR="${CERT_DIR:-/etc/wekey/certs}"
# sudo로 실행해도 docker 그룹에는 실제 접속한 사용자를 넣는다
TARGET_USER="${SUDO_USER:-$USER}"

if [[ $EUID -ne 0 ]]; then
  echo "sudo로 실행해 주세요: sudo bash scripts/server-setup.sh" >&2
  exit 1
fi

if ! grep -q 'VERSION_ID="24.04"' /etc/os-release; then
  echo "경고: Ubuntu 24.04 기준 스크립트입니다. 계속합니다." >&2
fi

echo "==> 1/6 시간대"
timedatectl set-timezone Asia/Seoul

echo "==> 2/6 Docker"
# 이미 설치돼 있으면 건너뛴다 (여러 번 실행해도 안전)
if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then
  echo "이미 설치됨: $(docker --version)"
else
  apt-get update
  apt-get install -y ca-certificates curl
  install -m 0755 -d /etc/apt/keyrings

  # Ubuntu 기본 저장소의 docker.io는 compose 플러그인이 오래돼서 Docker 공식 저장소를 등록한다
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc

  # shellcheck disable=SC1091
  codename="$(. /etc/os-release && echo "$VERSION_CODENAME")"
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${codename} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
# 서버가 재부팅돼도 Docker가 자동으로 켜지게 한다 (컨테이너는 restart: unless-stopped로 같이 올라옴)
systemctl enable --now docker

echo "==> 3/6 docker 그룹"
# Docker를 다른 방법으로 설치해 docker 그룹이 없을 수도 있어 먼저 만든다
getent group docker >/dev/null || groupadd docker
if [[ "$TARGET_USER" == "root" ]]; then
  echo "root로 실행해 docker 그룹 추가를 건너뜁니다. 일반 계정에서 sudo bash로 실행하면 그 계정이 추가됩니다."
else
  usermod -aG docker "$TARGET_USER"
  echo "$TARGET_USER 를 docker 그룹에 넣었습니다. 로그아웃 후 다시 접속해야 sudo 없이 docker를 씁니다."
fi

echo "==> 4/6 swap ${SWAP_SIZE}"
if grep -qx /swapfile < <(swapon --show=NAME --noheadings); then
  echo "이미 켜져 있음"
else
  # 지난 실행이 중간에 실패해 반쯤 만든 파일이 남았을 수 있어, 켜져 있지 않으면 지우고 새로 만든다
  rm -f /swapfile
  # 디스크에 swap 파일을 만들어 메모리가 모자랄 때 빌드가 죽지 않게 한다
  fallocate -l "$SWAP_SIZE" /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
fi
# fstab에 등록해야 재부팅 뒤에도 swap이 켜진다. 켜기는 됐는데 등록 전에 멈춘 경우도 여기서 채운다
grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab

echo "==> 5/6 인증서 폴더 ${CERT_DIR}"
# 개인 키가 들어갈 폴더라 root만 열 수 있게 만든다 (web 컨테이너에는 읽기 전용으로 마운트)
install -d -m 700 "$CERT_DIR"

echo "==> 6/6 배포 잠금 파일"
# 누가 어느 폴더에서 deploy.sh · restore-db.sh를 돌려도 같은 파일로 잠그게 서버에 하나만 둔다
# 팀원 계정이 달라도 docker 그룹이면 같이 쓸 수 있다 (내용은 비어 있고 잠금에만 쓴다)
install -d -m 770 -g docker /var/lib/wekey
[[ -f /var/lib/wekey/deploy.lock ]] || install -m 660 -g docker /dev/null /var/lib/wekey/deploy.lock
chgrp docker /var/lib/wekey/deploy.lock
chmod 660 /var/lib/wekey/deploy.lock

cat <<MSG

준비 끝. 다음 순서:
  1. 다시 접속 (docker 그룹 적용)
  2. Cloudflare Origin 인증서를 ${CERT_DIR}/origin.pem, 개인 키를 ${CERT_DIR}/origin.key 로 저장
       sudo nano ${CERT_DIR}/origin.pem
       sudo nano ${CERT_DIR}/origin.key
       sudo chmod 600 ${CERT_DIR}/origin.pem ${CERT_DIR}/origin.key   # 폴더가 root 전용이라 origin.* 처럼 * 는 안 펼쳐짐
  3. 레포 폴더에서 cp .env.example .env 후 값 채우기 (docs/deploy.md 참고)
  4. bash scripts/deploy.sh
MSG
