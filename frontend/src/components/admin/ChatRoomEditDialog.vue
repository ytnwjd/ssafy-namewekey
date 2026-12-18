<!-- 채팅방 만들기 · 고치기 창. 루트는 새 방의 반을 고르고, 반장 방은 자기 반으로 들어간다. 반 · 종류 · 기업은 만든 뒤 바꾸지 않는다. -->
<script setup>
import AutoComplete from 'primevue/autocomplete'
import Button from 'primevue/button'
import Checkbox from 'primevue/checkbox'
import Dialog from 'primevue/dialog'
import InputText from 'primevue/inputtext'
import Select from 'primevue/select'
import Textarea from 'primevue/textarea'
import { computed, onBeforeUnmount, ref } from 'vue'

import { fetchCompanyOptions } from '@/api/admin'
import { useAuthStore } from '@/stores/auth'
import {
  changedRoomFields,
  createRoomDraft,
  ROOM_DESCRIPTION_MAX,
  ROOM_NAME_MAX,
  ROOM_TYPES,
  roomCreatePayload,
  roomDraftErrors,
  roomTypeLabel,
} from '@/utils/chatRoomAdmin'

const props = defineProps({
  /** 고칠 방. null이면 새 방 */
  room: { type: Object, default: null },
  /** 루트가 고를 수 있는 반 목록 */
  classes: { type: Array, default: () => [] },
  /** 반 목록을 못 불러왔을 때 안내 문구 */
  classesError: { type: String, default: '' },
  isLoadingClasses: { type: Boolean, default: false },
  /** 루트가 새 방을 만들 때 미리 골라 둘 반 (목록에서 보고 있는 반) */
  defaultClassId: { type: Number, default: null },
  isSubmitting: { type: Boolean, default: false },
  error: { type: String, default: '' },
})

const emit = defineEmits(['save', 'close', 'reload-classes'])

const auth = useAuthStore()

const draft = ref({
  ...createRoomDraft(props.room),
  ...(!props.room && auth.isRoot && { classId: props.defaultClassId }),
})
const showErrors = ref(false)
const companies = ref([])
// 기업 검색이 실패했을 때 안내 (결과 없음과 구분한다)
const companySearchError = ref('')

const isNew = computed(() => !props.room)
const errors = computed(() =>
  showErrors.value
    ? roomDraftErrors(draft.value, { isNew: isNew.value, needsClass: auth.isRoot })
    : {},
)
const classText = computed(() =>
  isNew.value ? (auth.user?.class?.name ?? '') : (props.room.class?.name ?? ''),
)

let controller = null

// 기업 이름을 칠 때마다 찾는다. 앞 요청은 취소해서 늦게 온 결과가 덮어쓰지 않게 한다
async function searchCompanies(event) {
  controller?.abort()
  controller = new AbortController()

  try {
    companies.value = await fetchCompanyOptions(event.query, { signal: controller.signal })
    companySearchError.value = ''
  } catch (failure) {
    if (failure.code !== 'REQUEST_CANCELED') {
      companies.value = []
      companySearchError.value = '기업을 찾지 못했어요. 잠시 뒤 다시 입력해 주세요.'
    }
  }
}

onBeforeUnmount(() => controller?.abort())

function handleSubmit() {
  if (props.isSubmitting) {
    return
  }

  showErrors.value = true
  const [firstError] = Object.keys(errors.value)
  if (firstError) {
    document.getElementById(`room-${firstError}`)?.focus()
    return
  }

  if (isNew.value) {
    emit('save', roomCreatePayload(draft.value, { isRoot: auth.isRoot }))
    return
  }

  const changes = changedRoomFields(props.room, draft.value)
  if (changes) {
    emit('save', changes)
  } else {
    emit('close')
  }
}

function handleVisible(visible) {
  if (!visible && !props.isSubmitting) {
    emit('close')
  }
}
</script>

