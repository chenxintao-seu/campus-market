<script setup>
import { computed, ref, watch } from 'vue'
import { getAgentErrorMessage, saveAnswerFeedback } from '../api/agent'

const FEEDBACK_CATEGORIES = ['答非所问', '引用不对', '商品不匹配', '编造信息', '太慢', '其他']
const PHONE_HINT = '这条回答有帮助吗？'

const props = defineProps({
  conversationId: { type: String, required: true },
  messageId: { type: String, default: '' },
  feedback: { type: Object, default: null },
  loading: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(['saved'])

const open = ref(false)
const draftCategory = ref('')
const draftNote = ref('')
const submitting = ref(false)
const submitError = ref('')
const retryPayload = ref(null)
let requestEpoch = 0

const busy = computed(
  () => submitting.value || props.loading || props.disabled || !props.messageId,
)
const summary = computed(() => {
  if (!props.feedback) return ''
  if (props.feedback.rating === 'up') return '已反馈：有帮助'
  const category = props.feedback.category ? '（' + props.feedback.category + '）' : ''
  return '已反馈：没帮助' + category
})

function resetState() {
  requestEpoch += 1
  open.value = false
  draftCategory.value = ''
  draftNote.value = ''
  submitting.value = false
  submitError.value = ''
  retryPayload.value = null
}

watch(() => [props.conversationId, props.messageId], resetState)

function fillFromFeedback() {
  draftCategory.value = props.feedback?.category || ''
  draftNote.value = props.feedback?.note || ''
}

function openDislikeForm() {
  if (busy.value) return
  if (open.value) {
    open.value = false
    return
  }
  submitError.value = ''
  retryPayload.value = null
  fillFromFeedback()
  open.value = true
}

function closeForm() {
  if (submitting.value) return
  open.value = false
  submitError.value = ''
  retryPayload.value = null
}

async function savePayload(payload) {
  if (busy.value) return
  const epoch = requestEpoch
  submitting.value = true
  submitError.value = ''
  retryPayload.value = payload
  try {
    const saved = await saveAnswerFeedback(props.conversationId, props.messageId, payload)
    if (epoch !== requestEpoch) return
    retryPayload.value = null
    if (saved?.rating === 'down') {
      draftCategory.value = saved.category || ''
      draftNote.value = saved.note || ''
      open.value = false
    } else {
      open.value = false
    }
    emit('saved', saved)
  } catch (error) {
    if (epoch !== requestEpoch) return
    submitError.value = getAgentErrorMessage(error, '反馈提交失败，请稍后重试。')
  } finally {
    if (epoch === requestEpoch) submitting.value = false
  }
}

function submitUp() {
  if (busy.value) return
  open.value = false
  submitError.value = ''
  void savePayload({ rating: 'up' })
}

function submitDown() {
  if (busy.value) return
  const category = draftCategory.value || ''
  if (!FEEDBACK_CATEGORIES.includes(category)) {
    submitError.value = '请选择一个错误分类。'
    return
  }
  const note = draftNote.value.trim()
  if (note.length > 500) {
    submitError.value = '备注最多 500 个字符。'
    return
  }
  const payload = { rating: 'down', category }
  if (note) payload.note = note
  retryPayload.value = payload
  void savePayload(payload)
}

function retrySubmit() {
  if (!retryPayload.value || submitting.value) return
  void savePayload(retryPayload.value)
}

function modifySaved() {
  if (props.feedback?.rating === 'down') {
    fillFromFeedback()
    open.value = true
    submitError.value = ''
    retryPayload.value = null
  }
}
</script>

<template>
  <div class="assistant-feedback" :aria-label="PHONE_HINT">
    <span class="assistant-feedback-question">{{ PHONE_HINT }}</span>
    <span v-if="loading" class="assistant-feedback-loading" role="status">反馈状态加载中…</span>
    <template v-else>
      <button
        type="button"
        class="assistant-feedback-button"
        :class="{ 'is-selected': feedback?.rating === 'up' }"
        :aria-label="'有帮助'"
        :aria-pressed="feedback?.rating === 'up' ? 'true' : 'false'"
        :disabled="busy"
        @click="submitUp"
      >👍 有帮助</button>
      <button
        type="button"
        class="assistant-feedback-button"
        :class="{ 'is-selected': feedback?.rating === 'down' }"
        :aria-label="'没帮助'"
        :aria-pressed="feedback?.rating === 'down' ? 'true' : 'false'"
        :disabled="busy"
        @click="openDislikeForm"
      >👎 没帮助</button>
      <span v-if="submitting" class="assistant-feedback-status" role="status">提交中…</span>
      <span v-else-if="feedback" class="assistant-feedback-status" role="status">{{ summary }}</span>
      <button
        v-if="feedback?.rating === 'down' && !open"
        type="button"
        class="assistant-feedback-link"
        aria-label="查看反馈"
        :disabled="busy"
        @click="modifySaved"
      >查看反馈</button>
      <p v-if="feedback?.rating === 'down' && feedback.note && !open" class="assistant-feedback-note">
        备注：{{ feedback.note }}
      </p>
    </template>

    <section v-if="open" class="assistant-feedback-form" role="group" aria-label="反馈详情">
      <fieldset :disabled="submitting">
        <legend>哪里不满意？（必选）</legend>
        <div class="assistant-feedback-categories">
          <label v-for="category in FEEDBACK_CATEGORIES" :key="category" class="assistant-feedback-category">
            <input v-model="draftCategory" type="radio" name="feedback-category" :value="category">
            <span>{{ category }}</span>
          </label>
        </div>
      </fieldset>
      <label class="assistant-feedback-note-label" for="assistant-feedback-note">补充说明（可选）</label>
      <textarea
        id="assistant-feedback-note"
        v-model="draftNote"
        class="assistant-feedback-textarea"
        maxlength="500"
        rows="3"
        :disabled="submitting"
        placeholder="例如：引用的小节与本轮来源不一致"
        aria-label="反馈备注"
      ></textarea>
      <div class="assistant-feedback-form-foot">
        <span class="assistant-feedback-count">{{ draftNote.length }}/500</span>
        <button
          type="button"
          class="assistant-feedback-button assistant-feedback-submit"
          :disabled="busy"
          :aria-label="'提交反馈'"
          @click="submitDown"
        >{{ submitting ? '提交中…' : '提交反馈' }}</button>
        <button type="button" class="assistant-feedback-link" :disabled="submitting" @click="closeForm">取消</button>
      </div>
    </section>

    <p v-if="submitError" class="assistant-feedback-error" role="alert">
      <span>{{ submitError }}</span>
      <button
        v-if="retryPayload"
        type="button"
        class="assistant-feedback-link"
        :disabled="submitting"
        @click="retrySubmit"
      >重试</button>
    </p>
  </div>
</template>

<style scoped>
.assistant-feedback {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed #ebeef5;
  color: #606266;
  font-size: 12px;
}
.assistant-feedback-question { color: #909399; }
.assistant-feedback-button,
.assistant-feedback-link {
  padding: 2px 8px;
  border: 1px solid #dcdfe6;
  border-radius: 6px;
  background: #fff;
  color: #606266;
  font-size: 12px;
  line-height: 1.8;
  cursor: pointer;
}
.assistant-feedback-button:hover:not(:disabled),
.assistant-feedback-link:hover:not(:disabled) { border-color: #409eff; color: #409eff; }
.assistant-feedback-button.is-selected { border-color: #409eff; background: #ecf5ff; color: #409eff; }
.assistant-feedback-button:disabled,
.assistant-feedback-link:disabled { cursor: not-allowed; opacity: 0.55; }
.assistant-feedback-link { border: 1px solid transparent; background: transparent; padding: 2px 4px; color: #409eff; }
.assistant-feedback-status { color: #67c23a; }
.assistant-feedback-loading { color: #909399; }
.assistant-feedback-note { flex-basis: 100%; margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; color: #606266; }
.assistant-feedback-form { flex-basis: 100%; padding: 8px; border: 1px solid #e4e7ed; border-radius: 6px; background: #fafafa; }
.assistant-feedback-form fieldset { border: 0; padding: 0; margin: 0 0 6px; min-width: 0; }
.assistant-feedback-form legend { padding: 0; margin-bottom: 5px; color: #606266; }
.assistant-feedback-categories { display: flex; flex-wrap: wrap; gap: 4px 12px; }
.assistant-feedback-category { display: inline-flex; align-items: center; gap: 3px; cursor: pointer; }
.assistant-feedback-note-label { display: block; margin-bottom: 3px; }
.assistant-feedback-textarea { box-sizing: border-box; width: 100%; padding: 5px 6px; border: 1px solid #dcdfe6; border-radius: 4px; font: inherit; resize: vertical; }
.assistant-feedback-form-foot { display: flex; align-items: center; gap: 8px; margin-top: 5px; }
.assistant-feedback-count { margin-right: auto; color: #909399; }
.assistant-feedback-submit { border-color: #409eff; color: #409eff; }
.assistant-feedback-error { flex-basis: 100%; margin: 0; color: #f56c6c; }
</style>
