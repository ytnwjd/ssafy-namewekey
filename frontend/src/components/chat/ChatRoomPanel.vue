<!-- 채팅방 하나. 이전 메시지를 불러오고 WebSocket으로 주고받는다. 보내는 중인 메시지는 흐리게 보인다. -->
<script setup>
import { ArrowLeft, Send } from '@lucide/vue'
import Button from 'primevue/button'
import { useToast } from 'primevue/usetoast'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, toRef, watch } from 'vue'
import { RouterLink } from 'vue-router'

import { addChatReaction, removeChatReaction } from '@/api/chat'
import ChatReactions from '@/components/chat/ChatReactions.vue'
import { useChatMessages } from '@/composables/useChatMessages'
import { useChatSocket } from '@/composables/useChatSocket'
import { useAuthStore } from '@/stores/auth'
import {
  draftError,
  MESSAGE_MAX,
  messageText,
  senderInitial,
  senderName,
  startsDay,
  startsGroup,
} from '@/utils/chat'
import { canReact } from '@/utils/chatReactions'
import { formatDate, formatLongDate, formatTime } from '@/utils/date'

const props = defineProps({
  room: { type: Object, required: true },
})

const emit = defineEmits(['message', 'read'])

const auth = useAuthStore()
const toast = useToast()
const roomId = toRef(() => props.room.id)

// 메시지 불러오기는 composable, 이 컴포넌트는 화면만 맡는다
const { messages, nextCursor, isLoading, isLoadingOlder, loadError, olderError, ...history } =
  useChatMessages(roomId)

// 보내는 중이거나 보내지 못한 내 메시지 { clientId, content, error }
const pending = ref([])
const draft = ref('')
const composerError = ref('')
const scroller = ref(null)

const { status, send } = useChatSocket(roomId, {
  onMessage: receive,
  onReaction: receiveReaction,
  onError: handleError,
  // 다시 연결되면 끊긴 동안 온 메시지를 채운다
  onOpen: () => {
    if (messages.value.length) {
      loadLatest({ keepOlder: true })
    }
  },
})

// 방은 모두 내 반 방이라 반 이름은 내 정보에서 가져온다
const roomInfo = computed(() =>
  [auth.user?.class?.name, props.room.memberCount && `${props.room.memberCount}명 참여`]
    .filter(Boolean)
    .join(' · '),
)

const statusText = computed(
  () =>
    ({
      connecting: '연결하는 중이에요.',
      reconnecting: '연결이 끊겼어요. 다시 연결하는 중이에요.',
      forbidden: '이 채팅방에 참여하고 있지 않아요.',
      unauthorized: '채팅 연결을 확인하지 못했어요. 다시 로그인해 주세요.',
    })[status.value] ?? '',
)

function isNearBottom() {
  const element = scroller.value

  return !element || element.scrollHeight - element.scrollTop - element.clientHeight < 80
}

async function scrollToBottom() {
  await nextTick()

  if (scroller.value) {
    scroller.value.scrollTop = scroller.value.scrollHeight
  }
}

// 스크롤이 움직이면 이모티콘 선택 창이 닫힌다 → 열려 있는 동안은 미뤘다가 닫힐 때 내려간다
// 다른 메시지의 창으로 바로 옮기면 새 창이 열린 뒤에 앞 창이 닫힌다 → 열린 수로 센다
let openPickers = 0
let followLater = false

function followBottom() {
  if (openPickers) {
    followLater = true
  } else {
    scrollToBottom()
  }
}

function openPicker() {
  openPickers += 1
}

function closePicker() {
  openPickers -= 1

  if (!openPickers && followLater) {
    followLater = false
    scrollToBottom()
  }
}

// 방을 보고 있으면 맨 마지막 메시지까지 읽은 것으로 알린다 (입장 · 새 메시지).
// 방 id를 같이 보내서, 방을 바꾼 직후 늦게 끝난 요청이 다른 방을 읽음 처리하지 않게 한다
// 다른 탭을 보고 있을 때 온 메시지는 읽지 않은 것이다 → 탭으로 돌아오면 그때 알린다
function emitRead() {
  if (document.visibilityState === 'hidden') {
    return
  }

  const latest = messages.value.at(-1)

  if (latest) {
    emit('read', roomId.value, latest.id)
  }
}

onMounted(() => document.addEventListener('visibilitychange', emitRead))
onBeforeUnmount(() => document.removeEventListener('visibilitychange', emitRead))

async function loadLatest(options) {
  if (await history.loadLatest(options)) {
    emitRead()
    await scrollToBottom()
  }
}

async function loadOlder() {
  const element = scroller.value
  const heightBefore = element?.scrollHeight ?? 0

  if (!(await history.loadOlder())) {
    return
  }

  // 위에 메시지가 붙어도 보고 있던 자리를 유지한다
  await nextTick()

  if (element) {
    element.scrollTop += element.scrollHeight - heightBefore
  }
}

