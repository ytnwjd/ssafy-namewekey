<!-- 위키 문서 조회. 프로필 헤더 · 목차 · 섹션 본문. 편집은 문서 편집 기능에서 붙인다. -->
<script setup>
import Button from 'primevue/button'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { fetchWikiDocument } from '@/api/wiki'
import WikiProfileHeader from '@/components/wiki/WikiProfileHeader.vue'
import WikiSectionBlock from '@/components/wiki/WikiSectionBlock.vue'
import { showPageError } from '@/utils/pageError'
import { buildToc, sectionAnchor } from '@/utils/wiki'

const route = useRoute()

const wiki = ref(null)
const isLoading = ref(false)
const error = ref(null)
let controller = null
// 마지막 요청만 화면 상태를 바꾸도록 요청마다 번호를 붙인다
let lastRequest = 0

const toc = computed(() => buildToc(wiki.value?.sections))
const numberOf = computed(() => Object.fromEntries(toc.value.map((item) => [item.id, item.number])))

async function load(id) {
  controller?.abort()
  controller = new AbortController()
  const request = ++lastRequest
  isLoading.value = true
  error.value = null

  try {
    const data = await fetchWikiDocument(id, { signal: controller.signal })

    if (request !== lastRequest) {
      return
    }

    wiki.value = data
    document.title = `${wiki.value.title} | 남의 WeKey`
  } catch (failure) {
    if (request !== lastRequest || failure.code === 'REQUEST_CANCELED') {
      return
    }

    // 없는 문서 · 다른 반 문서는 404 화면으로 바꾼다
    if (failure.status === 404) {
      showPageError(failure)
      return
    }

    error.value = failure
  } finally {
    // 취소된 이전 요청이 새 요청의 로딩 표시를 끄지 않게 한다
    if (request === lastRequest) {
      isLoading.value = false
    }
  }
}

watch(
  () => route.params.id,
  (id) => {
    if (id) {
      load(id)
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <div v-if="error" class="message" role="alert">
    <p>{{ error.message }}</p>
    <Button label="다시 시도" @click="load(route.params.id)" />
  </div>

  <p v-else-if="!wiki" class="message" role="status">
    {{ isLoading ? '위키를 불러오는 중이에요.' : '' }}
  </p>

  <article v-else class="wiki" :aria-busy="isLoading">
    <WikiProfileHeader
      v-if="wiki.owner"
      :owner="wiki.owner"
      :last-edit="wiki.lastEdit"
      :view-count="wiki.viewCount"
    />
    <h1 v-else class="title">{{ wiki.title }}</h1>

    <div class="layout">
      <nav v-if="toc.length" class="toc" aria-label="목차">
        <p class="toc-title">목차</p>
        <ol>
          <li v-for="item in toc" :key="item.id" :class="{ 'is-child': item.depth }">
            <a :href="`#${sectionAnchor(item.id)}`">
              <span class="toc-number">{{ item.number }}</span>
              {{ item.heading }}
            </a>
          </li>
        </ol>
      </nav>

      <div class="sections">
        <p v-if="!wiki.sections.length" class="empty">아직 섹션이 없어요.</p>

        <WikiSectionBlock
          v-for="section in wiki.sections"
          :key="section.id"
          :section="section"
          :number="numberOf[section.id]"
        >
          <WikiSectionBlock
            v-for="child in section.children"
            :key="child.id"
            :section="child"
            :number="numberOf[child.id]"
            is-child
          />
        </WikiSectionBlock>
      </div>
    </div>
  </article>
</template>

<style scoped>
.wiki {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.title {
  margin: 0;
  font-size: 24px;
  line-height: 32px;
}

.layout {
  display: grid;
  grid-template-columns: 200px minmax(0, 1fr);
  gap: 32px;
  align-items: start;
}

.toc {
  position: sticky;
  top: 80px;
  padding: 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}

.toc-title {
  margin: 0 0 8px;
  font-size: 14px;
  font-weight: 600;
}

.toc ol {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.toc li.is-child {
  padding-left: 14px;
}

.toc a {
  display: flex;
  gap: 6px;
  color: var(--color-text);
  font-size: 14px;
  line-height: 20px;
  text-decoration: none;
}

.toc a:hover {
  color: var(--color-primary-strong);
  text-decoration: underline;
}

.toc a:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: 2px;
  border-radius: 4px;
}

.toc-number {
  color: var(--color-primary);
}

.sections {
  display: flex;
  flex-direction: column;
  gap: 32px;
}

.message,
.empty {
  margin: 0;
  padding: 48px 0;
  color: var(--color-text-sub);
  text-align: center;
}

.message {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}

@media (max-width: 768px) {
  .layout {
    grid-template-columns: minmax(0, 1fr);
  }

  .toc {
    position: static;
  }
}
</style>
