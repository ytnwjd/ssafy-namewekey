<!--
  메인 화면. 맨 위 공지와 브리핑, 왼쪽 큰 칸에 공고 · 친구들, 오른쪽에 채팅 · 마감 · 자료 · 위키 소식.
  커뮤니티 위젯은 한 번에 불러오고, 채용 · 채팅 위젯은 각자 불러와서 하나가 실패해도 나머지는 보인다.
-->
<script setup>
import { computed } from 'vue'

import { fetchCommunity } from '@/api/main'
import BlueskyRisingWidget from '@/components/main/BlueskyRisingWidget.vue'
import ChatEntryWidget from '@/components/main/ChatEntryWidget.vue'
import ClassAdminButton from '@/components/main/ClassAdminButton.vue'
import ClassmatesWidget from '@/components/main/ClassmatesWidget.vue'
import GithubActivity from '@/components/trends/GithubActivity.vue'
import MainBriefing from '@/components/main/MainBriefing.vue'
import MainNotice from '@/components/main/MainNotice.vue'
import PrepPlanWidget from '@/components/main/PrepPlanWidget.vue'
import RecentPostsWidget from '@/components/main/RecentPostsWidget.vue'
import RecentWikiEditsWidget from '@/components/main/RecentWikiEditsWidget.vue'
import RecommendedJobsWidget from '@/components/main/RecommendedJobsWidget.vue'
import ScrapDeadlineWidget from '@/components/main/ScrapDeadlineWidget.vue'
import SearchBox from '@/components/search/SearchBox.vue'
import { useWidgetData } from '@/composables/useWidgetData'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()

const community = useWidgetData((signal) => fetchCommunity({ signal }))
const data = computed(() => community.data.value)
const state = computed(() => ({
  isLoading: community.isLoading.value,
  error: community.error.value,
}))
</script>

<template>
  <div class="main">
    <MainNotice />
    <MainBriefing :name="auth.user?.name ?? ''" :briefing="data?.briefing" />
    <SearchBox class="search" />

    <!--
      데이터 흐름: 한 번에 받는 커뮤니티 데이터(친구 · 최근 자료 · 위키 편집)는 여기서 props로 넘기고,
      따로 API가 있는 위젯(공고 · 준비 플랜 · 마감 임박 · 채팅 · 트렌드)은 스스로 불러온다.
    -->
    <div class="columns">
      <div class="primary">
        <RecommendedJobsWidget />
        <PrepPlanWidget />
        <div class="trends">
          <BlueskyRisingWidget />
          <GithubActivity compact />
        </div>
        <ClassmatesWidget
          :classmates="data?.classmates ?? []"
          v-bind="state"
          @retry="community.reload"
        />
      </div>

      <aside class="side" aria-label="우리 반 소식">
        <ClassAdminButton />
        <ChatEntryWidget />
        <ScrapDeadlineWidget />
        <RecentPostsWidget
          :posts="data?.recentPosts ?? []"
          v-bind="state"
          @retry="community.reload"
        />
        <RecentWikiEditsWidget
          :edits="data?.recentWikiEdits ?? []"
          v-bind="state"
          @retry="community.reload"
        />
      </aside>
    </div>
  </div>
</template>

<style scoped>
.main {
  --side-width: 340px;
  --column-gap: 24px;

  display: flex;
  flex-direction: column;
  gap: 24px;
}

.columns {
  display: grid;
  grid-template-columns: minmax(0, 1fr) var(--side-width);
  align-items: start;
  gap: var(--column-gap);
}

/* 검색창은 왼쪽 열(나에게 맞는 공고 카드)과 같은 너비 */
.search {
  width: calc(100% - var(--side-width) - var(--column-gap));
}

.primary,
.side {
  display: flex;
  flex-direction: column;
  gap: 20px;
  min-width: 0;
}

/* 가로로 놓인 위젯은 높이를 맞춘다 (grid 기본값 stretch) */
.trends {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
}

@media (max-width: 960px) {
  .columns,
  .trends {
    grid-template-columns: minmax(0, 1fr);
  }

  .search {
    width: auto;
  }
}
</style>
