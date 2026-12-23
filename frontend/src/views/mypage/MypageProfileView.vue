<!--
  마이페이지 기본 정보. 한 줄 소개 · GitHub · 희망 직군 · 시연 동의를 고친다. 이름 · 반은 읽기만.
  보유 기술은 폼 저장과 따로, 추가 · 숙련도 변경 · 삭제할 때마다 바로 저장된다.
  프로필 사진은 폼 저장과 따로, 고르면 바로 올라간다.
-->
<script setup>
import { CircleAlert } from '@lucide/vue'
import Button from 'primevue/button'
import Checkbox from 'primevue/checkbox'
import InputText from 'primevue/inputtext'
import { useToast } from 'primevue/usetoast'
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'

import {
  deleteProfileImage,
  fetchJobRoles,
  fetchMyProfile,
  updateMyProfile,
  uploadProfileImage,
} from '@/api/profiles'
import BaseCard from '@/components/common/BaseCard.vue'
import MyRecommendedRoles from '@/components/mypage/MyRecommendedRoles.vue'
import MySkillsEditor from '@/components/mypage/MySkillsEditor.vue'
import { useAuthStore } from '@/stores/auth'
import MyInterestCompanies from '@/components/mypage/MyInterestCompanies.vue'
import {
  MAX_HEADLINE,
  PROFILE_IMAGE_ACCEPT,
  toProfileChanges,
  toProfileFailure,
  toProfileForm,
  mergeSavedProfile,
  validateProfileForm,
  validateProfileImage,
} from '@/utils/myProfile'
import { MAX_DESIRED_ROLES, toggleRole } from '@/utils/signupForm'
import { initialOf, myWikiLocation } from '@/utils/wiki'

const toast = useToast()
const auth = useAuthStore()

const profile = ref(null)
const jobRoles = ref([])
const isLoading = ref(true)
const loadError = ref('')
const isSaving = ref(false)
const failure = ref('')
const fieldErrors = ref({})

const fileInput = ref(null)
const imageAction = ref('') // 'upload' | 'delete' | ''
const imageError = ref('')

// 저장된 값. 바뀐 필드만 보내고, 바뀐 게 없으면 저장 버튼을 끈다
const original = ref(toProfileForm({}))
const form = reactive(toProfileForm({}))

let controller = null

const changes = computed(() => toProfileChanges(form, original.value))
const isDirty = computed(() => Object.keys(changes.value).length > 0)
const headlineLength = computed(() => form.headline.trim().length)
const myWiki = computed(() => myWikiLocation(auth.user))

function rank(slug) {
  return form.desiredRoles.indexOf(slug) + 1
}

function apply(data) {
  profile.value = data
  original.value = toProfileForm(data)
  Object.assign(form, toProfileForm(data))
}

async function load() {
  controller?.abort()
  controller = new AbortController()
  isLoading.value = true
  loadError.value = ''

  try {
    const [data, roles] = await Promise.all([
      fetchMyProfile({ signal: controller.signal }),
      fetchJobRoles(),
    ])

    apply(data)
    jobRoles.value = roles
  } catch (error) {
    if (error.code !== 'ERR_CANCELED') {
      loadError.value = error.message
    }
  } finally {
    isLoading.value = false
  }
}

/** 보유 기술만 바꾼다. 아직 저장하지 않은 폼 입력은 그대로 둔다. */
function applySkills(data) {
  profile.value = { ...profile.value, skills: data.skills }
}

function clearError(field) {
  fieldErrors.value = { ...fieldErrors.value, [field]: '' }
  failure.value = ''
}

function pickRole(slug) {
  form.desiredRoles = toggleRole(form.desiredRoles, slug)
  clearError('desiredRoles')
}

function reset() {
  Object.assign(form, { ...original.value, desiredRoles: [...original.value.desiredRoles] })
  fieldErrors.value = {}
  failure.value = ''
}

async function save() {
  // 서버에 보내기 전에 화면에서 먼저 막는다. 서버도 같은 규칙으로 다시 검사한다
  const errors = validateProfileForm(form, original.value)

  fieldErrors.value = errors
  failure.value = ''

  if (Object.keys(errors).length || !isDirty.value) {
    return
  }

  isSaving.value = true

  try {
    const saved = await updateMyProfile(changes.value)

    // 저장하는 사이 바뀐 보유 기술 · 사진을 저장 응답이 덮지 않게, 응답이 온 뒤의 화면 값과 합친다
    apply(mergeSavedProfile(profile.value, saved))
    toast.add({ severity: 'success', summary: '기본 정보를 저장했어요.', life: 3000 })
  } catch (error) {
    const result = toProfileFailure(error)

    fieldErrors.value = result.fields
    failure.value = result.message
  } finally {
    isSaving.value = false
  }
}

