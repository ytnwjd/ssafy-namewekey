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

COPY nginx/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
