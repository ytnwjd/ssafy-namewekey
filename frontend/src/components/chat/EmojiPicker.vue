<!--
  이모지 전체 선택 창. 그림은 기기의 이모지 글꼴로 그려서 Mac · Windows · 휴대폰마다 그 기기의 모양으로 보인다.
  기기가 그리지 못하는 새 이모지는 라이브러리가 목록에서 뺀다.
-->
<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'

import i18n from '@/utils/emojiPickerKo'

const emit = defineEmits(['select'])

const holder = ref(null)
const message = ref('불러오는 중이에요.')
let isUnmounted = false

onMounted(async () => {
  try {
    // 처음 열 때만 받는다. 이모지 자료도 외부 CDN이 아니라 우리 서버에서 준다
    const [{ default: Picker }, { default: dataSource }] = await Promise.all([
      import('emoji-picker-element/picker'),
      import('emoji-picker-element-data/ko/cldr/data.json?url'),
    ])

    if (isUnmounted) {
      return
    }

    const picker = new Picker({ dataSource, locale: 'ko', i18n })
    // 화면이 밝은 색뿐이라 기기가 어두운 모드여도 밝게 둔다
    picker.className = 'light'
    picker.addEventListener('emoji-click', ({ detail }) => emit('select', detail.unicode))
    holder.value.append(picker)
    message.value = ''
  } catch {
    message.value = '이모티콘을 불러오지 못했어요. 창을 닫고 다시 열어 주세요.'
  }
})

onBeforeUnmount(() => {
  isUnmounted = true
})
</script>

<template>
  <div class="picker">
    <p v-if="message" role="status">{{ message }}</p>
    <div ref="holder" class="holder" />
  </div>
</template>

<style scoped>
/* 불러오기 전후의 크기가 같아야 선택 창의 자리가 흔들리지 않는다 */
.picker {
  width: min(320px, calc(100vw - 64px));
  height: 320px;
}

.holder {
  height: 100%;
}

p {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 14px;
  line-height: 20px;
}

.holder :deep(emoji-picker) {
  --background: var(--color-card);
  --border-size: 0;
  --border-color: var(--color-border);
  --button-hover-background: var(--color-surface-green);
  --button-active-background: var(--color-surface-green);
  --category-font-color: var(--color-text-sub);
  --category-font-size: 12px;
  --indicator-color: var(--color-primary-strong);
  --input-border-color: var(--color-border);
  --input-border-radius: var(--radius-control);
  --input-font-size: 14px;
  --input-padding: 6px 10px;
  --outline-color: var(--color-primary-strong);
  --emoji-padding: 6px;

  width: 100%;
  height: 100%;
}
</style>