// 사진만 바꾼다. 아직 저장하지 않은 폼 입력은 그대로 둔다
function applyImage(data) {
  profile.value = { ...profile.value, profileImage: data.profileImage }

  // 헤더 아바타도 바로 바꾼다
  if (auth.user) {
    auth.setUser({ ...auth.user, profileImage: data.profileImage })
  }
}

async function runImageAction(action, request, message) {
  imageAction.value = action
  imageError.value = ''

  try {
    applyImage(await request())
    toast.add({ severity: 'success', summary: message, life: 3000 })
  } catch (error) {
    imageError.value = toProfileFailure(error).fields.image ?? error.message
  } finally {
    imageAction.value = ''
  }
}

function pickImage(event) {
  const [file] = event.target.files

  // 같은 파일을 다시 골라도 change가 오게 비운다
  event.target.value = ''

  if (!file) {
    return
  }

  const error = validateProfileImage(file)

  if (error) {
    imageError.value = error
    return
  }

  runImageAction('upload', () => uploadProfileImage(file), '프로필 사진을 바꿨어요.')
}

function removeImage() {
  runImageAction('delete', deleteProfileImage, '프로필 사진을 지웠어요.')
}

onMounted(load)
onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <section class="page" :aria-busy="isLoading">
    <div class="heading">
      <h1>마이페이지</h1>
      <p>개인 위키 프로필과 직군 추천에 쓰이는 정보예요.</p>
    </div>

    <div v-if="loadError" class="message">
      <p role="alert">{{ loadError }}</p>
      <Button label="다시 불러오기" severity="secondary" variant="outlined" @click="load" />
    </div>

    <!-- 넓은 화면: 왼쪽에 직접 고치는 기본 정보 · 보유 기술, 오른쪽 보조 열에 추천 직군 · 관심 기업 -->
    <form v-else-if="profile" class="layout" novalidate @submit.prevent="save">
      <div class="main">
        <BaseCard as="section" title="기본 정보" title-tag="h2">
          <div class="photo">
            <div class="avatar" aria-hidden="true">
              <img v-if="profile.profileImage" :src="profile.profileImage" alt="" />
              <span v-else>{{ initialOf(profile.name) }}</span>
            </div>
            <div class="photo-body">
              <div class="photo-actions">
                <Button
                  type="button"
                  :label="profile.profileImage ? '사진 변경' : '사진 올리기'"
                  size="small"
                  severity="secondary"
                  variant="outlined"
                  :loading="imageAction === 'upload'"
                  :disabled="Boolean(imageAction)"
                  @click="fileInput.click()"
                />
                <Button
                  v-if="profile.profileImage"
                  type="button"
                  label="삭제"
                  size="small"
                  severity="secondary"
                  variant="text"
                  :loading="imageAction === 'delete'"
                  :disabled="Boolean(imageAction)"
                  @click="removeImage"
                />
                <input
                  ref="fileInput"
                  class="file-input"
                  type="file"
                  :accept="PROFILE_IMAGE_ACCEPT"
                  tabindex="-1"
                  aria-hidden="true"
                  @change="pickImage"
                />
              </div>
              <span v-if="imageError" class="field-error" role="alert">{{ imageError }}</span>
              <span v-else class="hint"
                >PNG · JPG · WebP, 5MB 이하. 가운데를 정사각형으로 잘라요.</span
              >
            </div>
          </div>

          <dl class="readonly">
            <div>
              <dt>이름</dt>
              <dd>{{ profile.name }}</dd>
            </div>
            <div>
              <dt>이메일</dt>
              <dd>{{ profile.email }}</dd>
            </div>
            <div>
              <dt>반</dt>
              <dd>{{ profile.class?.name ?? '없음' }}</dd>
            </div>
          </dl>
          <p class="hint">이름 · 반을 바꾸려면 운영자에게 알려 주세요.</p>

          <div class="field">
            <label for="profile-headline">한 줄 소개</label>
            <InputText
              id="profile-headline"
              v-model="form.headline"
              :maxlength="MAX_HEADLINE"
              placeholder="예: 데이터로 문제를 푸는 백엔드 개발자"
              :invalid="Boolean(fieldErrors.headline)"
              :aria-describedby="fieldErrors.headline ? 'profile-headline-error' : undefined"
              @input="clearError('headline')"
            />
            <span v-if="fieldErrors.headline" id="profile-headline-error" class="field-error">
              {{ fieldErrors.headline }}
            </span>
            <span class="hint count">{{ headlineLength }} / {{ MAX_HEADLINE }}</span>
          </div>

          <div class="field">
            <label for="profile-github">GitHub 주소</label>
            <InputText
              id="profile-github"
              v-model="form.githubUrl"
              type="url"
              inputmode="url"
              placeholder="https://github.com/아이디"
              :invalid="Boolean(fieldErrors.githubUrl)"
              :aria-describedby="fieldErrors.githubUrl ? 'profile-github-error' : undefined"
              @input="clearError('githubUrl')"
            />
            <span v-if="fieldErrors.githubUrl" id="profile-github-error" class="field-error">
              {{ fieldErrors.githubUrl }}
            </span>
          </div>

          <fieldset
            class="field"
            :aria-describedby="
              fieldErrors.desiredRoles ? 'profile-roles-error' : 'profile-role-hint'
            "
          >
            <legend>희망 직군 (1~{{ MAX_DESIRED_ROLES }}개)</legend>
            <div class="roles">
              <button
                v-for="role in jobRoles"
                :key="role.slug"
                type="button"
                class="role"
                :aria-pressed="rank(role.slug) > 0"
                @click="pickRole(role.slug)"
              >
                <span v-if="rank(role.slug)" class="rank">{{ rank(role.slug) }}순위</span>
                {{ role.name }}
              </button>
            </div>
            <span v-if="fieldErrors.desiredRoles" id="profile-roles-error" class="field-error">
              {{ fieldErrors.desiredRoles }}
            </span>
            <span id="profile-role-hint" class="hint">
              누른 순서가 희망 순위예요. 다시 누르면 빠지고, {{ MAX_DESIRED_ROLES }}개까지 고를 수
              있어요.
            </span>
          </fieldset>

          <div class="consent">
            <Checkbox
              v-model="form.isDemoConsented"
              binary
              input-id="profile-demo"
              aria-describedby="profile-demo-hint"
            />
            <label for="profile-demo">
              <span>시연 · 발표 데이터 활용 동의</span>
              <span id="profile-demo-hint" class="hint">
                동의하지 않으면 시연 화면에서 이름과 프로필이 가려져요.
              </span>
            </label>
          </div>

          <div v-if="failure" class="failure">
            <CircleAlert :size="16" aria-hidden="true" />
            <span role="alert">{{ failure }}</span>
          </div>

          <div class="actions">
            <Button
              label="되돌리기"
              severity="secondary"
              variant="outlined"
              :disabled="!isDirty || isSaving"
              @click="reset"
            />
            <Button type="submit" label="저장" :loading="isSaving" :disabled="!isDirty" />
          </div>
        </BaseCard>

        <BaseCard as="section" title="보유 기술" title-tag="h2">
          <MySkillsEditor :skills="profile.skills" :wiki-to="myWiki" @updated="applySkills" />
        </BaseCard>
      </div>

      <aside class="side" aria-label="추천 직군과 관심 기업">
        <MyRecommendedRoles :skills="profile.skills" />

        <BaseCard as="section" title="관심 기업" title-tag="h2">
          <MyInterestCompanies :companies="profile.interestCompanies" />
        </BaseCard>
      </aside>
    </form>
  </section>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-width: 1200px;
  font-size: 14px;
  line-height: 20px;
}

