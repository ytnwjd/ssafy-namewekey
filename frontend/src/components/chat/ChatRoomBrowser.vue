<!-- 우리 반 채팅방 전체. 참여하지 않은 방은 참여 버튼, 참여 중인 방은 누르면 들어간다. -->
<script setup>
import Button from 'primevue/button'
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { fetchAllChatRooms, joinChatRoom } from '@/api/chat'
import { roomInitial } from '@/utils/chat'
import { roomTypeLabel } from '@/utils/chatRoomAdmin'

const emit = defineEmits(['joined'])

const rooms = ref([])
const isLoading = ref(true)
const error = ref(null)
const joiningId = ref(null)
// 참여 실패 안내. 어느 방에서 실패했는지 그 줄에 보여 준다
const joinError = ref(null)

let controller = null

async function load() {
  controller?.abort()
  controller = new AbortController()
  isLoading.value = true
  error.value = null

  try {
    rooms.value = await fetchAllChatRooms({ signal: controller.signal })
  } catch (failure) {
    if (failure.code !== 'REQUEST_CANCELED') {
      error.value = failure
    }
  } finally {
    isLoading.value = false
  }
}

async function join(room) {
  if (joiningId.value !== null) {
    return
  }

  joiningId.value = room.id
  joinError.value = null

  try {
    await joinChatRoom(room.id)
    emit('joined', room.id)
  } catch (failure) {
    joinError.value = { roomId: room.id, message: failure.message }
  } finally {
    joiningId.value = null
  }
}

onMounted(load)
onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <div class="browser">
    <div v-if="error" class="notice" role="alert">
      <p>{{ error.message }}</p>
      <Button label="다시 시도" size="small" @click="load" />
    </div>
    <p v-else-if="isLoading" class="notice">채팅방을 불러오는 중이에요.</p>
    <p v-else-if="!rooms.length" class="notice">우리 반에 열린 채팅방이 없어요.</p>

    <ul v-else>
      <li v-for="room in rooms" :key="room.id" class="room">
        <span class="icon" aria-hidden="true">{{ roomInitial(room) }}</span>
        <div class="info">
          <RouterLink
            v-if="room.isJoined"
            :to="{ name: 'chat', params: { roomId: room.id } }"
            class="name"
          >
            {{ room.name }}
          </RouterLink>
          <span v-else class="name">{{ room.name }}</span>
          <span v-if="room.description" class="description">{{ room.description }}</span>
          <span class="meta">{{ roomTypeLabel(room.roomType) }} · {{ room.memberCount }}명</span>
          <span v-if="joinError?.roomId === room.id" class="error" role="alert">
            {{ joinError.message }}
          </span>
        </div>

        <span v-if="room.isJoined" class="joined">참여 중</span>
        <Button
          v-else
          label="참여"
          size="small"
          variant="outlined"
          :aria-label="`${room.name} 참여`"
          :loading="joiningId === room.id"
          :disabled="joiningId !== null"
          @click="join(room)"
        />
      </li>
    </ul>
  </div>
</template>

<style scoped>
.browser {
  padding: 4px 8px 8px;
  overflow-y: auto;
}

ul {
  margin: 0;
  padding: 0;
  list-style: none;
}

.notice {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  margin: 0;
  padding: 12px 8px;
  color: var(--color-text-sub);
}

.notice p {
  margin: 0;
}

.room {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px;
}

.icon {
  display: flex;
  flex: none;
  align-items: center;
  align-self: flex-start;
  justify-content: center;
  width: 36px;
  height: 36px;
  border-radius: var(--radius-control);
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-size: 14px;
  font-weight: 600;
}

.info {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.name {
  overflow-wrap: anywhere;
  word-break: keep-all;
  color: inherit;
  font-size: 14px;
  font-weight: 600;
  line-height: 20px;
  text-decoration: none;
}

a.name:hover {
  color: var(--color-primary-strong);
  text-decoration: underline;
}

.description {
  overflow-wrap: anywhere;
  word-break: keep-all;
  font-size: 12px;
  line-height: 16px;
}

.meta,
.joined {
  color: var(--color-text-sub);
  font-size: 12px;
}

.joined,
.room :deep(.p-button) {
  flex: none;
}

.error {
  color: var(--color-danger);
  font-size: 12px;
}
</style>
