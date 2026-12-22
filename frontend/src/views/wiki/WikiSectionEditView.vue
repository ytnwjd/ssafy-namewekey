<!--
  위키 섹션 편집 화면. 경로 · 제목 · 위쪽 취소/저장, 왼쪽 섹션 목록, 오른쪽 편집기.
  저장하거나 그만두면 문서(기업 위키는 기업 상세)의 그 섹션으로 돌아간다.
  문서는 purpose=edit로 불러 조회 수를 올리지 않는다.
-->
<script setup>
import { Lock } from '@lucide/vue'
import Button from 'primevue/button'
import { useToast } from 'primevue/usetoast'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
  RouterLink,
  useRoute,
  useRouter,
} from 'vue-router'

import { fetchWikiDocument } from '@/api/wiki'
import WikiSectionEditor from '@/components/wiki/WikiSectionEditor.vue'
import { useAuthStore } from '@/stores/auth'
import { showPageError } from '@/utils/pageError'
import { EDIT_SCOPE_LABEL, replaceSection } from '@/utils/wiki'
import { afterEditLocation, editNav, findSectionIn, sectionEditLocation } from '@/utils/wikiEdit'

const FORM_ID = 'wiki-section-edit-form'
const LEAVE_MESSAGE = '저장하지 않은 내용이 있어요. 나갈까요?'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const toast = useToast()

const wiki = ref(null)
const isLoading = ref(false)
const error = ref(null)
const isDirty = ref(false)
const isSaving = ref(false)
// 편집 충돌 안내 중에는 저장 버튼을 잠근다 (최신 내용 / 내 내용 중 고른 뒤 저장)
const isBlocked = ref(false)
// 저장을 마치고 돌아갈 때는 나가기 확인을 묻지 않는다
let isLeavingAfterSave = false
const editorRef = ref(null)
let controller = null

const documentId = computed(() => Number(route.params.id))
const sectionId = computed(() => Number(route.params.sectionId))
const nav = computed(() => editNav(wiki.value?.sections))
const current = computed(() => nav.value.find((item) => item.id === sectionId.value) ?? null)
const section = computed(() => findSectionIn(wiki.value?.sections, sectionId.value))
const canEdit = computed(() => Boolean(section.value?.canEdit) && !section.value?.isHidden)
const backLocation = computed(() => afterEditLocation(wiki.value, sectionId.value))
const listLocation = computed(() =>
  wiki.value?.docType === 'company' ? { name: 'companies' } : { name: 'wiki' },
)
// 편집 권한 변경은 개인 위키 주인만 (기업 위키는 누구나 고칠 수 있게 고정)
const canChangeScope = computed(
  () => wiki.value?.docType === 'personal' && wiki.value.owner?.id === auth.user?.id,
)

async function load() {
  controller?.abort()
  controller = new AbortController()
  isLoading.value = true
  error.value = null

  try {
    wiki.value = await fetchWikiDocument(documentId.value, {
      signal: controller.signal,
      purpose: 'edit',
    })
    document.title = `${wiki.value.title} 편집 | 남의 WeKey`
  } catch (failure) {
    if (failure.code === 'REQUEST_CANCELED') {
      return
    }

    // 없는 문서 · 다른 반 문서는 404 화면으로 바꾼다
    if (failure.status === 404) {
      showPageError(failure)
      return
    }

    error.value = failure
  } finally {
    isLoading.value = false
  }
}

function handleSaved() {
  isLeavingAfterSave = true
  toast.add({ severity: 'success', summary: '섹션을 저장했어요.', life: 3000 })
  router.push(backLocation.value)
}

function handleCancel() {
  router.push(backLocation.value)
}

/** 저장 중에 섹션이 바뀐 걸 알았다. 최신 섹션을 받았으면 그것만, 아니면 문서를 다시 불러온다. */
function handleRefreshed(latest) {
  if (latest) {
    wiki.value.sections = replaceSection(wiki.value.sections, latest)
    return
  }

  load()
}

/**
 * 다른 곳으로 옮겨도 되는지. 저장 응답을 기다리는 동안에는 옮기지 않는다
 * (충돌 · 금칙어로 저장이 실패하면 쓰던 내용을 잃는다). 로그인이 풀렸으면 더 저장할 수 없으니 묻지 않는다.
 */
function confirmLeave() {
  if (!auth.isLoggedIn) {
    return true
  }

  if (isSaving.value) {
    toast.add({
      severity: 'info',
      summary: '저장하는 중이에요.',
      detail: '저장이 끝나면 옮길 수 있어요.',
      life: 3000,
    })
    return false
  }

  return !isDirty.value || window.confirm(LEAVE_MESSAGE)
}

// 다른 화면으로 가거나 새로고침 · 탭 닫기 때 쓰던 내용을 잃지 않게 묻는다
onBeforeRouteLeave(() => isLeavingAfterSave || confirmLeave())
// 왼쪽 목록에서 다른 섹션으로 옮길 때도 (같은 화면을 다시 쓰므로 Leave가 불리지 않는다)
onBeforeRouteUpdate(confirmLeave)

