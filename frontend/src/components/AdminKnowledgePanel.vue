<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getBackendErrorMessage } from '../utils/error'
import {
  createKnowledgeDocument,
  getKnowledgeDocument,
  getKnowledgeRebuild,
  getKnowledgeState,
  startKnowledgeRebuild,
  updateKnowledgeDocument,
} from '../api/adminKnowledge'

const MAX_BYTES = 262144
const STATUS_META = {
  pending: { label: '排队中', type: 'info' },
  validating: { label: '校验文档中', type: 'info' },
  embedding: { label: '生成向量中', type: 'warning' },
  swapping: { label: '切换索引中', type: 'warning' },
  done: { label: '重建完成', type: 'success' },
  failed: { label: '重建失败', type: 'error' },
}
const ACTIVE_STATUSES = ['pending', 'validating', 'embedding', 'swapping']

const state = ref({
  documents: [],
  doc_count: 0,
  pending_count: 0,
  active_task_id: null,
  latest_task: null,
  index: {},
})
const loading = ref(false)
const startingRebuild = ref(false)
const stateError = ref('')
const pollError = ref('')
let alive = true
let pollTimer = null

const documents = computed(() => Array.isArray(state.value?.documents) ? state.value.documents : [])
const latestTask = computed(() => state.value?.latest_task || null)
const activeTask = computed(() => {
  const task = latestTask.value
  return task && ACTIVE_STATUSES.includes(task.status) ? task : null
})
const canRebuild = computed(
  () => !loading.value && !startingRebuild.value && !activeTask.value && documents.value.length > 0,
)
const indexSummary = computed(() => {
  const index = state.value?.index || {}
  if (!index.last_task_id) return '尚未通过管理端重建；当前仍使用原始 Chroma 索引。'
  return '已上线：' + index.doc_count + ' 篇文档，' + index.chunk_count + ' 个块；最近成功重建 ' + displayTime(index.built_at)
})
const taskPercent = computed(() => {
  const task = latestTask.value
  if (!task) return 0
  if (task.status === 'done') return 100
  if (task.status === 'embedding' && task.progress_total > 0) {
    return Math.min(100, Math.round((task.progress_current / task.progress_total) * 100))
  }
  if (task.status === 'pending') return 3
  if (task.status === 'validating') return 10
  if (task.status === 'swapping') return 95
  return 0
})

const editorVisible = ref(false)
const editorMode = ref('create')
const editorDocId = ref('')
const editorFilename = ref('')
const editorContent = ref('')
const editorLoading = ref(false)
const editorSaving = ref(false)
const editorError = ref('')
const fileInput = ref(null)

function displayTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function todayString() {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return now.getFullYear() + '-' + month + '-' + day
}

function createTemplate() {
  const suffix = String(Date.now()).slice(-6)
  return [
    '---',
    'doc_id: "kb-new-' + suffix + '"',
    'title: "新知识文档"',
    'source: "CampusTrade 项目自拟演示知识库（非官方）"',
    'category: "平台规则"',
    'updated_at: "' + todayString() + '"',
    'demo_only: true',
    '---',
    '',
    '# 新知识文档',
    '',
    '## 小节名',
    '- 写一条可被检索和引用的演示内容。',
  ].join('\n')
}

function clearPolling() {
  if (pollTimer !== null) {
    clearTimeout(pollTimer)
    pollTimer = null
  }
}

function schedulePoll(taskId, delay = 700) {
  clearPolling()
  if (!alive) return
  pollTimer = setTimeout(() => { void pollTask(taskId) }, delay)
}

async function pollTask(taskId) {
  pollTimer = null
  if (!alive || state.value.active_task_id !== taskId) return
  try {
    const task = await getKnowledgeRebuild(taskId)
    if (!alive || state.value.active_task_id !== taskId) return
    pollError.value = ''
    state.value = { ...state.value, latest_task: task }
    if (ACTIVE_STATUSES.includes(task.status)) {
      schedulePoll(taskId)
      return
    }
    state.value = { ...state.value, active_task_id: null }
    if (task.status === 'done') ElMessage.success('知识库重建完成，新索引已生效')
    else ElMessage.error('知识库重建失败，旧索引仍在使用')
    await loadState(false)
  } catch (error) {
    if (!alive || state.value.active_task_id !== taskId) return
    if (error.response?.status === 401) return
    pollError.value = getBackendErrorMessage(error, '查询重建进度失败，将自动重试')
    schedulePoll(taskId, 1800)
  }
}

