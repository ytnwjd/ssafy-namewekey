<!-- 채팅. 왼쪽 내 채팅방 목록, 오른쪽 고른 방. 모바일은 목록과 방을 한 화면씩 보여 준다. -->
<script setup>
import Button from 'primevue/button'
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import { fetchChatRooms } from '@/api/chat'
import ChatRoomList from '@/components/chat/ChatRoomList.vue'
import ChatRoomPanel from '@/components/chat/ChatRoomPanel.vue'
import { bumpRoom } from '@/utils/chat'

const route = useRoute()

const rooms = ref([])
const isLoading = ref(true)
const error = ref(null)

const activeId = computed(() => (route.params.roomId ? Number(route.params.roomId) : null))
const activeRoom = computed(() => rooms.value.find((room) => room.id === activeId.value) ?? null)

async function load() {
  isLoading.value = true
  error.value = null

  try {
    rooms.value = await fetchChatRooms()
  } catch (failure) {
    error.value = failure
  } finally {
    isLoading.value = false
  }
}

function handleMessage(message) {
  rooms.value = bumpRoom(rooms.value, message)
}

onMounted(load)
</script>

<template>
  <div class="chat" :class="{ 'has-room': activeId }">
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
    />
    <div v-else class="main placeholder">
      <p v-if="activeId && !isLoading">참여 중인 채팅방이 아니에요.</p>
      <p v-else-if="!isLoading">왼쪽에서 채팅방을 골라 주세요.</p>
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
  align-items: center;
  justify-content: center;
  color: var(--color-text-sub);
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
