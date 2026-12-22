import { fileURLToPath, URL } from 'node:url'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

// 쿠키 인증이라 개발할 때도 FE와 API를 같은 주소로 쓰도록 백엔드로 넘긴다.
const BACKEND_ORIGIN = process.env.BACKEND_ORIGIN ?? 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: BACKEND_ORIGIN },
      '/ws': { target: BACKEND_ORIGIN, ws: true },
    },
  },
  test: {
    projects: [
      {
        extends: true,
        test: {
          name: 'unit',
          environment: 'node',
          include: ['tests/**/*.test.js'],
          exclude: ['tests/pages/**'],
        },
      },
      {
        // 화면을 마운트해 라우터 이동 · 이벤트까지 확인하는 테스트
        extends: true,
        test: {
          name: 'pages',
          environment: './tests/helpers/clientEnvironment.js',
          include: ['tests/pages/**/*.test.js'],
        },
      },
    ],
  },
})