async function loadState(showLoading = true) {
  if (showLoading) loading.value = true
  stateError.value = ''
  try {
    const payload = await getKnowledgeState()
    if (!alive) return
    state.value = payload
    pollError.value = ''
    if (payload.active_task_id) schedulePoll(payload.active_task_id, 250)
    else clearPolling()
  } catch (error) {
    if (!alive) return
    if (error.response?.status === 401) return
    stateError.value = getBackendErrorMessage(error, '加载知识库状态失败，请稍后重试')
  } finally {
    if (alive && showLoading) loading.value = false
  }
}

async function handleStartRebuild() {
  if (!canRebuild.value) return
  try {
    await ElMessageBox.confirm(
      '将用当前暂存的全部文档重建知识索引。重建期间继续使用旧索引，失败也不会清空旧库。',
      '重建知识库索引',
      { type: 'warning', confirmButtonText: '开始重建', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  startingRebuild.value = true
  try {
    const task = await startKnowledgeRebuild()
    if (!alive) return
    state.value = { ...state.value, active_task_id: task.task_id, latest_task: task }
    pollError.value = ''
    ElMessage.success('已开始重建知识库索引')
    schedulePoll(task.task_id, 250)
  } catch (error) {
    ElMessage.error(getBackendErrorMessage(error, '开始重建失败，请稍后重试'))
  } finally {
    startingRebuild.value = false
  }
}

function resetEditor() {
  editorLoading.value = false
  editorSaving.value = false
  editorError.value = ''
  if (fileInput.value) fileInput.value.value = ''
}

function openCreate() {
  resetEditor()
  editorMode.value = 'create'
  editorDocId.value = ''
  editorFilename.value = ''
  editorContent.value = createTemplate()
  editorVisible.value = true
}

async function openEdit(row) {
  resetEditor()
  editorMode.value = 'edit'
  editorDocId.value = row.doc_id
  editorFilename.value = row.filename
  editorContent.value = ''
  editorVisible.value = true
  editorLoading.value = true
  try {
    const document = await getKnowledgeDocument(row.doc_id)
    if (!alive) return
    editorContent.value = document.content || ''
    editorFilename.value = document.filename || row.filename
  } catch (error) {
    if (!alive) return
    editorError.value = getBackendErrorMessage(error, '加载文档全文失败，请稍后重试')
  } finally {
    if (alive) editorLoading.value = false
  }
}

function chooseFile() {
  fileInput.value?.click()
}

async function handleFileChange(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  if (!file.name.toLowerCase().endsWith('.md')) {
    editorError.value = '只能选择 .md 文件'
    return
  }
  if (file.size > MAX_BYTES) {
    editorError.value = '单篇 Markdown 不能超过 256 KiB'
    return
  }
  editorLoading.value = true
  editorError.value = ''
  try {
    const text = await file.text()
    if (!alive) return
    editorContent.value = text
    if (editorMode.value === 'create') editorFilename.value = file.name
  } catch {
    editorError.value = '读取文件失败，请确认文件是 UTF-8 文本'
  } finally {
    editorLoading.value = false
  }
}

async function saveEditor() {
  if (editorSaving.value || editorLoading.value) return
  editorError.value = ''
  if (editorMode.value === 'create' && !editorFilename.value.trim()) {
    editorError.value = '请填写 .md 文件名，或选择一个 Markdown 文件'
    return
  }
  if (!editorContent.value.trim()) {
    editorError.value = '文档内容不能为空'
    return
  }
  editorSaving.value = true
  try {
    if (editorMode.value === 'create') {
      await createKnowledgeDocument(editorFilename.value.trim(), editorContent.value)
      ElMessage.success('文档已保存到暂存区，点击“重建索引”后才会生效')
    } else {
      await updateKnowledgeDocument(editorDocId.value, editorContent.value)
      ElMessage.success('修改已保存到暂存区，需要重建索引后才会生效')
    }
    editorVisible.value = false
    await loadState(false)
  } catch (error) {
    editorError.value = getBackendErrorMessage(error, '保存文档失败，请检查 Markdown 是否符合约定')
  } finally {
    editorSaving.value = false
  }
}

onMounted(() => { void loadState() })
onBeforeUnmount(() => {
  alive = false
  clearPolling()
})
</script>

<template>
  <section class="knowledge-panel" aria-label="知识库管理">
    <div class="knowledge-toolbar">
      <div>
        <h2 class="knowledge-heading">知识库文档</h2>
        <p class="knowledge-hint">
          文件先保存到暂存区，不会立刻影响回答；点击“重建索引”并成功后，新的检索来源才会生效。
          文档必须有 frontmatter 的 doc_id、title、source、category、updated_at、demo_only，正文至少有一个非空 ## 小节。
        </p>
      </div>
      <div class="knowledge-actions">
        <el-button :loading="loading" :disabled="editorSaving" @click="loadState()">刷新</el-button>
        <el-button type="primary" plain :disabled="Boolean(activeTask) || editorSaving" @click="openCreate">上传 Markdown</el-button>
        <el-button type="primary" :loading="startingRebuild" :disabled="!canRebuild" @click="handleStartRebuild">
          重建索引
        </el-button>
      </div>
    </div>

    <div class="knowledge-summary">
      <span>共 {{ state.doc_count }} 篇文档</span>
      <span :class="{ 'knowledge-pending-count': state.pending_count > 0 }">
        待重建 {{ state.pending_count }} 篇
      </span>
      <span>{{ indexSummary }}</span>
    </div>

    <el-alert
      v-if="stateError"
      :title="stateError"
      type="error"
      :closable="false"
      show-icon
      class="knowledge-state-error"
    >
      <template #default>
        <el-button link type="primary" @click="loadState()">重新加载</el-button>
      </template>
    </el-alert>

    <section
      v-if="latestTask"
      class="knowledge-task"
      :class="'knowledge-task--' + latestTask.status"
      aria-label="重建任务状态"
      role="status"
    >
      <div class="knowledge-task-head">
        <strong>重建任务</strong>
        <el-tag size="small" :type="STATUS_META[latestTask.status]?.type || 'info'">
          {{ STATUS_META[latestTask.status]?.label || latestTask.status }}
        </el-tag>
        <span class="knowledge-task-id">#{{ latestTask.task_id }}</span>
      </div>
      <p class="knowledge-task-message">{{ latestTask.message || '等待任务状态…' }}</p>
      <el-progress :percentage="taskPercent" :status="latestTask.status === 'failed' ? 'exception' : (latestTask.status === 'done' ? 'success' : undefined)" />
      <p v-if="latestTask.status === 'embedding'" class="knowledge-task-progress">
        向量进度：{{ latestTask.progress_current }} / {{ latestTask.progress_total }}
      </p>
      <p v-if="latestTask.error" class="knowledge-task-error">失败原因：{{ latestTask.error }}（旧索引仍在使用）</p>
      <p v-if="pollError" class="knowledge-task-error">{{ pollError }}</p>
    </section>

    <div v-loading="loading" class="knowledge-table-wrap">
      <el-empty v-if="!loading && !stateError && documents.length === 0" description="暂无知识库文档" />
      <el-table v-else :data="documents" row-key="doc_id" style="width: 100%">
        <el-table-column label="文档" min-width="240">
          <template #default="{ row }">
            <div class="knowledge-title">{{ row.title || row.doc_id }}</div>
            <div class="knowledge-id">{{ row.doc_id }} · {{ row.filename }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="category" label="分类" width="120" />
        <el-table-column label="状态" width="105">
          <template #default="{ row }">
            <el-tag size="small" :type="row.pending ? 'warning' : 'success'">
              {{ row.pending ? '待重建' : '已上线' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="文档更新时间" width="150">
          <template #default="{ row }">{{ row.document_updated_at || '—' }}</template>
        </el-table-column>
        <el-table-column label="保存时间" width="185">
          <template #default="{ row }">{{ displayTime(row.saved_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="130">
          <template #default="{ row }">
            <el-button link type="primary" :disabled="Boolean(activeTask) || editorSaving" @click="openEdit(row)">
              编辑 Markdown
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog
      v-model="editorVisible"
      :title="editorMode === 'create' ? '上传 Markdown' : '编辑 Markdown · ' + editorDocId"
      width="min(920px, 94vw)"
      :close-on-click-modal="false"
      :close-on-press-escape="!editorSaving"
      :show-close="!editorSaving"
    >
      <p class="knowledge-dialog-hint">
        单篇不超过 256 KiB；文件名必须安全并以 .md 结尾。保存后进入暂存区，必须重建成功才会被助手检索。
      </p>
      <div class="knowledge-editor-fields">
        <label class="knowledge-field">
          <span>文件名</span>
          <el-input
            v-model="editorFilename"
            placeholder="例如 13-new-topic.md"
            maxlength="100"
            :disabled="editorMode === 'edit' || editorLoading || editorSaving"
          />
        </label>
        <input
          ref="fileInput"
          type="file"
          accept=".md,text/markdown"
          class="knowledge-file-input"
          aria-label="选择 Markdown 文件"
          @change="handleFileChange"
        >
        <el-button :disabled="editorLoading || editorSaving" @click="chooseFile">选择 Markdown 文件</el-button>
      </div>
      <p v-if="editorMode === 'create'" class="knowledge-dialog-hint">也可以直接修改模板，或选择本地 .md 文件填入内容与文件名。</p>
      <div v-if="editorLoading" class="knowledge-editor-loading" role="status">正在加载…</div>
      <textarea
        v-model="editorContent"
        class="knowledge-editor"
        rows="20"
        spellcheck="false"
        aria-label="Markdown 内容"
        placeholder="---&#10;doc_id: ...&#10;---&#10;# 标题&#10;## 小节"
        :disabled="editorLoading || editorSaving"
      ></textarea>
      <p v-if="editorError" class="knowledge-editor-error" role="alert">{{ editorError }}</p>
      <template #footer>
        <el-button :disabled="editorSaving" @click="editorVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="editorSaving"
          :disabled="editorLoading"
          @click="saveEditor"
        >保存到暂存区</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.knowledge-panel { display: flex; flex-direction: column; gap: 12px; }
.knowledge-toolbar { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 12px; }
.knowledge-heading { margin: 0 0 6px; font-size: 18px; }
.knowledge-hint { margin: 0; max-width: 700px; color: #909399; font-size: 12px; line-height: 1.7; }
.knowledge-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.knowledge-summary { display: flex; flex-wrap: wrap; gap: 8px 18px; padding: 9px 12px; border-radius: 6px; background: #f5f7fa; color: #606266; font-size: 13px; }
.knowledge-pending-count { color: #e6a23c; font-weight: 600; }
.knowledge-task { display: flex; flex-direction: column; gap: 6px; padding: 11px 12px; border: 1px solid #e4e7ed; border-radius: 6px; background: #fafafa; font-size: 13px; }
.knowledge-task--failed { border-color: #fbc4c4; background: #fef0f0; }
.knowledge-task--done { border-color: #c2e7b0; background: #f0f9eb; }
.knowledge-task-head { display: flex; align-items: center; gap: 8px; }
.knowledge-task-id { color: #909399; font-size: 12px; }
.knowledge-task-message { margin: 0; color: #606266; }
.knowledge-task-progress { margin: 0; color: #909399; }
.knowledge-task-error { margin: 0; color: #f56c6c; white-space: pre-wrap; overflow-wrap: anywhere; }
.knowledge-state-error { margin: 0; }
.knowledge-table-wrap { min-height: 160px; overflow-x: auto; }
.knowledge-title { font-weight: 600; color: #303133; overflow-wrap: anywhere; }
.knowledge-id { margin-top: 3px; color: #909399; font-size: 12px; overflow-wrap: anywhere; }
.knowledge-dialog-hint { margin: 0 0 10px; color: #909399; font-size: 12px; line-height: 1.6; }
.knowledge-editor-fields { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 10px; }
.knowledge-field { flex: 1 1 300px; display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: #606266; }
.knowledge-file-input { position: absolute; width: 1px; height: 1px; overflow: hidden; opacity: 0; }
.knowledge-editor { box-sizing: border-box; width: 100%; min-height: 330px; margin-top: 6px; padding: 9px 10px; border: 1px solid #dcdfe6; border-radius: 5px; font-family: Consolas, 'Courier New', monospace; font-size: 13px; line-height: 1.6; resize: vertical; tab-size: 2; }
.knowledge-editor-loading { padding: 8px 10px; color: #409eff; font-size: 13px; }
.knowledge-editor-error { margin: 8px 0 0; color: #f56c6c; font-size: 13px; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
