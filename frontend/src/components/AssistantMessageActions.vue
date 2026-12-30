<script setup>
import { onBeforeUnmount, ref } from 'vue'
import { ElMessage } from 'element-plus'

const props = defineProps({
  content: { type: String, default: '' },
  messageId: { type: String, default: '' },
  canRegenerate: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(['regenerate'])
const copied = ref(false)
let copiedTimer = null

async function copyAnswer() {
  if (props.disabled || !props.content) return
  try {
    if (typeof navigator === 'undefined' || !navigator.clipboard?.writeText) {
      throw new Error('clipboard unavailable')
    }
    await navigator.clipboard.writeText(props.content)
    copied.value = true
    ElMessage.success('已复制回答')
    if (copiedTimer !== null) clearTimeout(copiedTimer)
    copiedTimer = setTimeout(() => { copied.value = false; copiedTimer = null }, 1600)
  } catch {
    ElMessage.error('复制失败，请手动选中回答文字后复制')
  }
}

onBeforeUnmount(() => {
  if (copiedTimer !== null) clearTimeout(copiedTimer)
})
</script>

<template>
  <div class="assistant-message-actions">
    <button
      type="button"
      class="assistant-message-action"
      :disabled="disabled || !content"
      :aria-label="copied ? '已复制回答' : '复制回答'"
      @click="copyAnswer"
    >{{ copied ? '已复制' : '复制回答' }}</button>
    <button
      v-if="canRegenerate"
      type="button"
      class="assistant-message-action"
      :disabled="disabled || !messageId"
      aria-label="重新生成回答"
      @click="emit('regenerate')"
    >重新生成</button>
  </div>
</template>

<style scoped>
.assistant-message-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}
.assistant-message-action {
  padding: 2px 8px;
  border: 1px solid #dcdfe6;
  border-radius: 6px;
  background: #fff;
  color: #606266;
  font-size: 12px;
  line-height: 1.8;
  cursor: pointer;
}
.assistant-message-action:hover:not(:disabled) {
  border-color: #409eff;
  color: #409eff;
}
.assistant-message-action:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}
</style>