<template>
  <Dialog
    :visible="true"
    modal
    :header="isNew ? '채팅방 만들기' : '채팅방 고치기'"
    :draggable="false"
    :closable="!isSubmitting"
    :style="{ width: '520px', maxWidth: 'calc(100vw - 32px)' }"
    @update:visible="handleVisible"
  >
    <form class="form" novalidate @submit.prevent="handleSubmit">
      <div class="field">
        <label :for="isNew && auth.isRoot ? 'room-classId' : undefined">반</label>
        <Select
          v-if="isNew && auth.isRoot"
          v-model="draft.classId"
          input-id="room-classId"
          :options="classes"
          option-label="name"
          option-value="id"
          :placeholder="isLoadingClasses ? '반 목록을 불러오는 중이에요' : '반을 골라 주세요'"
          :loading="isLoadingClasses"
          :invalid="Boolean(errors.classId)"
          :disabled="isSubmitting"
        />
        <div v-if="isNew && auth.isRoot && classesError" class="load-error" role="alert">
          <span>{{ classesError }}</span>
          <Button
            label="다시 불러오기"
            size="small"
            severity="secondary"
            variant="text"
            :loading="isLoadingClasses"
            @click="emit('reload-classes')"
          />
        </div>
        <p v-else class="fixed">{{ classText }}</p>
        <p v-if="errors.classId" class="error">{{ errors.classId }}</p>
      </div>

      <div class="field">
        <label :for="isNew ? 'room-type' : undefined">종류</label>
        <Select
          v-if="isNew"
          v-model="draft.roomType"
          input-id="room-type"
          :options="ROOM_TYPES"
          option-label="label"
          option-value="value"
          :disabled="isSubmitting"
        />
        <p v-else class="fixed">
          {{ roomTypeLabel(room.roomType) }}
          <template v-if="room.company"> · {{ room.company.name }}</template>
        </p>
      </div>

      <div v-if="isNew && draft.roomType === 'company'" class="field">
        <label for="room-company">기업</label>
        <AutoComplete
          v-model="draft.company"
          input-id="room-company"
          :suggestions="companies"
          option-label="name"
          force-selection
          dropdown
          placeholder="기업 이름으로 찾기"
          :invalid="Boolean(errors.company)"
          :disabled="isSubmitting"
          @complete="searchCompanies"
        />
        <p v-if="errors.company" id="room-company-error" class="error">{{ errors.company }}</p>
        <p v-else-if="companySearchError" class="error" role="alert">{{ companySearchError }}</p>
      </div>

      <div class="field">
        <label for="room-name">방 이름</label>
        <InputText
          id="room-name"
          v-model="draft.name"
          :maxlength="ROOM_NAME_MAX"
          :invalid="Boolean(errors.name)"
          :aria-describedby="errors.name ? 'room-name-error' : undefined"
          :disabled="isSubmitting"
          placeholder="예: 코딩 테스트"
        />
        <p v-if="errors.name" id="room-name-error" class="error">{{ errors.name }}</p>
      </div>

      <div class="field">
        <label for="room-description">설명 <span class="sub">(선택)</span></label>
        <Textarea
          id="room-description"
          v-model="draft.description"
          rows="2"
          fluid
          :maxlength="ROOM_DESCRIPTION_MAX"
          :disabled="isSubmitting"
          placeholder="어떤 이야기를 나누는 방인지 적어 주세요."
        />
      </div>

      <label v-if="isNew && draft.roomType !== 'all'" class="check">
        <Checkbox
          v-model="draft.isDefault"
          binary
          input-id="room-default"
          :disabled="isSubmitting"
        />
        <span
          >기본 방
          <span class="sub">(반 사람 모두 들어오고, 새로 승인된 사람도 들어와요)</span></span
        >
      </label>
      <p v-else-if="isNew" class="sub">반 전체방은 반 사람이 모두 들어오는 기본 방이에요.</p>

      <p v-if="error" class="error" role="alert">{{ error }}</p>

      <div class="actions">
        <Button
          type="button"
          label="취소"
          severity="secondary"
          variant="outlined"
          :disabled="isSubmitting"
          @click="emit('close')"
        />
        <Button type="submit" :label="isNew ? '만들기' : '저장'" :loading="isSubmitting" />
      </div>
    </form>
  </Dialog>
</template>

<style scoped>
.form {
  display: flex;
  flex-direction: column;
  gap: 16px;
  font-size: 14px;
  line-height: 20px;
}

.form p {
  margin: 0;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field label {
  font-weight: 500;
}

.sub,
.fixed {
  color: var(--color-text-sub);
  font-weight: 400;
}

.check {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.error {
  color: var(--color-danger);
}

.load-error {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--color-danger);
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
