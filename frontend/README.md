# frontend

Vue 3 + Vite. Node 24 이상이 필요하다.

```bash
npm ci
npm run dev     # http://localhost:5173, /api · /ws는 백엔드(127.0.0.1:8000)로 전달
npm test        # 단위 · 화면 테스트 (서버 불필요)
npm run lint
npm run format
npm run build
```

- API 호출은 `src/api/client.js`만 쓴다. 응답의 `data`만 camelCase로 돌려주고, 실패하면 `ApiError`(`code`, `message`, `details`, `status`)를 던진다.
- 로그인처럼 401이 토큰 만료가 아닌 요청에는 `{ skipAuth: true }`를 준다.
- `FormData`의 키는 변환되지 않으므로 snake_case로 직접 넣는다.
- 색 · 글꼴은 `src/assets/styles/tokens.css`의 변수만 쓴다.
- 라우트는 승인된 사용자만 볼 수 있는 것이 기본이다. 다르면 `meta.access`에 `ACCESS`(`src/router/guard.js`)를 준다.
