<!-- 위키 문서. 프로필 헤더 · 목차 · 섹션 본문, 고칠 수 있는 섹션은 그 자리에서 편집한다.
     기업 상세 화면은 documentId를 넘기고 header 슬롯에 기업 정보를 넣는다.
     주소(/wiki/:id)로 기업 위키를 열면 기업 상세로 옮긴다. -->
<script setup>
import { History, Plus } from '@lucide/vue'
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

import { deleteWikiSection, fetchWikiDocument, reorderWikiSections } from '@/api/wiki'
import WikiProfileHeader from '@/components/wiki/WikiProfileHeader.vue'
import WikiSectionBlock from '@/components/wiki/WikiSectionBlock.vue'
import WikiSubsectionForm from '@/components/wiki/WikiSubsectionForm.vue'
import { useAuthStore } from '@/stores/auth'
import { showPageError } from '@/utils/pageError'
import {
  appendChild,
  buildToc,
  canAddSubsection,
  canManageSubsection,
  handOffWiki,
  isOtherDocument,
  moveId,
  removeChild,
  replaceSection,
  sectionAnchor,
  setChildren,
  takeHandedOffWiki,
} from '@/utils/wiki'

const props = defineProps({
  /** 기업 상세 화면이 넘기는 문서 id. 없으면 주소의 id */
  documentId: { type: [Number, String], default: null },
})

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const toast = useToast()

const wiki = ref(null)
const isLoading = ref(false)
const error = ref(null)
// 한 번에 한 섹션만 편집한다
const editingId = ref(null)
// 열린 편집기에 저장하지 않은 내용이 있는지 (없으면 다른 섹션으로 옮길 때 묻지 않는다)
const isEditorDirty = ref(false)
// 하위 섹션 추가 입력을 연 상위 섹션
const addingParentId = ref(null)
// 하위 섹션 순서 변경 · 삭제 요청 중 (겹쳐 보내지 않게)
const isChangingChildren = ref(false)
let controller = null
// 마지막 요청만 화면 상태를 바꾸도록 요청마다 번호를 붙인다
let lastRequest = 0

const toc = computed(() => buildToc(wiki.value?.sections))
const numberOf = computed(() => Object.fromEntries(toc.value.map((item) => [item.id, item.number])))
const id = computed(() => props.documentId ?? route.params.id)
// 편집 권한 변경은 개인 위키 주인만 (기업 위키는 누구나 고칠 수 있게 고정)
const canChangeScope = computed(
  () => wiki.value?.docType === 'personal' && wiki.value.owner?.id === auth.user?.id,
)
// 하위 섹션 삭제 · 순서 변경 (개인 위키는 주인, 기업 위키는 루트)
const canManage = computed(() => Boolean(wiki.value?.canManageSections))
const subsectionPlaceholder = computed(() =>
  wiki.value?.docType === 'company'
    ? '예: 2026 하반기 코딩테스트, 1차 면접 질문'
    : '예: 코테 준비, 면접 준비, 포트폴리오',
)