function receive(message, clientId) {
  if (message.roomId !== roomId.value) {
    return
  }

  // 내가 보낸 메시지거나 맨 아래를 보고 있었을 때만 따라 내려간다
  const mine = clientId && pending.value.some((item) => item.clientId === clientId)
  const follow = mine || isNearBottom()

  pending.value = pending.value.filter((item) => item.clientId !== clientId)
  history.add(message)
  emit('message', message)
  emitRead()

  if (follow) {
    followBottom()
  }
}

/** 이모티콘이 바뀌었다. 맨 아래를 보고 있었으면 새 줄이 가려지지 않게 따라 내려간다. */
function applyReaction(change) {
  const follow = isNearBottom()

  history.react(change)

  if (follow) {
    followBottom()
  }
}

// 응답을 기다리는 "메시지:이모티콘". 같은 것을 연달아 눌러도 한 번만 보낸다
const reacting = new Set()

// "메시지:이모티콘"마다 내 반응 알림을 받은 횟수.
// 같은 계정의 다른 탭에서 바꾼 알림이 내 응답보다 먼저 올 수 있어서, 요청하는 동안 알림이 왔으면
// 응답 대신 알림을 최신 상태로 본다
const myReactionEvents = new Map()

function receiveReaction(change) {
  if (change.userId === auth.user?.id) {
    const key = `${change.messageId}:${change.emoji}`
    myReactionEvents.set(key, (myReactionEvents.get(key) ?? 0) + 1)
  }

  applyReaction(change)
}

async function toggleReaction(message, emoji, added) {
  const key = `${message.id}:${emoji}`

  if (reacting.has(key)) {
    return
  }

  reacting.add(key)
  const seen = myReactionEvents.get(key) ?? 0

  try {
    await (added ? addChatReaction : removeChatReaction)(message.id, emoji)

    // 그사이 알림이 왔으면 이미 반영됐다. 알림이 끊겼을 때만 응답대로 바꾼다
    if ((myReactionEvents.get(key) ?? 0) === seen) {
      applyReaction({ messageId: message.id, emoji, userId: auth.user.id, added })
    }
  } catch (failure) {
    toast.add({ severity: 'error', summary: failure.message, life: 5000 })
  } finally {
    reacting.delete(key)
  }
}

function handleError(error) {
  const target = pending.value.find((item) => item.clientId === error.clientId)

  if (target) {
    target.error = error.message
  } else {
    composerError.value = error.message
  }
}

function deliver(item) {
  item.error = ''

  if (!send(item.content, item.clientId)) {
    item.error = '연결이 끊겨서 보내지 못했어요.'
  }
}

function submit() {
  composerError.value = draftError(draft.value)

  if (composerError.value) {
    return
  }

  const item = { clientId: crypto.randomUUID(), content: draft.value.trim(), error: '' }
  pending.value.push(item)
  draft.value = ''
  deliver(pending.value.at(-1))
  scrollToBottom()
}

function discard(item) {
  pending.value = pending.value.filter((other) => other !== item)
}

function onKeydown(event) {
  // 한글 조합 중 Enter는 글자를 확정하는 키라 보내지 않는다
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    submit()
  }
}

watch(
  roomId,
  () => {
    history.reset()
    pending.value = []
    composerError.value = ''
    draft.value = ''
    loadLatest()
  },
  { immediate: true },
)
</script>

