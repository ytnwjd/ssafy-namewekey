import {
  createRouter,
  createWebHistory,
  isNavigationFailure,
  NavigationFailureType,
} from 'vue-router'

import { ACCESS, createAuthGuard } from '@/router/guard'
import { useAuthStore } from '@/stores/auth'
import { clearPageError, showPageError } from '@/utils/pageError'
import ErrorView from '@/views/error/ErrorView.vue'

const SERVICE_NAME = '남의 WeKey'
const router = createRouter({
  history: createWebHistory(),
  routes: [
    // 홈
    {
      path: '/',
      name: 'main',
      component: () => import('@/views/main/MainView.vue'),
      meta: { title: '홈' },
    },
    {
      // 통합 검색 결과 (헤더 검색창에서 들어온다)
      path: '/search',
      name: 'search',
      component: () => import('@/views/search/SearchView.vue'),
      meta: { title: '검색' },
    },

    // 위키: 구성원 목록 · 문서 · 편집 이력 · 버전 비교
    {
      path: '/wiki',
      name: 'wiki',
      // 반 구성원 위키 목록 (내 위키는 목록 위 버튼으로 간다)
      component: () => import('@/views/wiki/WikiMemberListView.vue'),
      meta: { title: '위키' },
    },
    {
      path: '/wiki/:id(\\d+)',
      name: 'wiki-document',
      component: () => import('@/views/wiki/WikiDocumentView.vue'),
      meta: { title: '위키' },
    },
    {
      path: '/wiki/:id(\\d+)/sections/:sectionId(\\d+)/edit',
      name: 'wiki-section-edit',
      component: () => import('@/views/wiki/WikiSectionEditView.vue'),
      meta: { title: '위키 편집' },
    },
    {
      path: '/wiki/:id(\\d+)/history',
      name: 'wiki-history',
      component: () => import('@/views/wiki/WikiHistoryView.vue'),
      meta: { title: '편집 이력' },
    },
    {
      path: '/wiki/:id(\\d+)/compare',
      name: 'wiki-compare',
      component: () => import('@/views/wiki/WikiCompareView.vue'),
      meta: { title: '버전 비교' },
    },
    {
      path: '/posts',
      name: 'posts',
      component: () => import('@/views/posts/PostListView.vue'),
      meta: { title: '자료 공유' },
    },
    {
      path: '/posts/new',
      name: 'post-new',
      component: () => import('@/views/posts/PostEditorView.vue'),
      meta: { title: '자료 올리기' },
    },
    {
      path: '/posts/:id(\\d+)',
      name: 'post-detail',
      component: () => import('@/views/posts/PostDetailView.vue'),
      meta: { title: '자료 공유' },
    },
    {
      path: '/posts/:id(\\d+)/edit',
      name: 'post-edit',
      component: () => import('@/views/posts/PostEditorView.vue'),
      meta: { title: '자료 고치기' },
    },

    // 기술 트렌드
    {
      path: '/trends',
      name: 'trends',
      component: () => import('@/views/trends/TrendsView.vue'),
      meta: { title: '트렌드' },
    },

    // 아직 준비 중인 메뉴 (화면을 만들면 위로 옮긴다)
    {
      path: '/jobs',
      name: 'jobs',
      component: () => import('@/views/jobs/JobsView.vue'),
      meta: { title: '채용' },
    },
    {
      path: '/jobs/:id(\\d+)',
      name: 'job-detail',
      component: () => import('@/views/jobs/JobDetailView.vue'),
      meta: { title: '채용 공고 상세' },
    },
    {
      // 방을 바꿔도 화면을 다시 만들지 않도록 방 id는 선택 파라미터로 둔다
      path: '/chat/:roomId(\\d+)?',
      name: 'chat',
      component: () => import('@/views/chat/ChatView.vue'),
      meta: { title: '채팅' },
    },
    {
      path: '/companies',
      name: 'companies',
      component: () => import('@/views/companies/CompanyListView.vue'),
      meta: { title: '기업 위키' },
    },
    {
      path: '/companies/:id(\\d+)',
      name: 'company-detail',
      component: () => import('@/views/companies/CompanyDetailView.vue'),
      meta: { title: '기업 위키' },
    },
    {
      path: '/companies/:id(\\d+)/cover-letter',
      name: 'company-cover-letter',
      component: () => import('@/views/cover-letters/CoverLetterView.vue'),
      meta: { title: 'AI 자소서' },
    },

    // 로그인 · 가입 (로그인 전) · 승인 대기 (승인 전)
    {
      path: '/mypage',
      name: 'mypage',
      component: () => import('@/views/mypage/MypageProfileView.vue'),
      meta: { title: '마이페이지' },
    },
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/auth/LoginView.vue'),
      meta: { title: '로그인', layout: 'blank', access: ACCESS.GUEST },
    },
    {
      path: '/signup',
      name: 'signup',
      component: () => import('@/views/auth/SignupView.vue'),
      meta: { title: '회원가입', layout: 'blank', access: ACCESS.GUEST },
    },
    {
      path: '/pending',
      name: 'pending',
      component: () => import('@/views/auth/PendingView.vue'),
      meta: { title: '가입 승인', access: ACCESS.UNAPPROVED },
    },

    // 관리자: 반장 · 루트 (ACCESS.ADMIN) / 루트만 (ACCESS.ROOT)
    {
      path: '/admin/signup-requests',
      name: 'admin-signup-requests',
      component: () => import('@/views/admin/SignupRequestsView.vue'),
      meta: { title: '가입 승인 관리', access: ACCESS.ADMIN },
    },
    {
      path: '/admin/banned-words',
      name: 'admin-banned-words',
      component: () => import('@/views/admin/BannedWordsView.vue'),
      meta: { title: '금칙어 관리', access: ACCESS.ADMIN },
    },
    {
      path: '/admin/notices',
      name: 'admin-notices',
      component: () => import('@/views/admin/NoticesView.vue'),
      meta: { title: '공지 관리', access: ACCESS.ADMIN },
    },
    {
      path: '/admin/chat-rooms',
      name: 'admin-chat-rooms',
      component: () => import('@/views/admin/ChatRoomsView.vue'),
      meta: { title: '채팅방 관리', access: ACCESS.ADMIN },
    },
    {
      path: '/admin/class-leaders',
      name: 'admin-class-leaders',
      component: () => import('@/views/admin/ClassLeadersView.vue'),
      meta: { title: '반장 지정', access: ACCESS.ROOT },
    },
    {
      path: '/admin/feedback',
      name: 'admin-feedback',
      component: () => import('@/views/admin/FeedbackView.vue'),
      meta: { title: '피드백 관리', access: ACCESS.ROOT },
    },

    // 없는 주소 (맨 마지막에 둬야 다른 경로를 가리지 않는다)
    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      // 에러 화면은 연결이 끊겨도 보여야 하므로 나눠서 불러오지 않는다.
      component: ErrorView,
      meta: { title: '페이지를 찾을 수 없어요', access: ACCESS.PUBLIC },
    },
  ],
})

router.beforeEach(createAuthGuard(useAuthStore))

router.afterEach((to, from, failure) => {
  const isDuplicated = isNavigationFailure(failure, NavigationFailureType.duplicated)

  if (failure && !isDuplicated) {
    return
  }

  clearPageError()
  document.title = `${to.meta.title} | ${SERVICE_NAME}`
})

// 화면 파일을 불러오지 못한 경우 (연결 끊김, 새 버전 배포)
router.onError((error, to) => {
  console.error(error)
  showPageError(error, { retryPath: to.fullPath })
})

export default router