function warnBeforeUnload(event) {
  if (isDirty.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}

onMounted(() => window.addEventListener('beforeunload', warnBeforeUnload))

watch(documentId, load, { immediate: true })

onBeforeUnmount(() => {
  controller?.abort()
  window.removeEventListener('beforeunload', warnBeforeUnload)
})
</script>

<template>
  <div v-if="error" class="message" role="alert">
    <p>{{ error.message }}</p>
    <Button label="다시 시도" @click="load" />
  </div>

  <p v-else-if="!wiki" class="message" role="status">
    {{ isLoading ? '위키를 불러오는 중이에요.' : '' }}
  </p>

  <div v-else-if="!section" class="message" role="alert">
    <p>섹션을 찾지 못했어요. 지워졌을 수 있어요.</p>
    <Button as="router-link" :to="backLocation" label="문서로 돌아가기" />
  </div>

  <div v-else-if="!canEdit" class="message" role="alert">
    <p>이 섹션을 고칠 권한이 없어요.</p>
    <Button as="router-link" :to="backLocation" label="문서로 돌아가기" />
  </div>

  <section v-else class="page">
    <nav class="crumbs" aria-label="현재 위치">
      <RouterLink :to="listLocation">{{
        wiki.docType === 'company' ? '기업 위키' : '위키'
      }}</RouterLink>
      <span aria-hidden="true">›</span>
      <RouterLink :to="afterEditLocation(wiki)">{{ wiki.title }}</RouterLink>
      <span aria-hidden="true">›</span>
      <span aria-current="page">편집</span>
    </nav>

    <header class="head">
      <h1>
        {{ wiki.title }} 문서 편집 ·
        <span class="num">{{ current?.number }}.</span>
        {{ section.heading }}
      </h1>
      <div class="actions">
        <Button
          label="취소"
          severity="secondary"
          outlined
          :disabled="isSaving"
          @click="editorRef?.cancel()"
        />
        <Button
          type="submit"
          :form="FORM_ID"
          label="저장"
          :loading="isSaving"
          :disabled="isBlocked"
        />
      </div>
    </header>

    <div class="layout">
      <aside class="side">
        <nav class="sections" aria-label="섹션">
          <p class="side-title">섹션</p>
          <ol>
            <li v-for="item in nav" :key="item.id" :class="{ 'is-child': item.depth }">
              <span v-if="item.id === sectionId" class="item is-current" aria-current="true">
                <span class="item-name">
                  <span class="num">{{ item.number }}.</span> {{ item.heading }}
                </span>
                <span class="scope">{{ EDIT_SCOPE_LABEL[item.editScope] ?? '' }}</span>
              </span>
              <RouterLink
                v-else-if="item.canEdit"
                :to="sectionEditLocation(wiki.id, item.id)"
                class="item"
              >
                <span class="item-name">
                  <span class="num">{{ item.number }}.</span> {{ item.heading }}
                </span>
                <span class="scope">{{ EDIT_SCOPE_LABEL[item.editScope] ?? '' }}</span>
              </RouterLink>
              <span v-else class="item is-locked" title="고칠 수 없는 섹션이에요">
                <span class="item-name">
                  <span class="num">{{ item.number }}.</span> {{ item.heading }}
                </span>
                <Lock :size="12" aria-label="고칠 수 없음" />
              </span>
            </li>
          </ol>
          <p class="side-hint">'주인만' 섹션은 문서 주인만 고칠 수 있어요.</p>
        </nav>
      </aside>

      <WikiSectionEditor
        :key="section.id"
        ref="editorRef"
        :form-id="FORM_ID"
        :document-id="wiki.id"
        :section="section"
        :can-change-scope="canChangeScope"
        @saved="handleSaved"
        @cancel="handleCancel"
        @refreshed="handleRefreshed"
        @dirty="isDirty = $event"
        @saving="isSaving = $event"
        @blocked="isBlocked = $event"
      />
    </div>
  </section>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.crumbs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

.crumbs a {
  color: var(--color-text-sub);
}

.head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.head h1 {
  margin: 0;
  font-size: 24px;
  line-height: 32px;
  font-weight: 700;
}

.actions {
  display: flex;
  gap: 8px;
}

.layout {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  align-items: start;
  gap: 24px;
}

.side {
  position: sticky;
  top: 16px;
}

.sections {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}

.side-title {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
  font-weight: 500;
}

.sections ol {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.sections li.is-child {
  padding-left: 12px;
}

.item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 8px;
  border-radius: var(--radius-control);
  color: var(--color-text);
  font-size: 14px;
  line-height: 20px;
  text-decoration: none;
}

a.item:hover {
  background: var(--color-bg);
}

.item.is-current {
  background: var(--color-surface-green);
  font-weight: 700;
}

.item.is-locked {
  color: var(--color-text-sub);
}

.item-name {
  overflow: hidden;
  min-width: 0;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.scope {
  flex: none;
  color: var(--color-text-sub);
  font-size: 11px;
  line-height: 16px;
  font-weight: 400;
}

.side-hint {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

.message {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 48px 0;
  color: var(--color-text-sub);
  text-align: center;
}

@media (max-width: 960px) {
  .layout {
    grid-template-columns: minmax(0, 1fr);
  }

  .side {
    position: static;
  }
}
</style>
