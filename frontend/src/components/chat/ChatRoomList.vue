<!-- 내 채팅방 목록. 최근 메시지가 있는 방부터 보이고, 고른 방을 강조한다. 안 읽은 수는 배지로. -->
<script setup>
import { RouterLink } from 'vue-router'

import { lastMessagePreview, unreadLabel } from '@/utils/chat'
import { formatRelative } from '@/utils/date'

defineProps({
  rooms: { type: Array, required: true },
  activeId: { type: Number, default: null },
})
</script>

<template>
  <nav class="rooms" aria-label="채팅방 목록">
    <p v-if="!rooms.length" class="empty">참여 중인 채팅방이 없어요.</p>

    <ul v-else>
      <li v-for="room in rooms" :key="room.id">
        <RouterLink
          :to="{ name: 'chat', params: { roomId: room.id } }"
          class="room"
          :class="{ active: room.id === activeId }"
          :aria-current="room.id === activeId ? 'page' : undefined"
        >
          <span class="top">
            <span class="name">{{ room.name }}</span>
            <span v-if="room.lastMessageAt" class="time">
              {{ formatRelative(room.lastMessageAt) }}
            </span>
          </span>
          <!-- 보고 있는 방은 읽음 요청이 오가는 중에도 배지를 띄우지 않는다 -->
          <span class="bottom">
            <span class="preview">{{ lastMessagePreview(room) }}</span>
            <span
              v-if="room.id !== activeId && unreadLabel(room.unreadCount)"
              class="unread"
              :aria-label="`안 읽은 메시지 ${room.unreadCount}개`"
            >
              {{ unreadLabel(room.unreadCount) }}
            </span>
          </span>
        </RouterLink>
      </li>
    </ul>
  </nav>
</template>

<style scoped>
.rooms {
  overflow-y: auto;
}

ul {
  margin: 0;
  padding: 0;
  list-style: none;
}

.empty {
  margin: 0;
  padding: 16px;
  color: var(--color-text-sub);
}

.room {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--color-border);
  color: inherit;
  text-decoration: none;
}

.room:hover {
  background: var(--color-bg);
}

.room.active {
  background: var(--color-surface-green);
}

.top {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}

.name {
  overflow: hidden;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.time {
  flex-shrink: 0;
  color: var(--color-text-sub);
  font-size: 12px;
}

.bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.unread {
  flex-shrink: 0;
  min-width: 20px;
  padding: 0 6px;
  border-radius: 10px;
  background: var(--color-primary-strong);
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  line-height: 20px;
  text-align: center;
}

.preview {
  overflow: hidden;
  color: var(--color-text-sub);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