<template>
  <section class="panel" :aria-label="`${room.name} 채팅방`">
    <header class="header">
      <RouterLink :to="{ name: 'chat' }" class="back" aria-label="채팅방 목록으로">
        <ArrowLeft :size="20" />
      </RouterLink>
      <div class="title">
        <h2>{{ room.name }}</h2>
        <p v-if="roomInfo">{{ roomInfo }}</p>
      </div>
    </header>

    <p v-if="statusText" class="status" role="status">{{ statusText }}</p>

    <div ref="scroller" class="messages" aria-live="polite">
      <div v-if="loadError" class="center" role="alert">
        <p>{{ loadError.message }}</p>
        <Button label="다시 시도" size="small" @click="loadLatest()" />
      </div>

      <p v-else-if="isLoading && !messages.length" class="center">메시지를 불러오는 중이에요.</p>

      <template v-else>
        <div v-if="nextCursor" class="older">
          <Button
            label="이전 메시지 더 보기"
            size="small"
            text
            :loading="isLoadingOlder"
            @click="loadOlder"
          />
          <p v-if="olderError" class="older-error" role="alert">{{ olderError }}</p>
        </div>

        <p v-if="!messages.length && !pending.length" class="center">첫 메시지를 보내 보세요.</p>

        <ol class="list">
          <template v-for="(message, index) in messages" :key="message.id">
            <li v-if="startsDay(messages[index - 1], message)" class="day">
              <time :datetime="formatDate(message.createdAt).replaceAll('.', '-')">
                {{ formatLongDate(message.createdAt) }}
              </time>
            </li>
            <li
              class="message"
              :class="{
                mine: message.sender?.id === auth.user?.id,
                system: message.messageType === 'system',
                muted: message.isHidden || message.isDeleted,
              }"
            >
              <template v-if="startsGroup(messages[index - 1], message)">
                <span class="avatar" aria-hidden="true">
                  <img
                    v-if="message.sender?.profileImage"
                    :src="message.sender.profileImage"
                    alt=""
                  />
                  <template v-else>{{ senderInitial(message) }}</template>
                </span>
                <span class="sender">{{ senderName(message) }}</span>
              </template>
              <span class="bubble-row">
                <span class="bubble">{{ messageText(message) }}</span>
                <ChatReactions
                  v-if="canReact(message)"
                  :reactions="message.reactions"
                  :user-id="auth.user?.id"
                  @toggle="(emoji, added) => toggleReaction(message, emoji, added)"
                  @open="openPicker"
                  @close="closePicker"
                >
                  <time class="time" :datetime="message.createdAt">
                    {{ formatTime(message.createdAt) }}
                  </time>
                </ChatReactions>
                <time v-else class="time" :datetime="message.createdAt">
                  {{ formatTime(message.createdAt) }}
                </time>
              </span>
            </li>
          </template>

          <li v-for="item in pending" :key="item.clientId" class="message mine pending">
            <span class="bubble-row">
              <span class="bubble">{{ item.content }}</span>
              <span class="time">{{ item.error ? '' : '보내는 중' }}</span>
            </span>
            <span v-if="item.error" class="failed" role="alert">
              {{ item.error }}
              <button type="button" class="link" @click="deliver(item)">다시 보내기</button>
              <button type="button" class="link" @click="discard(item)">지우기</button>
            </span>
          </li>
        </ol>
      </template>
    </div>

    <form class="composer" @submit.prevent="submit">
      <textarea
        v-model="draft"
        rows="2"
        :maxlength="MESSAGE_MAX"
        placeholder="메시지를 입력하세요. Enter로 보내고 Shift+Enter로 줄을 바꿔요."
        aria-label="메시지"
        :disabled="status === 'forbidden'"
        @keydown="onKeydown"
        @input="composerError = ''"
      />
      <Button type="submit" aria-label="보내기" :disabled="status !== 'open' || !draft.trim()">
        <Send :size="18" />
      </Button>
    </form>
    <p v-if="composerError" class="composer-error" role="alert">{{ composerError }}</p>
  </section>
</template>

<style scoped>
.panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 20px;
  border-bottom: 1px solid var(--color-border);
}

.title {
  min-width: 0;
}

.title p {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

h2 {
  margin: 0;
  overflow: hidden;
  font-size: 16px;
  line-height: 24px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.back {
  display: none;
  color: inherit;
}

.status {
  margin: 0;
  padding: 6px 20px;
  background: var(--color-surface-peach);
  font-size: 13px;
}

.messages {
  flex: 1;
  min-height: 0;
  padding: 12px 20px;
  overflow-y: auto;
}

.center {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  margin: 24px 0;
  color: var(--color-text-sub);
  text-align: center;
}

.center p {
  margin: 0;
}

.older {
  display: flex;
  flex-direction: column;
  align-items: center;
}

.older-error {
  margin: 0;
  color: var(--color-danger);
  font-size: 12px;
}

.list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.day {
  align-self: center;
  margin: 12px 0 4px;
  padding: 2px 12px;
  border-radius: var(--radius-pill);
  background: color-mix(in srgb, var(--color-border) 45%, var(--color-card));
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

/* 왼쪽 여백은 아바타 자리다. 이어 보낸 메시지도 같은 줄에 맞는다 */
.message {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  padding-left: 40px;
}

.message.mine {
  align-items: flex-end;
  padding-left: 0;
}

.avatar {
  position: absolute;
  top: 8px;
  left: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  overflow: hidden;
  border-radius: 50%;
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-size: 12px;
  font-weight: 600;
}

.avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.sender {
  margin-top: 8px;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

.message.mine .avatar,
.message.mine .sender,
.message.system .avatar {
  display: none;
}

.bubble-row {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  max-width: 80%;
}

.message.mine .bubble-row {
  align-items: flex-end;
}

.bubble {
  padding: 8px 12px;
  border: 1px solid transparent;
  border-radius: 12px;
  background: color-mix(in srgb, var(--color-border) 45%, var(--color-card));
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  word-break: keep-all;
}

.message.mine .bubble {
  background: var(--color-surface-green);
}

.message.muted .bubble {
  border-color: var(--color-border);
  background: var(--color-card);
  color: var(--color-text-sub);
  font-style: italic;
}

.message.system {
  align-items: center;
  padding-left: 0;
}

.message.pending .bubble {
  opacity: 0.6;
}

.time {
  flex-shrink: 0;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

.failed {
  color: var(--color-danger);
  font-size: 12px;
}

.link {
  margin-left: 6px;
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  text-decoration: underline;
  cursor: pointer;
}

.composer {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  padding: 12px 20px;
  border-top: 1px solid var(--color-border);
}

textarea {
  flex: 1;
  min-height: 44px;
  max-height: 160px;
  padding: 10px 12px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-control);
  font: inherit;
  resize: vertical;
}

.composer-error {
  margin: 0;
  padding: 0 20px 8px;
  color: var(--color-danger);
  font-size: 13px;
}

@media (max-width: 767px) {
  .back {
    display: inline-flex;
  }
}
</style>
