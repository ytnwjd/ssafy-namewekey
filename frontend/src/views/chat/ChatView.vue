<!-- 채팅. 왼쪽 내 채팅방 목록, 오른쪽 고른 방. 모바일은 목록과 방을 한 화면씩 보여 준다. -->
<script setup>
import Button from 'primevue/button'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { fetchChatRooms, markChatRead } from '@/api/chat'
import ChatRoomList from '@/components/chat/ChatRoomList.vue'
import ChatRoomPanel from '@/components/chat/ChatRoomPanel.vue'
import { bumpRoom, mergeUnread, setUnread } from '@/utils/chat'

const route = useRoute()

const rooms = ref([])
const isLoading = ref(true)
const error = ref(null)

const activeId = computed(() => (route.params.roomId ? Number(route.params.roomId) : null))
const activeRoom = computed(() => rooms.value.find((room) => room.id === activeId.value) ?? null)

// 모바일은 한 화면만 보인다. 목록을 못 불러왔으면 에러가 보이도록 목록 쪽을 보여 준다
const showsRoom = computed(() => activeId.value !== null && !error.value)

let controller = null

async function load() {
  controller?.abort()
  controller = new AbortController()
  isLoading.value = true
  error.value = null

  try {
    rooms.value = await fetchChatRooms({ signal: controller.signal })
  } catch (failure) {
    // 화면을 떠나서 취소한 요청은 알리지 않는다
    if (failure.code !== 'REQUEST_CANCELED') {
      error.value = failure
    }
  } finally {
    isLoading.value = false
  }
}

function handleMessage(message) {
  rooms.value = bumpRoom(rooms.value, message)
}

// 방마다 서버에 보낸 마지막 읽음 위치. 같은 id를 여러 번 보내지 않는다
const readSent = new Map()

async function handleRead(roomId, messageId) {
  if ((readSent.get(roomId) ?? 0) >= messageId) {
    return
  }

  readSent.set(roomId, messageId)
  // 보고 있는 방이라 바로 0으로 보여 주고, 서버가 센 값으로 맞춘다
  rooms.value = setUnread(rooms.value, roomId, 0)

  try {
    const { unreadCount } = await markChatRead(roomId, messageId)
    // 그사이 더 뒤까지 읽었으면 이 응답은 오래된 값이다
    if (readSent.get(roomId) === messageId) {
      rooms.value = setUnread(rooms.value, roomId, unreadCount)
    }
  } catch {
    // 읽음 기록은 실패해도 채팅에 지장이 없다. 다음 메시지 때 다시 보낸다
    if (readSent.get(roomId) === messageId) {
      readSent.delete(roomId)
      refreshUnread()
    }
  }
}

// 먼저 0으로 바꿔 둔 배지를 서버 값으로 되돌린다. 이것도 실패하면 다음 목록 조회 때 맞춰진다
async function refreshUnread() {
  try {
    const fresh = await fetchChatRooms()
    // 그사이 다시 읽음 요청을 보낸 방은 그 응답이 더 새 값이다
    rooms.value = mergeUnread(
      rooms.value,
      fresh.filter((room) => !readSent.has(room.id)),
    )
  } catch {
    // 알릴 것 없음
  }
}

onMounted(load)
onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <div class="chat" :class="{ 'has-room': showsRoom }">
    <aside class="side">
      <h1>채팅</h1>
      <div v-if="error" class="notice" role="alert">
        <p>{{ error.message }}</p>
        <Button label="다시 시도" size="small" @click="load" />
      </div>
      <p v-else-if="isLoading" class="notice">채팅방을 불러오는 중이에요.</p>
      <ChatRoomList v-else :rooms="rooms" :active-id="activeId" />
    </aside>

    <ChatRoomPanel
      v-if="activeRoom"
      :key="activeRoom.id"
      :room="activeRoom"
      class="main"
      @message="handleMessage"
      @read="handleRead"
    />
    <div v-else class="main placeholder">
      <p v-if="isLoading">채팅방을 불러오는 중이에요.</p>

      <!-- 주소로 직접 들어온 방이 내 목록에 없을 때. 모바일은 목록이 가려져 있어 돌아갈 길을 준다 -->
      <template v-else-if="activeId">
        <p>참여 중인 채팅방이 아니에요.</p>
        <RouterLink :to="{ name: 'chat' }" class="to-list">채팅방 목록으로</RouterLink>
      </template>

      <p v-else>왼쪽에서 채팅방을 골라 주세요.</p>
    </div>
  </div>
</template>

<style scoped>
.chat {
  display: grid;
  grid-template-columns: 280px minmax(0, 1fr);
  height: calc(100vh - 140px);
  min-height: 480px;
  overflow: hidden;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}

.side {
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-right: 1px solid var(--color-border);
}

h1 {
  margin: 0;
  padding: 12px 16px;
  border-bottom: 1px solid var(--color-border);
  font-size: 18px;
  line-height: 24px;
}

.notice {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  margin: 0;
  padding: 16px;
  color: var(--color-text-sub);
}

.notice p {
  margin: 0;
}

.main {
  min-height: 0;
}

.placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: var(--color-text-sub);
}

.placeholder p {
  margin: 0;
}

.to-list {
  color: var(--color-primary-strong);
  font-weight: 600;
}

@media (max-width: 767px) {
  .chat {
    grid-template-columns: minmax(0, 1fr);
    height: calc(100vh - 120px);
  }

  .side {
    border-right: 0;
  }

  .chat.has-room .side,
  .chat:not(.has-room) .main {
    display: none;
  }
}
</style>
