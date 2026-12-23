<!-- 내 채팅방 목록. 최근 메시지가 있는 방부터 보이고, 고른 방을 강조한다. 안 읽은 수는 배지로. -->
<script setup>
import { RouterLink } from 'vue-router'

import { lastMessagePreview, roomInitial, unreadLabel } from '@/utils/chat'
import { formatRelative } from '@/utils/date'

defineProps({
  rooms: { type: Array, required: true },
  activeId: { type: Number, default: null },
})
</script>

<template>
  <nav class="rooms" aria-label="채팅방 목록">
    <p v-if="!rooms.length" class="empty">참여 중인 채팅방이 없어요. 전체에서 찾아보세요.</p>

    <ul v-else>
      <li v-for="room in rooms" :key="room.id">
        <RouterLink
          :to="{ name: 'chat', params: { roomId: room.id } }"
          class="room"
          :class="{ active: room.id === activeId }"
          :aria-current="room.id === activeId ? 'page' : undefined"
        >
          <span class="icon" aria-hidden="true">{{ roomInitial(room) }}</span>
          <span class="text">
            <span class="name">{{ room.name }}</span>
            <span class="preview">{{ lastMessagePreview(room) }}</span>
          </span>
          <span class="meta">
            <span v-if="room.lastMessageAt" class="time">
              {{ formatRelative(room.lastMessageAt) }}
            </span>
            <!-- 보고 있는 방은 읽음 요청이 오가는 중에도 배지를 띄우지 않는다 -->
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
  padding: 4px 8px 8px;
  overflow-y: auto;
}

ul {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.empty {
  margin: 0;
  padding: 12px 8px;
  color: var(--color-text-sub);
}

.room {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px;
  border-radius: var(--radius-control);
  color: inherit;
  text-decoration: none;
}

.room:hover {
  background: color-mix(in srgb, var(--color-surface-green) 35%, transparent);
}

.room.active {
  background: var(--color-surface-green);
}

.room:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: -2px;
}

.icon {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border-radius: var(--radius-control);
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-size: 14px;
  font-weight: 600;
}

.text {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}

.name,
.preview {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.name {
  font-size: 14px;
  font-weight: 600;
  line-height: 20px;
}

.preview {
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

.meta {
  display: flex;
  flex: none;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
}

.time {
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

.unread {
  min-width: 18px;
  padding: 0 5px;
  border-radius: var(--radius-pill);
  background: var(--color-primary-strong);
  color: var(--color-card);
  font-size: 12px;
  font-weight: 600;
  line-height: 18px;
  text-align: center;
}
</style>
