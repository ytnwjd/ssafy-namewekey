<!-- 채팅방 하나. 이전 메시지를 불러오고 WebSocket으로 주고받는다. 보내는 중인 메시지는 흐리게 보인다. -->
<script setup>
import { ArrowLeft, Send } from '@lucide/vue'
import Button from 'primevue/button'
import { computed, nextTick, ref, toRef, watch } from 'vue'
import { RouterLink } from 'vue-router'

import { fetchChatMessages } from '@/api/chat'
import { useChatSocket } from '@/composables/useChatSocket'
import { useAuthStore } from '@/stores/auth'
import {
  cursorOf,
  draftError,
  MESSAGE_MAX,
  mergeMessages,
  messageText,
  senderName,
  startsGroup,
} from '@/utils/chat'
import { formatTime } from '@/utils/date'

const props = defineProps({
  room: { type: Object, required: true },
})

const emit = defineEmits(['message'])

const auth = useAuthStore()

const messages = ref([])
const nextCursor = ref(null)
const isLoading = ref(false)
const isLoadingOlder = ref(false)
const loadError = ref(null)
// 보내는 중이거나 보내지 못한 내 메시지 { clientId, content, error }
const pending = ref([])
const draft = ref('')
const composerError = ref('')
const scroller = ref(null)

const roomId = toRef(() => props.room.id)

const { status, send } = useChatSocket(roomId, {
  onMessage: receive,
  onError: handleError,
  // 다시 연결되면 끊긴 동안 온 메시지를 채운다
  onOpen: () => {
    if (messages.value.length) {
      loadLatest({ keepOlder: true })
    }
  },
})

const statusText = computed(
  () =>
    ({
      connecting: '연결하는 중이에요.',
      reconnecting: '연결이 끊겼어요. 다시 연결하는 중이에요.',
      forbidden: '이 채팅방에 참여하고 있지 않아요.',
    })[status.value] ?? '',
)

let lastRequest = 0
let controller = null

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

/** 최근 메시지를 불러온다. keepOlder면 이미 받은 이전 메시지는 그대로 두고 합친다. */
async function loadLatest({ keepOlder = false } = {}) {
  controller?.abort()
  controller = new AbortController()
  const request = ++lastRequest

  if (!keepOlder) {
    isLoading.value = true
    loadError.value = null
  }

  try {
    const page = await fetchChatMessages(roomId.value, { signal: controller.signal })

    if (request !== lastRequest) {
      return
    }

    const latest = [...page.results].reverse()
    messages.value = keepOlder ? mergeMessages(messages.value, latest) : latest
    if (!keepOlder) {
      nextCursor.value = cursorOf(page.next)
    }
    await scrollToBottom()
  } catch (failure) {
    if (request === lastRequest && failure.code !== 'REQUEST_CANCELED' && !keepOlder) {
      loadError.value = failure
    }
  } finally {
    if (request === lastRequest) {
      isLoading.value = false
    }
  }
}

async function loadOlder() {
  if (!nextCursor.value || isLoadingOlder.value) {
    return
  }

  isLoadingOlder.value = true
  const id = roomId.value
  const element = scroller.value
  const heightBefore = element?.scrollHeight ?? 0

  try {
    const page = await fetchChatMessages(id, { cursor: nextCursor.value })

    if (id !== roomId.value) {
      return
    }

    messages.value = mergeMessages(messages.value, page.results)
    nextCursor.value = cursorOf(page.next)

    // 위에 메시지가 붙어도 보고 있던 자리를 유지한다
    await nextTick()
    if (element) {
      element.scrollTop += element.scrollHeight - heightBefore
    }
  } catch (failure) {
    composerError.value = failure.message
  } finally {
    isLoadingOlder.value = false
  }
}

function receive(message, clientId) {
  if (message.roomId !== roomId.value) {
    return
  }

  const mine = clientId && pending.value.some((item) => item.clientId === clientId)
  const follow = mine || isNearBottom()

  pending.value = pending.value.filter((item) => item.clientId !== clientId)
  messages.value = mergeMessages(messages.value, [message])
  emit('message', message)

  if (follow) {
    scrollToBottom()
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
    messages.value = []
    pending.value = []
    nextCursor.value = null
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
      <h2>{{ room.name }}</h2>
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
        </div>

        <p v-if="!messages.length && !pending.length" class="center">첫 메시지를 보내 보세요.</p>

        <ol class="list">
          <li
            v-for="(message, index) in messages"
            :key="message.id"
            class="message"
            :class="{
              mine: message.sender?.id === auth.user?.id,
              system: message.messageType === 'system',
              muted: message.isHidden || message.isDeleted,
            }"
          >
            <span v-if="startsGroup(messages[index - 1], message)" class="sender">
              {{ senderName(message) }}
            </span>
            <span class="bubble-row">
              <span class="bubble">{{ messageText(message) }}</span>
              <time class="time" :datetime="message.createdAt">
                {{ formatTime(message.createdAt) }}
              </time>
            </span>
          </li>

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
  padding: 12px 16px;
  border-bottom: 1px solid var(--color-border);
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
  padding: 6px 16px;
  background: var(--color-surface-peach);
  font-size: 13px;
}

.messages {
  flex: 1;
  min-height: 0;
  padding: 12px 16px;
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
  justify-content: center;
}

.list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.message {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
}

.message.mine {
  align-items: flex-end;
}

.sender {
  margin-top: 8px;
  color: var(--color-text-sub);
  font-size: 12px;
}

.message.mine .sender {
  display: none;
}

.bubble-row {
  display: flex;
  align-items: flex-end;
  gap: 6px;
  max-width: 80%;
}

.message.mine .bubble-row {
  flex-direction: row-reverse;
}

.bubble {
  padding: 8px 12px;
  border-radius: 14px;
  background: var(--color-card);
  border: 1px solid var(--color-border);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.message.mine .bubble {
  border-color: transparent;
  background: var(--color-surface-green);
}

.message.muted .bubble {
  color: var(--color-text-sub);
  font-style: italic;
}

.message.system {
  align-items: center;
}

.message.pending .bubble {
  opacity: 0.6;
}

.time {
  flex-shrink: 0;
  color: var(--color-text-sub);
  font-size: 11px;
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
  padding: 12px 16px 4px;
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
  padding: 0 16px 8px;
  color: var(--color-danger);
  font-size: 13px;
}

@media (max-width: 767px) {
  .back {
    display: inline-flex;
  }
}
</style>
