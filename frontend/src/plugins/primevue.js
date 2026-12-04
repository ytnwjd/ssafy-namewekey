import { definePreset } from '@primeuix/themes'
import Aura from '@primeuix/themes/aura'
import PrimeVue from 'primevue/config'
import ToastService from 'primevue/toastservice'

// 값은 tokens.css
const Forest = definePreset(Aura, {
  primitive: {
    borderRadius: { sm: '6px', md: '10px', lg: '16px', xl: '20px' },
  },
  semantic: {
    primary: {
      50: '#F5F7EE',
      100: '#E8ECD6',
      200: '#D2DAB0',
      300: '#B3C56E',
      400: '#8E9C5E',
      500: '#707D4E',
      600: '#5A6540',
      700: '#4A5335',
      800: '#3B422B',
      900: '#2E3422',
      950: '#1C2015',
    },
    colorScheme: {
      light: {
        primary: {
          color: '{primary.600}',
          contrastColor: '#FFFFFF',
          hoverColor: '{primary.700}',
          activeColor: '{primary.800}',
        },
        highlight: {
          background: '#E8E7B5',
          focusBackground: '#E8E7B5',
          color: '#2B2B22',
          focusColor: '#2B2B22',
        },
        surface: {
          0: '#FFFFFF',
          50: '#FFFDF7',
          100: '#F7F5EA',
          200: '#E6E3D3',
          300: '#D3D0BE',
          400: '#A9A795',
          500: '#6B6B5E',
          600: '#55554A',
          700: '#424238',
          800: '#2B2B22',
          900: '#1F1F18',
          950: '#141410',
        },
      },
    },
  },
})

// 화면 낭독기가 읽는 컴포넌트 기본 문구. 쓰는 것만 한국어로 바꾸고 나머지는 기본값과 합쳐진다
const locale = {
  emptySearchMessage: '검색 결과가 없어요.',
  emptyFilterMessage: '검색 결과가 없어요.',
  emptyMessage: '고를 수 있는 항목이 없어요.',
  searchMessage: '검색 결과 {0}개',
  selectionMessage: '{0}개 선택함',
  emptySelectionMessage: '선택한 항목이 없어요.',
  aria: {
    close: '닫기',
    previous: '이전',
    next: '다음',
    pageLabel: '{page}쪽',
    firstPageLabel: '첫 쪽',
    lastPageLabel: '마지막 쪽',
    nextPageLabel: '다음 쪽',
    prevPageLabel: '이전 쪽',
    listLabel: '선택 목록',
  },
}

/** PrimeVue와 Toast를 디자인 시스템 프리셋으로 등록한다. */
export default (app) => {
  app.use(PrimeVue, {
    theme: {
      preset: Forest,
      options: { darkModeSelector: false }, // 라이트 모드만 사용
    },
    locale,
  })

  app.use(ToastService)
}
