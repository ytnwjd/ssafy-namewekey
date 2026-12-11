<!-- 위키 문서. 프로필 헤더 · 목차 · 섹션 본문, 고칠 수 있는 섹션은 그 자리에서 편집한다. -->
<script setup>
import { History } from '@lucide/vue'
import Button from 'primevue/button'
import { useToast } from 'primevue/usetoast'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { fetchWikiDocument } from '@/api/wiki'
import WikiProfileHeader from '@/components/wiki/WikiProfileHeader.vue'
import WikiSectionBlock from '@/components/wiki/WikiSectionBlock.vue'
import { useAuthStore } from '@/stores/auth'
import { showPageError } from '@/utils/pageError'
import { buildToc, replaceSection, sectionAnchor } from '@/utils/wiki'

const route = useRoute()
const auth = useAuthStore()
const toast = useToast()

const wiki = ref(null)
const isLoading = ref(false)
const error = ref(null)
// 한 번에 한 섹션만 편집한다
const editingId = ref(null)
let controller = null
// 마지막 요청만 화면 상태를 바꾸도록 요청마다 번호를 붙인다
let lastRequest = 0

const toc = computed(() => buildToc(wiki.value?.sections))
const numberOf = computed(() => Object.fromEntries(toc.value.map((item) => [item.id, item.number])))
const canChangeScope = computed(
  () => wiki.value?.docType === 'personal' && wiki.value.owner?.id === auth.user?.id,
)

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

function startEdit(sectionId) {
  const isEditingOther = editingId.value !== null && editingId.value !== sectionId

  if (
    isEditingOther &&
    !window.confirm('편집 중인 섹션이 있어요. 그만두고 이 섹션을 편집할까요?')
  ) {
    return
  }

  editingId.value = sectionId
}

function stopEdit() {
  editingId.value = null
}

/** 저장한 섹션으로 바꾸고, 내용이 바뀌었으면 마지막 수정 정보도 나로 바꾼다. */
function handleSaved(saved) {
  const before = findSection(saved.id)

  wiki.value.sections = replaceSection(wiki.value.sections, saved)

  if (before && saved.version !== before.version) {
    wiki.value.lastEdit = {
      editor: { id: auth.user.id, name: auth.user.name },
      editedAt: saved.updatedAt,
    }
  }

  stopEdit()
  toast.add({ severity: 'success', summary: '섹션을 저장했어요.', life: 3000 })
}

/** 저장 중에 섹션이 바뀐 걸 알았다. 최신 섹션을 받았으면 그것만, 아니면 문서를 다시 불러온다. */
function handleRefreshed(latest) {
  if (latest) {
    wiki.value.sections = replaceSection(wiki.value.sections, latest)
    return
  }

  stopEdit()
  load(route.params.id)
}

function findSection(id) {
  for (const section of wiki.value.sections) {
    if (section.id === id) {
      return section
    }

    const child = section.children?.find((item) => item.id === id)

    if (child) {
      return child
    }
  }

  return null
}

watch(
  () => route.params.id,
  (id) => {
    stopEdit()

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

    <RouterLink :to="{ name: 'wiki-history', params: { id: wiki.id } }" class="history-link">
      <History :size="14" aria-hidden="true" />
      문서 전체 편집 이력
    </RouterLink>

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
          :document-id="wiki.id"
          :is-editing="editingId === section.id"
          :can-change-scope="canChangeScope"
          @edit="startEdit"
          @saved="handleSaved"
          @cancel="stopEdit"
          @refreshed="handleRefreshed"
        >
          <WikiSectionBlock
            v-for="child in section.children"
            :key="child.id"
            :section="child"
            :number="numberOf[child.id]"
            :document-id="wiki.id"
            :is-editing="editingId === child.id"
            :can-change-scope="canChangeScope"
            is-child
            @edit="startEdit"
            @saved="handleSaved"
            @cancel="stopEdit"
            @refreshed="handleRefreshed"
          />
        </WikiSectionBlock>
      </div>
    </div>
  </article>
</template>

<style scoped>
.history-link {
  display: inline-flex;
  align-items: center;
  align-self: flex-end;
  gap: 4px;
  margin-top: -16px;
  color: var(--color-text-sub);
  font-size: 13px;
  text-decoration: none;
}

.history-link:hover {
  color: var(--color-primary-strong);
}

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
