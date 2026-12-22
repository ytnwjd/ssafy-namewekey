<!--
  위키 첫 화면. 같은 반 구성원의 개인 위키를 카드로 보여 준다. 내 위키가 맨 앞(녹색 테두리로 강조),
  나머지는 이름순이다. 루트는 반을 고른다.
-->
<script setup>
import { EyeOff, Search } from '@lucide/vue'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import Paginator from 'primevue/paginator'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { fetchWikiMembers } from '@/api/wiki'
import AdminClassSelect from '@/components/admin/AdminClassSelect.vue'
import BaseBadge from '@/components/common/BaseBadge.vue'
import BaseTag from '@/components/common/BaseTag.vue'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime, formatRelative } from '@/utils/date'
import {
  editorName,
  initialOf,
  memberSkills,
  myWikiLocation,
  parseMemberQuery,
  toMemberQuery,
} from '@/utils/wiki'

/** 한 페이지의 카드 수. 서버 기본값과 같다. */
const PAGE_SIZE = 20

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const items = ref([])
const count = ref(0)
const isLoading = ref(false)
const error = ref(null)
// 루트가 고른 반 (반장 · 일반은 서버가 자기 반으로 고정한다)
const classId = ref(null)

// 검색어 · 페이지는 주소(?q=&page=)가 기준이다. 새로고침 · 뒤로 가기에도 같은 목록을 본다
const filters = computed(() => parseMemberQuery(route.query))
const searchText = ref(filters.value.q)
const myWiki = computed(() => myWikiLocation(auth.user))
const intro = computed(() => {
  const scope = auth.isRoot ? '반 구성원' : `${auth.user?.class?.name ?? '우리 반'} 구성원`

  return `${scope}의 개인 위키예요. 내 위키를 맨 앞에, 나머지는 이름순으로 보여 줘요.`
})

let controller = null

function isMine(item) {
  return item.owner.id === auth.user?.id
}

async function load() {
  // 빠르게 검색을 바꾸면 이전 요청을 끊어 늦게 온 옛 결과가 덮어쓰지 않게 한다
  controller?.abort()
  controller = new AbortController()
  const { signal } = controller

  isLoading.value = true
  error.value = null

  try {
    const data = await fetchWikiMembers({ ...filters.value, classId: classId.value, signal })
    items.value = data.results
    count.value = data.count
  } catch (failure) {
    // 일부러 끊은 요청은 에러로 보여 주지 않는다
    if (signal.aborted) {
      return
    }

    // 검색 결과가 줄어 지금 페이지가 없어졌으면 첫 페이지로
    if (failure.status === 404 && filters.value.page > 1) {
      goTo({ page: 1 })
      return
    }

    items.value = []
    count.value = 0
    error.value = failure
  } finally {
    if (!signal.aborted) {
      isLoading.value = false
    }
  }
}

/** 조건을 주소에 남긴다. 주소가 바뀌면 다시 불러온다. */
function goTo(changes) {
  router.replace({ query: toMemberQuery({ ...filters.value, ...changes }) })
}

function search() {
  goTo({ q: searchText.value, page: 1 })
}

// 주소가 바뀌면(검색 · 페이지 이동 · 뒤로 가기) 입력칸을 맞추고 다시 불러온다
watch(
  () => route.query,
  () => {
    searchText.value = filters.value.q
    load()
  },
  { immediate: true },
)

