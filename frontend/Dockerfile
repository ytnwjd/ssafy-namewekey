# 웹 이미지. Vue를 빌드한 뒤 nginx가 화면 파일을 주고 API · WebSocket은 백엔드로 넘긴다.
# nginx 설정이 레포 루트의 nginx/에 있어서 빌드 컨텍스트는 레포 루트다 (docker-compose.yml 참고).

FROM node:24-alpine AS build

WORKDIR /app

# 패키지가 바뀔 때만 다시 설치하도록 코드보다 먼저 복사한다
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ .
RUN npm run build


# nginx.conf의 upstream resolve가 1.27.3부터 되므로 버전을 고정한다
FROM nginx:1.27.5-alpine

# 기본은 http 설정. 운영 서버는 docker-compose.prod.yml이 nginx-https.conf로 바꿔 끼운다
COPY nginx/snippets/ /etc/nginx/snippets/
COPY nginx/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

# 443은 운영에서 docker-compose.prod.yml이 https 설정과 인증서를 붙였을 때만 쓴다 (로컬은 80만)
EXPOSE 80 443
