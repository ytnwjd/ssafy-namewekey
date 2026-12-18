<!-- 우리반 채팅방 입장 카드. 최근 대화가 있는 방 3개를 보여 주고 누르면 그 방으로 들어간다. -->
<script setup>
import { MessagesSquare } from '@lucide/vue'
import Button from 'primevue/button'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import { fetchChatRooms } from '@/api/chat'
import WidgetState from '@/components/main/WidgetState.vue'
import { useWidgetData } from '@/composables/useWidgetData'
import { lastMessagePreview } from '@/utils/chat'
import { formatRelative } from '@/utils/date'

const ROOM_LIMIT = 3

const { data, isLoading, error, reload } = useWidgetData((signal) => fetchChatRooms({ signal }))
const rooms = computed(() => (data.value ?? []).slice(0, ROOM_LIMIT))
</script>

<template>
  <section class="chat-card" aria-labelledby="main-chat-title">
    <div class="head">
      <MessagesSquare :size="20" aria-hidden="true" />
      <h2 id="main-chat-title">우리반 채팅방</h2>
    </div>

    <WidgetState
      :is-loading="isLoading"
      :error="error"
      :is-empty="!rooms.length"
      empty-text="참여한 채팅방이 없어요."
      @retry="reload"
    >
      <ul class="rooms">
        <li v-for="room in rooms" :key="room.id">
          <RouterLink :to="{ name: 'chat', params: { roomId: String(room.id) } }">
            <span class="name">{{ room.name }}</span>
            <span class="preview">{{ lastMessagePreview(room) || '아직 대화가 없어요.' }}</span>
            <time v-if="room.lastMessageAt" :datetime="room.lastMessageAt" class="time">
              {{ formatRelative(room.lastMessageAt) }}
            </time>
          </RouterLink>
        </li>
      </ul>
    </WidgetState>

    <Button as="router-link" :to="{ name: 'chat' }" label="채팅방 입장" class="enter" />
  </section>
</template>

<style scoped>
.chat-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 20px;
  border-radius: var(--radius-card);
  background: var(--color-primary-strong);
  color: #fff;
}

.head {
  display: flex;
  align-items: center;
  gap: 8px;
}

h2 {
  margin: 0;
  font-size: 18px;
  line-height: 26px;
  font-weight: 700;
}

.chat-card :deep(.state) {
  color: rgb(255 255 255 / 80%);
}

.rooms {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.rooms a {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0 8px;
  padding: 8px 10px;
  border-radius: var(--radius-control);
  background: rgb(255 255 255 / 12%);
  color: #fff;
  text-decoration: none;
}

.rooms a:hover {
  background: rgb(255 255 255 / 20%);
}

.name {
  font-size: 14px;
  line-height: 20px;
  font-weight: 700;
}

.preview {
  grid-column: 1 / -1;
  overflow: hidden;
  color: rgb(255 255 255 / 80%);
  font-size: 12px;
  line-height: 18px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.time {
  grid-row: 1;
  grid-column: 2;
  color: rgb(255 255 255 / 70%);
  font-size: 11px;
}

.enter {
  text-decoration: none;
  border-color: #fff;
  background: #fff;
  color: var(--color-primary-strong);
}
</style>