// 반을 바꾸면 첫 페이지부터. 이미 1페이지면 주소가 그대로라 직접 불러온다
watch(classId, () => (filters.value.page > 1 ? goTo({ page: 1 }) : load()))

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <section class="page">
    <div class="heading">
      <div>
        <h1>위키</h1>
        <p>{{ intro }}</p>
      </div>
      <Button v-if="myWiki" as="router-link" :to="myWiki" label="내 위키" severity="secondary" />
    </div>

    <div class="toolbar">
      <form class="search" role="search" @submit.prevent="search">
        <Search :size="16" class="search-icon" aria-hidden="true" />
        <InputText
          v-model="searchText"
          type="search"
          maxlength="50"
          placeholder="이름으로 찾기"
          aria-label="이름으로 찾기"
        />
        <Button type="submit" label="찾기" severity="secondary" variant="outlined" />
      </form>
      <AdminClassSelect v-model="classId" />
    </div>

    <p v-if="!error" class="count" role="status">
      {{ isLoading ? '불러오는 중이에요.' : `구성원 ${count}명` }}
    </p>

    <div v-if="error" class="message" role="alert">
      <p>{{ error.message }}</p>
      <Button label="다시 시도" @click="load" />
    </div>

    <div v-else-if="!items.length && !isLoading" class="message">
      <p>
        {{
          filters.q
            ? `"${filters.q}"(으)로 찾은 구성원이 없어요.`
            : '아직 위키가 있는 구성원이 없어요.'
        }}
      </p>
    </div>

    <ul v-else-if="items.length" class="grid" :aria-busy="isLoading">
      <li v-for="item in items" :key="item.id">
        <RouterLink
          :to="{ name: 'wiki-document', params: { id: String(item.id) } }"
          class="card"
          :class="{ 'is-mine': isMine(item) }"
          :aria-label="isMine(item) ? '내 위키' : `${item.owner.name}의 위키`"
        >
          <div class="card-top">
            <div class="avatar" aria-hidden="true">
              <img v-if="item.owner.profileImage" :src="item.owner.profileImage" alt="" />
              <span v-else>{{ initialOf(item.owner.name) }}</span>
            </div>
            <div class="who">
              <p class="name">
                {{ item.owner.name }}
                <BaseBadge v-if="isMine(item)" variant="owned">내 위키</BaseBadge>
                <span v-if="item.isHidden" class="hidden" title="숨긴 위키는 나와 루트만 봐요">
                  <EyeOff :size="14" aria-hidden="true" />
                  숨김
                </span>
              </p>
              <p v-if="auth.isRoot && item.class" class="class-name">{{ item.class.name }}</p>
            </div>
          </div>

          <div v-if="item.owner.desiredRoles.length" class="roles">
            <BaseBadge v-for="role in item.owner.desiredRoles" :key="role.slug" variant="neutral">
              {{ role.name }}
            </BaseBadge>
          </div>

          <p class="headline" :class="{ 'is-empty': !item.owner.headline }">
            {{ item.owner.headline || '한 줄 소개가 아직 없어요.' }}
          </p>

          <ul v-if="item.owner.skills.length" class="skills" aria-label="보유 기술">
            <!-- 카드 높이가 들쭉날쭉하지 않게 기술은 3개까지만, 나머지는 +n -->
            <li v-for="skill in memberSkills(item.owner.skills).shown" :key="skill.slug">
              <BaseTag :label="skill.name" code />
            </li>
            <li v-if="memberSkills(item.owner.skills).rest" class="more">
              +{{ memberSkills(item.owner.skills).rest }}
            </li>
          </ul>

          <p class="meta">
            <span>{{ editorName(item.lastEdit) }}님이</span>
            <time
              :datetime="item.lastEdit.editedAt"
              :title="formatDateTime(item.lastEdit.editedAt)"
            >
              {{ formatRelative(item.lastEdit.editedAt) }}
            </time>
            <span>고침</span>
            <span aria-hidden="true">·</span>
            <span>편집 {{ item.editCount.toLocaleString() }}</span>
          </p>
        </RouterLink>
      </li>
    </ul>

    <Paginator
      v-if="count > PAGE_SIZE"
      :first="(filters.page - 1) * PAGE_SIZE"
      :rows="PAGE_SIZE"
      :total-records="count"
      @page="goTo({ page: $event.page + 1 })"
    />
  </section>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  font-size: 14px;
  line-height: 20px;
}

.page p {
  margin: 0;
}

h1 {
  margin: 0 0 4px;
  font-size: 24px;
  line-height: 32px;
  font-weight: 700;
}

.heading {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
}

.heading p,
.count,
.meta,
.class-name {
  color: var(--color-text-sub);
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.search {
  position: relative;
  display: flex;
  flex: 1;
  gap: 8px;
  max-width: 420px;
}

.search :deep(input) {
  flex: 1;
  min-width: 0;
  padding-left: 34px;
}

.search-icon {
  position: absolute;
  top: 50%;
  left: 12px;
  transform: translateY(-50%);
  color: var(--color-text-sub);
}

.message {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
  padding: 48px 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
  text-align: center;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 12px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.grid[aria-busy='true'] {
  opacity: 0.5;
}

.grid > li {
  display: flex;
}

.card {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 10px;
  padding: 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
  box-shadow: var(--shadow-card);
  color: var(--color-text);
  text-decoration: none;
  transition:
    border-color 0.15s,
    box-shadow 0.15s;
}

.card:hover {
  border-color: var(--color-primary-light);
  box-shadow: var(--shadow-pop);
}

.card.is-mine {
  /* 테두리를 2px로 두껍게 하고, 늘어난 1px만큼 안쪽 여백을 줄여 다른 카드와 크기를 맞춘다 */
  padding: 15px;
  border-width: 2px;
  border-color: var(--color-primary-light);
}

.card.is-mine:hover {
  border-color: var(--color-primary);
}

.card:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: 2px;
}

.card-top {
  display: flex;
  align-items: center;
  gap: 12px;
}

.avatar {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  overflow: hidden;
  border-radius: 50%;
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-size: 18px;
  font-weight: 700;
}

.is-mine .avatar {
  background: var(--color-primary-strong);
  color: var(--color-card);
}

.avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.who {
  min-width: 0;
}

.name {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 16px;
  line-height: 24px;
  font-weight: 700;
}

.hidden {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  color: var(--color-text-sub);
  font-size: 12px;
  font-weight: 400;
}

.class-name {
  font-size: 13px;
}

.roles,
.skills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.more {
  align-self: center;
  color: var(--color-text-sub);
  font-size: 13px;
}

.headline {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow-wrap: anywhere;
}

.headline.is-empty {
  color: var(--color-text-sub);
}

.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: auto;
  font-size: 13px;
}
</style>