async function load(id) {
  controller?.abort()
  controller = new AbortController()
  const request = ++lastRequest
  isLoading.value = true
  error.value = null

  try {
    // 기업 상세로 옮겨 오며 넘겨받은 문서가 있으면 다시 받지 않는다 (조회수가 한 번만 오르게)
    const data =
      (props.documentId && takeHandedOffWiki(id)) ||
      (await fetchWikiDocument(id, { signal: controller.signal }))

    if (request !== lastRequest) {
      return
    }

    // 기업 위키는 기업 정보와 함께 보도록 기업 상세로 옮긴다
    if (!props.documentId && data.docType === 'company' && data.company) {
      handOffWiki(data)
      router.replace({ name: 'company-detail', params: { id: String(data.company.id) } })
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
    isEditorDirty.value &&
    !window.confirm('편집 중인 섹션이 있어요. 그만두고 이 섹션을 편집할까요?')
  ) {
    return
  }

  editingId.value = sectionId
}

function stopEdit() {
  editingId.value = null
  isEditorDirty.value = false
}

const LEAVE_MESSAGE = '저장하지 않은 내용이 있어요. 나갈까요?'

// 다른 화면으로 가거나 새로고침 · 탭 닫기 때 쓰던 내용을 잃지 않게 묻는다
onBeforeRouteLeave(() => !isEditorDirty.value || window.confirm(LEAVE_MESSAGE))
// 같은 화면에서 다른 사람 위키로 갈 때도 (컴포넌트를 다시 쓰므로 Leave가 불리지 않는다)
onBeforeRouteUpdate(
  (to, from) => !isEditorDirty.value || !isOtherDocument(to, from) || window.confirm(LEAVE_MESSAGE),
)

function warnBeforeUnload(event) {
  if (isEditorDirty.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}

onMounted(() => window.addEventListener('beforeunload', warnBeforeUnload))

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
  load(id.value)
}

/** 만든 하위 섹션을 붙이고 바로 본문을 쓰도록 편집기를 연다. */
function handleCreated(parentId, child) {
  wiki.value.sections = appendChild(wiki.value.sections, parentId, child)
  addingParentId.value = null
  startEdit(child.id)
  toast.add({ severity: 'success', summary: '하위 섹션을 추가했어요.', life: 3000 })
}

async function moveChild(parent, index, delta) {
  const ids = moveId(
    parent.children.map((child) => child.id),
    index,
    delta,
  )

  if (!ids || isChangingChildren.value) {
    return
  }

  isChangingChildren.value = true

  try {
    const children = await reorderWikiSections(wiki.value.id, ids)
    wiki.value.sections = setChildren(wiki.value.sections, parent.id, children)
  } catch (failure) {
    toast.add({ severity: 'error', summary: failure.message, life: 5000 })

    // 다른 탭에서 추가 · 삭제해 목록이 달라졌으면 최신으로 다시 불러온다
    if (failure.code === 'WIKI_SECTION_ORDER_INVALID') {
      stopEdit()
      load(id.value)
    }
  } finally {
    isChangingChildren.value = false
  }
}

async function removeChildSection(child) {
  if (
    isChangingChildren.value ||
    !window.confirm(
      `'${child.heading}' 섹션을 지울까요? 편집 이력도 같이 지워지고 되돌릴 수 없어요.`,
    )
  ) {
    return
  }

  isChangingChildren.value = true

  try {
    await deleteWikiSection(wiki.value.id, child.id)
    wiki.value.sections = removeChild(wiki.value.sections, child.id)

    if (editingId.value === child.id) {
      stopEdit()
    }

    toast.add({ severity: 'success', summary: '하위 섹션을 지웠어요.', life: 3000 })
  } catch (failure) {
    toast.add({ severity: 'error', summary: failure.message, life: 5000 })
  } finally {
    isChangingChildren.value = false
  }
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
  id,
  (value) => {
    stopEdit()
    addingParentId.value = null

    if (value) {
      load(value)
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  controller?.abort()
  window.removeEventListener('beforeunload', warnBeforeUnload)
})
</script>

<template>
  <div v-if="error" class="message" role="alert">
    <p>{{ error.message }}</p>
    <Button label="다시 시도" @click="load(id.value)" />
  </div>

  <p v-else-if="!wiki" class="message" role="status">
    {{ isLoading ? '위키를 불러오는 중이에요.' : '' }}
  </p>

  <article v-else class="wiki" :aria-busy="isLoading">
    <slot name="header" :wiki="wiki">
      <WikiProfileHeader
        v-if="wiki.owner"
        :owner="wiki.owner"
        :last-edit="wiki.lastEdit"
        :view-count="wiki.viewCount"
      />
      <h1 v-else class="title">{{ wiki.title }}</h1>
    </slot>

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
          @dirty="isEditorDirty = $event"
        >
          <WikiSectionBlock
            v-for="(child, index) in section.children"
            :key="child.id"
            :section="child"
            :number="numberOf[child.id]"
            :document-id="wiki.id"
            :is-editing="editingId === child.id"
            :can-change-scope="canChangeScope"
            :can-manage="canManageSubsection(child, canManage)"
            :is-first="index === 0"
            :is-last="index === section.children.length - 1"
            :is-busy="isChangingChildren"
            is-child
            @edit="startEdit"
            @saved="handleSaved"
            @cancel="stopEdit"
            @refreshed="handleRefreshed"
            @dirty="isEditorDirty = $event"
            @move="moveChild(section, index, $event)"
            @remove="removeChildSection(child)"
          />

          <template v-if="canAddSubsection(section)">
            <WikiSubsectionForm
              v-if="addingParentId === section.id"
              :document-id="wiki.id"
              :parent-id="section.id"
              :placeholder="subsectionPlaceholder"
              @created="handleCreated(section.id, $event)"
              @cancel="addingParentId = null"
            />
            <Button
              v-else
              class="add-child"
              size="small"
              severity="secondary"
              text
              @click="addingParentId = section.id"
            >
              <Plus :size="14" aria-hidden="true" />
              하위 섹션 추가
            </Button>
          </template>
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

.add-child {
  align-self: flex-start;
  gap: 4px;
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