h1 {
  margin: 0 0 4px;
  font-size: 24px;
  line-height: 32px;
  font-weight: 700;
}

.page p {
  margin: 0;
}

.heading p,
.hint {
  color: var(--color-text-sub);
}

.hint {
  font-size: 12px;
  line-height: 16px;
  font-weight: 400;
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

.layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  align-items: start;
  gap: 16px;
}

.main,
.side {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

/* 보조 열은 스크롤해도 화면 위쪽에 붙어 따라온다 */
.side {
  position: sticky;
  top: 16px;
}

@media (max-width: 960px) {
  .layout {
    grid-template-columns: minmax(0, 1fr);
  }

  .side {
    position: static;
  }
}

.layout :deep(.card) {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.photo {
  display: flex;
  align-items: center;
  gap: 16px;
}

.avatar {
  display: grid;
  flex: none;
  place-items: center;
  width: 72px;
  height: 72px;
  overflow: hidden;
  border-radius: 50%;
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-size: 28px;
  font-weight: 700;
}

.avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.photo-body {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.photo-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.file-input {
  display: none;
}

.readonly {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin: 0;
}

.readonly dt {
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

.readonly dd {
  margin: 2px 0 0;
  overflow-wrap: anywhere;
  font-weight: 500;
}

.readonly + .hint {
  margin-top: -12px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  margin: 0;
  padding: 0;
  border: 0;
  font-weight: 500;
}

.field legend {
  margin-bottom: 6px;
  padding: 0;
}

.count {
  align-self: flex-end;
}

.field-error {
  color: var(--color-danger);
  font-size: 12px;
  line-height: 16px;
  font-weight: 400;
}

.roles {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.role {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-pill);
  background: var(--color-card);
  color: var(--color-text);
  font: inherit;
  cursor: pointer;
}

.role[aria-pressed='true'] {
  border-color: var(--color-primary-strong);
  background: var(--color-surface-green);
}

.role:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: 2px;
}

.rank {
  color: var(--color-primary-strong);
  font-size: 12px;
  font-weight: 700;
}

.consent {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  font-weight: 500;
}

.consent label {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.failure {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--color-danger);
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

@media (max-width: 480px) {
  .readonly {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
