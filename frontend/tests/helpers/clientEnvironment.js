/**
 * .vue 파일을 서버용이 아니라 브라우저용으로 컴파일하는 테스트 환경 (DOM은 없다).
 * vite.config.js의 pages 프로젝트(tests/pages)가 쓴다. 화면은 mountPage로 붙인다.
 */
export default {
  name: 'client-without-dom',
  viteEnvironment: 'client',
  setup() {
    return { teardown() {} }
  },
}
