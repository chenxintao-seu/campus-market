<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { authState } from '../stores/auth'
import { assistantState, clearAssistantContext, openAssistant } from '../stores/assistant'
import {
  AGENT_CHAT_TIMEOUT_MS,
  AGENT_HISTORY_PAGE_SIZE,
  clearConversationContext,
  createConversation,
  deleteConversation,
  getAgentErrorMessage,
  getConversationContext,
  getConversationFeedback,
  getConversationMessagesPage,
  isStreamFallbackError,
  listConversations,
  renameConversation,
  saveConversationContext,
  sendChatMessage,
  sendRegenerateMessage,
  streamChatMessage,
  streamRegenerateMessage,
  supportsAgentStreaming,
} from '../api/agent'
import { useChatAttempt } from '../composables/useChatAttempt'
import { classifyAgentError } from '../utils/agentError'
import SafeMarkdown from './SafeMarkdown.vue'
import AssistantEvidence from './AssistantEvidence.vue'
import AssistantFeedback from './AssistantFeedback.vue'
import AssistantMessageActions from './AssistantMessageActions.vue'
import ReservationProposalCard from './ReservationProposalCard.vue'

const SUGGESTIONS = [
  '帮我找 500 元内的在售自行车',
  '线下见面验货要注意什么？',
  '预约之后可以取消吗？',
]
const DEFAULT_TITLE = '新会话'

const route = useRoute()
const router = useRouter()

const conversations = ref([])
const activeConversationId = ref('')
const messages = ref([])
const draft = ref('')
const loadingConversations = ref(false)
const loadingMessages = ref(false)
const loadingOlderMessages = ref(false)
const nextCursor = ref(null)
const creatingConversation = ref(false)
const deletingConversation = ref(false)
const sending = ref(false)
const streaming = ref(false)
const conversationsError = ref('')
const historyError = ref('')
const sendError = ref('')
const contextBusy = ref(false)
const contextError = ref('')
const feedbackByMessageId = ref({})
const feedbackLoading = ref(false)
const feedbackLoadError = ref('')
const { retryAttempt, beginNew, beginRegenerate, rememberFailure, getRetryAttempt, clearAttempt } = useChatAttempt()
const retryCooldownSeconds = ref(0)
let retryCooldownTimer = null

const messageListEl = ref(null)
const inputRef = ref(null)
let workspaceEpoch = 0
let messageKeySeq = 0
let activeRequestToken = 0
let activeController = null
let stopRequested = false
let requestTimedOut = false
let skipNextAutoScroll = false

const isLoading = computed(() => loadingConversations.value || loadingMessages.value)
const activeConversation = computed(
  () => conversations.value.find((item) => item.conversation_id === activeConversationId.value) || null,
)
const canSelectConversation = computed(
  () => conversations.value.length > 0
    && !isLoading.value
    && !creatingConversation.value
    && !deletingConversation.value,
)
const canManageConversations = computed(
  () => !isLoading.value && !sending.value && !creatingConversation.value && !deletingConversation.value,
)
const canType = computed(
  () => Boolean(authState.token && activeConversationId.value)
    && !isLoading.value
    && !loadingOlderMessages.value
    && !sending.value
    && !historyError.value
    && !conversationsError.value,
)
const canSend = computed(() => canType.value && Boolean(draft.value.trim()))
const composerPlaceholder = computed(() => {
  if (loadingConversations.value || loadingMessages.value) return '正在加载…'
  if (conversationsError.value) return '请先重试加载会话列表'
  if (historyError.value) return '请先重试加载历史记录'
  if (!activeConversationId.value) return '请先新建或选择一个会话'
  if (sending.value) return '正在等待回答…'
  return '问问商品或交易规则，例如：500 元内有自行车吗？'
})

const latestAssistantMessageId = computed(() => {
  for (let index = messages.value.length - 1; index >= 0; index -= 1) {
    const message = messages.value[index]
    if (message.role === 'assistant' && message.message_id) return message.message_id
  }
  return null
})
const displayedContextItem = computed(
  () => assistantState.pendingContextItem || assistantState.contextItem || null,
)
const contextTitle = computed(() => {
  const item = displayedContextItem.value
  return item ? (item.title || ('#' + item.id)) : ''
})
const contextNote = computed(() => {
  if (assistantState.pendingContextItem) {
    return contextBusy.value
      ? '正在用公开商品接口校验并保存到当前会话…'
      : '待保存到当前会话，后端会重新校验公开商品信息'
  }
  if (assistantState.contextItem?.unavailable) return '该商品不存在或已下架，请清除后重新选择'
  return '只发送商品 ID，公开资料由后端在每轮重新校验'
})

function makeLocalKey(prefix = 'local') {
  messageKeySeq += 1
  return prefix + '-' + messageKeySeq
}

function normalizeHistoryMessage(item) {
  const messageId = typeof item?.message_id === 'string' && item.message_id ? item.message_id : null
  return {
    key: messageId ? 'server:' + messageId : makeLocalKey('history'),
    message_id: messageId,
    role: item?.role === 'assistant' ? 'assistant' : 'user',
    content: typeof item?.content === 'string' ? item.content : '',
    tool_trace: Array.isArray(item?.tool_trace) ? item.tool_trace : [],
    sources: Array.isArray(item?.sources) ? item.sources : [],
    items: Array.isArray(item?.items) ? item.items : [],
    proposals: Array.isArray(item?.proposals) ? item.proposals.filter((proposal) => proposal?.actionId) : [],
    streaming: false,
    regenerating: false,
  }
}

function makeOptimisticUser(text) {
  return {
    key: makeLocalKey('user'), role: 'user', content: text, message_id: null,
    tool_trace: [], sources: [], items: [], proposals: [], streaming: false, regenerating: false,
  }
}

function makeStreamingAssistant() {
  return {
    key: makeLocalKey('assistant'), role: 'assistant', content: '', message_id: null,
    tool_trace: [], sources: [], items: [], proposals: [], streaming: true, regenerating: false,
  }
}

function applyAssistantResult(message, data) {
  message.content = typeof data?.answer === 'string' && data.answer.trim()
    ? data.answer
    : '没有收到有效回复，请重试。'
  message.tool_trace = Array.isArray(data?.tool_trace) ? data.tool_trace : []
  message.sources = Array.isArray(data?.sources) ? data.sources : []
  message.items = Array.isArray(data?.items) ? data.items : []
  message.proposals = Array.isArray(data?.proposals) ? data.proposals.filter((proposal) => proposal?.actionId) : []
  if (typeof data?.message_id === 'string' && data.message_id) message.message_id = data.message_id
  message.streaming = false
  message.regenerating = false
}

function snapshotAssistant(message) {
  return {
    content: message.content,
    tool_trace: message.tool_trace,
    sources: message.sources,
    items: message.items,
    proposals: Array.isArray(message.proposals) ? message.proposals.map((proposal) => ({ ...proposal })) : [],
    message_id: message.message_id,
  }
}

function restoreAssistant(message, snapshot) {
  message.content = snapshot.content
  message.tool_trace = snapshot.tool_trace
  message.sources = snapshot.sources
  message.items = snapshot.items
  message.proposals = Array.isArray(snapshot.proposals) ? snapshot.proposals : []
  message.message_id = snapshot.message_id
  message.streaming = false
  message.regenerating = false
}

function applyToolProgress(message, payload) {
  if (!payload || typeof payload !== 'object') return
  const callId = typeof payload.call_id === 'string' && payload.call_id ? payload.call_id : ''
  const toolName = typeof payload.tool === 'string' && payload.tool ? payload.tool : '未知工具'
  if (payload.phase === 'started') {
    const existing = message.tool_trace.find((event) => event?.call_id === callId && typeof event?.result !== 'string')
    const entry = {
      tool: toolName,
      call_id: callId || null,
      status: typeof payload.status === 'string' ? payload.status : 'running',
      args_summary: typeof payload.args_summary === 'string' ? payload.args_summary : '',
    }
    if (existing) Object.assign(existing, entry)
    else message.tool_trace.push(entry)
  } else if (payload.phase === 'finished') {
    const entry = {
      tool: toolName,
      call_id: callId || null,
      status: typeof payload.status === 'string' ? payload.status : 'unknown',
      result: typeof payload.result_summary === 'string' ? payload.result_summary : '',
    }
    const index = message.tool_trace.findIndex((event) => event?.call_id === callId && typeof event?.result === 'string')
    if (index === -1) message.tool_trace.push(entry)
    else message.tool_trace.splice(index, 1, entry)
  }
}

function applyStreamEvent(message, received) {
  if (received.event === 'delta' && typeof received.data?.delta === 'string') {
    message.content += received.data.delta
  } else if (received.event === 'tool') {
    applyToolProgress(message, received.data)
  } else if (received.event === 'evidence') {
    if (Array.isArray(received.data?.sources)) message.sources = received.data.sources
    if (Array.isArray(received.data?.items)) message.items = received.data.items
  }
}

function hasVisibleProgress(message) {
  return message.tool_trace.length > 0 || message.sources.length > 0 || message.items.length > 0
    || message.proposals.length > 0
}

function canRegenerateFor(message) {
  return Boolean(
    message
    && message.role === 'assistant'
    && message.message_id
    && message.message_id === latestAssistantMessageId.value
    && !message.proposals?.length
    && !sending.value
    && !streaming.value
    && !loadingMessages.value
    && !loadingOlderMessages.value
    && !historyError.value
  )
}

async function scrollToBottom() {
  await nextTick()
  const el = messageListEl.value
  if (el) el.scrollTop = el.scrollHeight
}

function stopRetryCooldown() {
  if (retryCooldownTimer !== null) {
    clearInterval(retryCooldownTimer)
    retryCooldownTimer = null
  }
  retryCooldownSeconds.value = 0
}

function startRetryCooldown(seconds) {
  stopRetryCooldown()
  const total = Number.isFinite(seconds) && seconds > 0 ? Math.ceil(seconds) : 0
  if (!total) return
  retryCooldownSeconds.value = total
  retryCooldownTimer = setInterval(() => {
    if (retryCooldownSeconds.value <= 1) {
      stopRetryCooldown()
      return
    }
    retryCooldownSeconds.value -= 1
  }, 1000)
}

function clearSendFailure() {
  sendError.value = ''
  clearAttempt()
  stopRetryCooldown()
}

function invalidateActiveRequest() {
  activeRequestToken += 1
  if (activeController) {
    try { activeController.abort() } catch { /* 已经结束的 controller 无影响 */ }
    activeController = null
  }
  sending.value = false
  streaming.value = false
}

function resetWorkspace() {
  workspaceEpoch += 1
  invalidateActiveRequest()
  clearAssistantContext()
  conversations.value = []
  activeConversationId.value = ''
  messages.value = []
  draft.value = ''
  nextCursor.value = null
  conversationsError.value = ''
  historyError.value = ''
  contextError.value = ''
  contextBusy.value = false
  feedbackByMessageId.value = {}
  feedbackLoading.value = false
  feedbackLoadError.value = ''
  loadingConversations.value = false
  loadingMessages.value = false
  loadingOlderMessages.value = false
  creatingConversation.value = false
  deletingConversation.value = false
  clearSendFailure()
}

function handleLauncherClick() {
  if (!authState.token) {
    ElMessage.info('请先登录，再使用交易助手')
    router.push({ name: 'login', query: { redirect: route.fullPath } })
    return
  }
  openAssistant()
}

function setContextFromServer(payload) {
  const id = Number.isInteger(payload?.context_item_id) ? payload.context_item_id : null
  if (id !== null && payload?.item && typeof payload.item === 'object') {
    assistantState.contextItem = { ...payload.item, id, unavailable: false }
  } else if (id !== null) {
    assistantState.contextItem = { id, title: '', unavailable: true }
  } else {
    assistantState.contextItem = null
  }
}

async function applyPendingContext(epoch, conversationId) {
  const pending = assistantState.pendingContextItem
  if (!pending || contextBusy.value) return
  contextBusy.value = true
  contextError.value = ''
  try {
    const payload = await saveConversationContext(conversationId, pending.id)
    if (epoch !== workspaceEpoch || conversationId !== activeConversationId.value) return
    setContextFromServer(payload)
    if (assistantState.pendingContextItem?.id === pending.id) assistantState.pendingContextItem = null
  } catch (error) {
    if (epoch !== workspaceEpoch || conversationId !== activeConversationId.value) return
    if (error.response?.status === 401) return
    if (assistantState.pendingContextItem?.id === pending.id) assistantState.pendingContextItem = null
    contextError.value = getAgentErrorMessage(error, '商品上下文保存失败，请稍后重试。')
  } finally {
    if (epoch === workspaceEpoch) contextBusy.value = false
  }
}

async function loadContextForActive(epoch = workspaceEpoch) {
  const conversationId = activeConversationId.value
  if (!conversationId) {
    assistantState.contextItem = null
    contextError.value = ''
    return
  }
  if (assistantState.pendingContextItem) {
    await applyPendingContext(epoch, conversationId)
    return
  }
  contextError.value = ''
  try {
    const payload = await getConversationContext(conversationId)
    if (epoch !== workspaceEpoch || conversationId !== activeConversationId.value) return
    setContextFromServer(payload)
  } catch (error) {
    if (epoch !== workspaceEpoch || conversationId !== activeConversationId.value) return
    if (error.response?.status === 401) return
    if (error.response?.status !== 404) {
      contextError.value = getAgentErrorMessage(error, '商品上下文加载失败，请稍后重试。')
    }
  }
}

async function loadFeedbackForActive(epoch = workspaceEpoch) {
  const conversationId = activeConversationId.value
  if (!conversationId) {
    feedbackByMessageId.value = {}
    feedbackLoading.value = false
    feedbackLoadError.value = ''
    return
  }
  feedbackLoading.value = true
  feedbackLoadError.value = ''
  try {
    const payload = await getConversationFeedback(conversationId)
    if (epoch !== workspaceEpoch || conversationId !== activeConversationId.value) return
    if (payload.conversationId !== conversationId) return
    const byMessage = {}
    for (const item of payload.items) {
      if (item && typeof item.message_id === 'string' && item.message_id) {
        byMessage[item.message_id] = {
          message_id: item.message_id,
          rating: item.rating === 'down' ? 'down' : 'up',
          category: typeof item.category === 'string' ? item.category : null,
          note: typeof item.note === 'string' ? item.note : '',
        }
      }
    }
    feedbackByMessageId.value = byMessage
  } catch (error) {
    if (epoch !== workspaceEpoch || conversationId !== activeConversationId.value) return
    if (error.response?.status === 401) return
    feedbackLoadError.value = getAgentErrorMessage(error, '反馈状态加载失败，请稍后重试。')
  } finally {
    if (epoch === workspaceEpoch && conversationId === activeConversationId.value) {
      feedbackLoading.value = false
    }
  }
}

function retryLoadFeedback() {
  if (feedbackLoading.value) return
  void loadFeedbackForActive(workspaceEpoch)
}

function handleFeedbackSaved(message, saved) {
  if (!saved || saved.message_id !== message.message_id) return
  feedbackByMessageId.value = {
    ...feedbackByMessageId.value,
    [saved.message_id]: saved,
  }
}

async function loadMessagesForActive(epoch = workspaceEpoch) {
  const conversationId = activeConversationId.value
  if (!conversationId) {
    messages.value = []
    nextCursor.value = null
    feedbackByMessageId.value = {}
    feedbackLoading.value = false
    feedbackLoadError.value = ''
    historyError.value = ''
    assistantState.contextItem = null
    contextError.value = ''
    return
  }
  loadingMessages.value = true
  historyError.value = ''
  clearSendFailure()
  messages.value = []
  nextCursor.value = null
  feedbackByMessageId.value = {}
  feedbackLoading.value = false
  feedbackLoadError.value = ''
  try {
    const page = await getConversationMessagesPage(conversationId, { limit: AGENT_HISTORY_PAGE_SIZE })
    if (epoch !== workspaceEpoch || conversationId !== activeConversationId.value) return
    messages.value = page.messages.map(normalizeHistoryMessage)
    nextCursor.value = page.nextCursor
  } catch (error) {
    if (epoch !== workspaceEpoch) return
    if (error.response?.status === 401) return
    historyError.value = getAgentErrorMessage(error, '历史记录加载失败，请稍后重试。')
  } finally {
    if (epoch === workspaceEpoch) loadingMessages.value = false
  }
  if (epoch === workspaceEpoch && conversationId === activeConversationId.value && !historyError.value) {
    await Promise.all([loadContextForActive(epoch), loadFeedbackForActive(epoch)])
  }
}

async function loadOlderMessages() {
  const epoch = workspaceEpoch
  const conversationId = activeConversationId.value
  const cursor = nextCursor.value
  if (!conversationId || !cursor || loadingMessages.value || loadingOlderMessages.value) return
  const el = messageListEl.value
  const previousHeight = el ? el.scrollHeight : 0
  const previousTop = el ? el.scrollTop : 0
  loadingOlderMessages.value = true
  try {
    const page = await getConversationMessagesPage(conversationId, { cursor, limit: AGENT_HISTORY_PAGE_SIZE })
    if (epoch !== workspaceEpoch || conversationId !== activeConversationId.value) return
    const known = new Set(messages.value.map((message) => message.message_id).filter(Boolean))
    const older = page.messages
      .filter((item) => !item.message_id || !known.has(item.message_id))
      .map(normalizeHistoryMessage)
    if (older.length) {
      skipNextAutoScroll = true
      messages.value = [...older, ...messages.value]
      await nextTick()
      if (epoch === workspaceEpoch && conversationId === activeConversationId.value && messageListEl.value) {
        messageListEl.value.scrollTop = previousTop + (messageListEl.value.scrollHeight - previousHeight)
      }
    }
    nextCursor.value = page.nextCursor
  } catch (error) {
    if (epoch !== workspaceEpoch) return
    if (error.response?.status === 401) return
    ElMessage.error(getAgentErrorMessage(error, '加载更早消息失败，请稍后重试。'))
  } finally {
    if (epoch === workspaceEpoch && conversationId === activeConversationId.value) loadingOlderMessages.value = false
  }
}

async function loadConversationsAndActive() {
  if (!authState.token || loadingConversations.value) return
  const epoch = workspaceEpoch
  loadingConversations.value = true
  conversationsError.value = ''
  try {
    const list = await listConversations()
    if (epoch !== workspaceEpoch) return
    conversations.value = list
    if (!list.some((item) => item.conversation_id === activeConversationId.value)) {
      activeConversationId.value = list[0]?.conversation_id || ''
    }
    if (activeConversationId.value) {
      await loadMessagesForActive(epoch)
    } else {
      messages.value = []
      nextCursor.value = null
      historyError.value = ''
      assistantState.contextItem = null
      contextError.value = ''
    }
  } catch (error) {
    if (epoch !== workspaceEpoch) return
    if (error.response?.status === 401) return
    conversationsError.value = getAgentErrorMessage(error, '会话列表加载失败，请稍后重试。')
  } finally {
    if (epoch === workspaceEpoch) loadingConversations.value = false
  }
}

async function handleConversationChange() {
  if (creatingConversation.value || deletingConversation.value) return
  if (sending.value || streaming.value) invalidateActiveRequest()
  draft.value = ''
  clearSendFailure()
  assistantState.contextItem = null
  contextError.value = ''
  await loadMessagesForActive()
}

async function handleNewConversation() {
  if (creatingConversation.value || loadingConversations.value || loadingMessages.value || sending.value) {
    return null
  }
  const epoch = workspaceEpoch
  creatingConversation.value = true
  clearSendFailure()
  try {
    const created = await createConversation()
    if (epoch !== workspaceEpoch) return null
    conversations.value = [
      created,
      ...conversations.value.filter((item) => item.conversation_id !== created.conversation_id),
    ]
    activeConversationId.value = created.conversation_id
    messages.value = []
    nextCursor.value = null
    feedbackByMessageId.value = {}
    feedbackLoading.value = false
    feedbackLoadError.value = ''
    historyError.value = ''
    conversationsError.value = ''
    contextError.value = ''
    assistantState.contextItem = null
    draft.value = ''
    await nextTick()
    inputRef.value?.focus?.()
    void loadContextForActive(epoch)
    return created
  } catch (error) {
    if (epoch !== workspaceEpoch || error.response?.status === 401) return null
    ElMessage.error(getAgentErrorMessage(error, '新建会话失败，请稍后重试。'))
    return null
  } finally {
    if (epoch === workspaceEpoch) creatingConversation.value = false
  }
}

async function handleDeleteConversation() {
  const conversationId = activeConversationId.value
  if (!conversationId || sending.value || deletingConversation.value) return
  const title = activeConversation.value?.title || DEFAULT_TITLE
  try {
    await ElMessageBox.confirm(
      '删除后，这个会话的聊天记录也会一起清除。',
      '删除「' + title + '」？',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }

  const epoch = workspaceEpoch
  deletingConversation.value = true
  try {
    await deleteConversation(conversationId)
    if (epoch !== workspaceEpoch) return
    conversations.value = conversations.value.filter((item) => item.conversation_id !== conversationId)
    activeConversationId.value = conversations.value[0]?.conversation_id || ''
    messages.value = []
    nextCursor.value = null
    feedbackByMessageId.value = {}
    feedbackLoading.value = false
    feedbackLoadError.value = ''
    historyError.value = ''
    contextError.value = ''
    assistantState.contextItem = null
    clearSendFailure()
    draft.value = ''
    ElMessage.success('会话已删除')
    if (activeConversationId.value) await loadMessagesForActive(epoch)
  } catch (error) {
    if (epoch !== workspaceEpoch || error.response?.status === 401) return
    ElMessage.error(getAgentErrorMessage(error, '删除会话失败，请稍后重试。'))
  } finally {
    if (epoch === workspaceEpoch) deletingConversation.value = false
  }
}

function titleFromMessage(text) {
  const compact = text.replace(/\s+/g, ' ').trim()
  const chars = Array.from(compact)
  return chars.length > 24 ? chars.slice(0, 24).join('') + '…' : compact
}

async function refreshAfterSend(conversationId, text) {
  const epoch = workspaceEpoch
  const target = conversations.value.find((item) => item.conversation_id === conversationId)
  if (target && target.title === DEFAULT_TITLE) {
    try {
      const updated = await renameConversation(conversationId, titleFromMessage(text))
      if (epoch !== workspaceEpoch) return
      const index = conversations.value.findIndex((item) => item.conversation_id === conversationId)
      if (index !== -1) conversations.value.splice(index, 1, updated)
    } catch (error) {
      if (error.response?.status === 401) return
    }
  }
  try {
    const list = await listConversations()
    if (epoch === workspaceEpoch) conversations.value = list
  } catch {
    // 列表刷新只是补充；失败时保留当前会话，不打断已经成功的回答。
  }
}

async function reconcileLatestHistory(conversationId, requestToken) {
  try {
    const page = await getConversationMessagesPage(conversationId, { limit: AGENT_HISTORY_PAGE_SIZE })
    if (requestToken !== activeRequestToken || conversationId !== activeConversationId.value) return
    if (page.messages.length > 0) {
      messages.value = page.messages.map(normalizeHistoryMessage)
      nextCursor.value = page.nextCursor
    }
  } catch (error) {
    if (error.response?.status === 401) return
  }
}

async function performAttempt(attempt) {
  if (sending.value || attempt.conversationId !== activeConversationId.value) return
  const epoch = workspaceEpoch
  const conversationId = attempt.conversationId
  const requestToken = ++activeRequestToken
  sending.value = true
  streaming.value = false
  stopRequested = false
  requestTimedOut = false
  sendError.value = ''
  stopRetryCooldown()

  let optimisticUser = null
  let assistant = null
  let regenBackup = null
  if (attempt.kind === 'regenerate') {
    assistant = messages.value.find((message) => message.role === 'assistant' && message.message_id === attempt.messageId)
    if (!assistant) {
      sending.value = false
      clearAttempt()
      sendError.value = '找不到要重新生成的回答，请刷新会话后再试。'
      return
    }
    regenBackup = snapshotAssistant(assistant)
    assistant.content = ''
    assistant.tool_trace = []
    assistant.sources = []
    assistant.items = []
    assistant.proposals = []
    assistant.streaming = true
    assistant.regenerating = true
  } else {
    optimisticUser = makeOptimisticUser(attempt.message)
    assistant = makeStreamingAssistant()
    messages.value.push(optimisticUser, assistant)
    // 从 reactive 数组重新取 proxy；直接改 push 前的原始对象不会触发 Vue 更新。
    optimisticUser = messages.value[messages.value.length - 2]
    assistant = messages.value[messages.value.length - 1]
  }

  const controller = new AbortController()
  activeController = controller
  let timeoutId = setTimeout(() => {
    if (requestToken === activeRequestToken) {
      requestTimedOut = true
      controller.abort()
    }
  }, AGENT_CHAT_TIMEOUT_MS)

  const clearStreamTimer = () => {
    if (timeoutId !== null) { clearTimeout(timeoutId); timeoutId = null }
  }
  const onEvent = (received) => {
    if (requestToken !== activeRequestToken || epoch !== workspaceEpoch || conversationId !== activeConversationId.value) return
    applyStreamEvent(assistant, received)
  }
  const revertFailedAttempt = () => {
    if (attempt.kind === 'regenerate') {
      restoreAssistant(assistant, regenBackup)
    } else {
      messages.value = messages.value.filter((message) => message.key !== optimisticUser.key && message.key !== assistant.key)
    }
    streaming.value = false
  }

  try {
    let data
    if (supportsAgentStreaming()) {
      streaming.value = true
      try {
        data = attempt.kind === 'regenerate'
          ? await streamRegenerateMessage(conversationId, attempt.messageId, attempt.itemId ?? null, attempt.requestId, { signal: controller.signal, onEvent })
          : await streamChatMessage(conversationId, attempt.message, attempt.itemId ?? null, attempt.requestId, { signal: controller.signal, onEvent })
      } catch (error) {
        if (!isStreamFallbackError(error)) throw error
        // 只在浏览器不支持或流式传输在业务事件前失败时，用同一 attempt 回退旧 JSON。
        streaming.value = false
        clearStreamTimer()
        if (attempt.kind === 'regenerate') restoreAssistant(assistant, regenBackup)
        else { assistant.content = ''; assistant.tool_trace = []; assistant.sources = []; assistant.items = []; assistant.proposals = [] }
        data = attempt.kind === 'regenerate'
          ? await sendRegenerateMessage(conversationId, attempt.messageId, attempt.itemId ?? null, attempt.requestId)
          : await sendChatMessage(conversationId, attempt.message, attempt.itemId ?? null, attempt.requestId)
      }
    } else {
      data = attempt.kind === 'regenerate'
        ? await sendRegenerateMessage(conversationId, attempt.messageId, attempt.itemId ?? null, attempt.requestId)
        : await sendChatMessage(conversationId, attempt.message, attempt.itemId ?? null, attempt.requestId)
    }
    if (requestToken !== activeRequestToken || epoch !== workspaceEpoch || conversationId !== activeConversationId.value) return
    applyAssistantResult(assistant, data)
    if (attempt.kind === 'send') {
      if (optimisticUser && typeof data?.user_message_id === 'string') optimisticUser.message_id = data.user_message_id
      if (!assistant.message_id) await reconcileLatestHistory(conversationId, requestToken)
    }
    clearAttempt()
    if (attempt.kind === 'send') void refreshAfterSend(conversationId, attempt.message)
  } catch (error) {
    if (requestToken !== activeRequestToken || epoch !== workspaceEpoch || conversationId !== activeConversationId.value) return
    if (stopRequested) {
      revertFailedAttempt()
      sendError.value = attempt.kind === 'regenerate' ? '已停止重新生成，原回答保留。' : '已停止生成，本轮未保存。'
      rememberFailure(attempt)
      return
    }
    revertFailedAttempt()
    if (error.response?.status === 401) return
    const info = requestTimedOut
      ? classifyAgentError({ code: 'ECONNABORTED' }, '等待回答超时，请稍后重试。')
      : classifyAgentError(error, '发送失败，请检查网络或服务状态后重试。')
    sendError.value = info.message
    if (info.retryable) {
      rememberFailure(attempt)
      if (info.retryAfterSeconds) startRetryCooldown(info.retryAfterSeconds)
    } else {
      clearAttempt()
      stopRetryCooldown()
    }
  } finally {
    clearStreamTimer()
    if (requestToken === activeRequestToken) {
      sending.value = false
      streaming.value = false
      if (activeController === controller) activeController = null
    }
  }
}

async function handleSend() {
  if (sending.value || !canType.value) return
  const text = draft.value.trim()
  if (!text) return
  draft.value = ''
  clearSendFailure()
  const attempt = beginNew({
    conversationId: activeConversationId.value,
    message: text,
    itemId: displayedContextItem.value?.id ?? null,
  })
  await performAttempt(attempt)
}

async function retryFailedSend() {
  const attempt = getRetryAttempt()
  if (!attempt || sending.value || retryCooldownSeconds.value > 0) return
  if (attempt.conversationId !== activeConversationId.value) {
    clearSendFailure()
    return
  }
  await performAttempt(attempt)
}

function handleRegenerate(message) {
  if (!canRegenerateFor(message)) return
  const attempt = beginRegenerate({
    conversationId: activeConversationId.value,
    messageId: message.message_id,
    itemId: displayedContextItem.value?.id ?? null,
  })
  void performAttempt(attempt)
}

function stopGeneration() {
  if (!streaming.value || !activeController) return
  stopRequested = true
  activeController.abort()
}

function updateMessageProposal(message, updated) {
  if (!Array.isArray(message?.proposals) || !updated?.actionId) return
  const index = message.proposals.findIndex((proposal) => proposal?.actionId === updated.actionId)
  if (index !== -1) message.proposals.splice(index, 1, updated)
}

async function handleClearContext() {
  if (sending.value || contextBusy.value) return
  const conversationId = activeConversationId.value
  if (!conversationId) {
    assistantState.contextItem = null
    assistantState.pendingContextItem = null
    contextError.value = ''
    clearSendFailure()
    return
  }
  contextBusy.value = true
  contextError.value = ''
  try {
    await clearConversationContext(conversationId)
    if (conversationId !== activeConversationId.value) return
    assistantState.contextItem = null
    assistantState.pendingContextItem = null
    clearSendFailure()
  } catch (error) {
    if (conversationId !== activeConversationId.value) return
    if (error.response?.status === 401) return
    contextError.value = getAgentErrorMessage(error, '清除商品上下文失败，请稍后重试。')
  } finally {
    if (conversationId === activeConversationId.value) contextBusy.value = false
  }
}

function handleComposerKeydown(event) {
  if (event.key !== 'Enter' || event.shiftKey) return
  if (event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  void handleSend()
}

function useSuggestion(text) {
  draft.value = text
  nextTick(() => inputRef.value?.focus?.())
}

watch(
  () => assistantState.open,
  (isOpen) => {
    if (!isOpen) {
      if (sending.value || streaming.value) {
        invalidateActiveRequest()
        clearSendFailure()
      }
      return
    }
    if (authState.token) void loadConversationsAndActive()
  },
)

watch(
  () => assistantState.pendingContextItem,
  (pending) => {
    if (!pending || !assistantState.open || !authState.token) return
    if (loadingConversations.value || loadingMessages.value || creatingConversation.value || deletingConversation.value) return
    if (activeConversationId.value) void applyPendingContext(workspaceEpoch, activeConversationId.value)
  },
)

watch(
  () => authState.token,
  (token) => {
    resetWorkspace()
    if (!token) {
      assistantState.open = false
    } else if (assistantState.open) {
      void loadConversationsAndActive()
    }
  },
)

watch(
  messages,
  () => {
    if (skipNextAutoScroll) { skipNextAutoScroll = false; return }
    void scrollToBottom()
  },
  { deep: true, flush: 'post' },
)
watch(sending, () => void scrollToBottom(), { flush: 'post' })

watch(draft, (value, previous) => {
  if (sending.value || value === previous) return
  if (getRetryAttempt()) clearAttempt()
})

onMounted(() => {
  if (assistantState.open && authState.token) void loadConversationsAndActive()
})

onBeforeUnmount(() => {
  workspaceEpoch += 1
  invalidateActiveRequest()
  stopRetryCooldown()
  assistantState.open = false
  clearAssistantContext()
})
</script>

<template>
  <button
    type="button"
    class="assistant-fab"
    :aria-label="authState.token ? '打开交易助手' : '登录后使用交易助手'"
    @click="handleLauncherClick"
  >
    <span class="assistant-fab__badge" aria-hidden="true">AI</span>
    <span class="assistant-fab__label">交易助手</span>
  </button>

  <el-drawer
    v-model="assistantState.open"
    title="交易助手"
    direction="rtl"
    size="min(560px, 100vw)"
    :with-header="false"
    :close-on-click-modal="!sending"
    :close-on-press-escape="!sending"
    class="assistant-drawer"
  >
    <div class="assistant-shell" :aria-busy="isLoading || sending">
      <header class="assistant-header">
        <div class="assistant-heading">
          <span class="assistant-logo" aria-hidden="true">AI</span>
          <div>
            <h2 class="assistant-title">交易助手</h2>
            <p class="assistant-subtitle">查询商品与规则 · 预约需你确认提案</p>
          </div>
        </div>
        <button
          type="button"
          class="assistant-close"
          aria-label="关闭交易助手"
          @click="assistantState.open = false"
        >✕</button>
      </header>

      <div v-if="displayedContextItem" class="assistant-context" role="status">
        <div class="assistant-context-info">
          <span class="assistant-context-label">当前咨询商品</span>
          <strong class="assistant-context-title">{{ contextTitle }}</strong>
          <span class="assistant-context-note">{{ contextNote }}</span>
        </div>
        <button
          type="button"
          class="assistant-context-clear"
          :disabled="sending || contextBusy"
          @click="handleClearContext"
        >{{ contextBusy ? '处理中…' : '清除' }}</button>
      </div>
      <p v-if="contextError" class="assistant-context-error" role="alert">{{ contextError }}</p>

      <div class="assistant-toolbar">
        <el-select
          v-model="activeConversationId"
          class="assistant-conversation-select"
          placeholder="还没有会话"
          aria-label="选择会话"
          :disabled="!canSelectConversation"
          @change="handleConversationChange"
        >
          <el-option
            v-for="conversation in conversations"
            :key="conversation.conversation_id"
            :label="conversation.title || '新会话'"
            :value="conversation.conversation_id"
          />
        </el-select>
        <el-button
          type="primary"
          plain
          :loading="creatingConversation"
          :disabled="!canManageConversations"
          @click="handleNewConversation"
        >新对话</el-button>
        <el-button
          :loading="deletingConversation"
          :disabled="!activeConversationId || !canManageConversations"
          @click="handleDeleteConversation"
        >删除</el-button>
      </div>

      <section ref="messageListEl" class="assistant-messages" aria-live="polite">
        <div v-if="isLoading" class="assistant-state" role="status">
          <span class="assistant-spinner" aria-hidden="true"></span>
          <p>{{ loadingConversations ? '正在加载会话…' : '正在加载历史消息…' }}</p>
        </div>

        <div v-else-if="conversationsError" class="assistant-state">
          <p class="assistant-state-title">会话列表加载失败</p>
          <p class="assistant-state-desc">{{ conversationsError }}</p>
          <el-button type="primary" @click="loadConversationsAndActive">重试</el-button>
        </div>

        <div v-else-if="!conversations.length" class="assistant-welcome">
          <span class="assistant-welcome-badge" aria-hidden="true">AI</span>
          <h3>欢迎使用交易助手</h3>
          <p>可以问我找商品，也可以问校园交易规则。先新建一个会话开始吧。</p>
          <el-button type="primary" @click="handleNewConversation">开始新对话</el-button>
        </div>

        <div v-else-if="historyError" class="assistant-state">
          <p class="assistant-state-title">历史记录加载失败</p>
          <p class="assistant-state-desc">{{ historyError }}</p>
          <el-button type="primary" @click="loadMessagesForActive()">重试</el-button>
        </div>

        <template v-else>
          <div v-if="!messages.length" class="assistant-welcome">
            <span class="assistant-welcome-badge" aria-hidden="true">AI</span>
            <h3>这个会话还是空的</h3>
            <p>可以问商品或规则；也可以让我为某件在售商品创建待确认预约提案，只有你点确认后才会下单。回答需要一点时间，请等加载结束。</p>
            <div class="assistant-suggestions">
              <button
                v-for="suggestion in SUGGESTIONS"
                :key="suggestion"
                type="button"
                class="assistant-suggestion"
                @click="useSuggestion(suggestion)"
              >{{ suggestion }}</button>
            </div>
          </div>

          <div v-if="nextCursor" class="assistant-load-older">
            <el-button
              size="small"
              :loading="loadingOlderMessages"
              :disabled="loadingMessages || sending"
              @click="loadOlderMessages"
            >加载更早消息</el-button>
          </div>

          <div v-if="feedbackLoadError" class="assistant-feedback-load-error" role="alert">
            <span>反馈状态加载失败：{{ feedbackLoadError }}</span>
            <button type="button" class="assistant-feedback-retry" @click="retryLoadFeedback">重试</button>
          </div>

          <div
            v-for="message in messages"
            :key="message.key"
            :class="['assistant-message', 'assistant-message--' + message.role]"
          >
            <div class="assistant-avatar" aria-hidden="true">{{ message.role === 'assistant' ? 'AI' : '我' }}</div>
            <div class="assistant-bubble">
              <div v-if="message.streaming" class="assistant-streaming-label" role="status">
                <span class="assistant-dots" aria-hidden="true"><i></i><i></i><i></i></span>
                <span>{{ message.regenerating ? '重新生成中…' : '生成中…' }}</span>
              </div>
              <SafeMarkdown v-if="message.role === 'assistant'" :content="message.content" />
              <p v-else class="assistant-user-text">{{ message.content }}</p>
              <template v-if="message.role === 'assistant'">
                <ReservationProposalCard
                  v-for="proposal in message.proposals || []"
                  :key="proposal.actionId"
                  :proposal="proposal"
                  @updated="updateMessageProposal(message, $event)"
                />
              </template>
              <AssistantEvidence
                v-if="message.role === 'assistant' && (!message.streaming || hasVisibleProgress(message))"
                :tool-trace="message.tool_trace || []"
                :sources="message.sources || []"
                :items="message.items || []"
              />
              <AssistantMessageActions
                v-if="message.role === 'assistant' && !message.streaming && message.content"
                :content="message.content"
                :message-id="message.message_id || ''"
                :can-regenerate="canRegenerateFor(message)"
                :disabled="sending || loadingMessages || loadingOlderMessages"
                @regenerate="handleRegenerate(message)"
              />
              <AssistantFeedback
                v-if="message.role === 'assistant' && !message.streaming && message.content"
                :conversation-id="activeConversationId"
                :message-id="message.message_id || ''"
                :feedback="message.message_id ? (feedbackByMessageId[message.message_id] || null) : null"
                :loading="feedbackLoading"
                :disabled="sending || loadingMessages || loadingOlderMessages || Boolean(feedbackLoadError)"
                @saved="handleFeedbackSaved(message, $event)"
              />
            </div>
          </div>
        </template>
      </section>

      <footer class="assistant-composer">
        <div v-if="sendError" class="assistant-send-error" role="alert">
          <span>{{ sendError }}</span>
          <span v-if="retryCooldownSeconds > 0" class="assistant-send-error-wait">还需等待 {{ retryCooldownSeconds }} 秒</span>
          <el-button
            v-if="retryAttempt"
            link
            type="primary"
            :disabled="sending || retryCooldownSeconds > 0"
            @click="retryFailedSend"
          >{{ retryCooldownSeconds > 0 ? '重试（' + retryCooldownSeconds + ' 秒）' : '重试' }}</el-button>
        </div>
        <el-input
          ref="inputRef"
          v-model="draft"
          type="textarea"
          :rows="2"
          :maxlength="2000"
          show-word-limit
          resize="none"
          :disabled="!canType"
          :placeholder="composerPlaceholder"
          @keydown="handleComposerKeydown"
        />
        <div class="assistant-composer-footer">
          <span>Enter 发送，Shift+Enter 换行</span>
          <div class="assistant-composer-buttons">
            <el-button v-if="streaming" type="danger" plain @click="stopGeneration">停止生成</el-button>
            <el-button v-else type="primary" :loading="sending" :disabled="!canSend" @click="handleSend">发送</el-button>
          </div>
        </div>
      </footer>
    </div>
  </el-drawer>
</template>

<style>
.assistant-fab {
  position: fixed;
  right: 24px;
  bottom: 24px;
  z-index: 1500;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 10px 18px 10px 12px;
  border: 0;
  border-radius: 999px;
  background: linear-gradient(135deg, #409eff, #337ecc);
  color: #fff;
  box-shadow: 0 10px 28px rgba(64, 158, 255, 0.35);
  font: inherit;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}

.assistant-fab:hover {
  transform: translateY(-2px);
  box-shadow: 0 14px 32px rgba(64, 158, 255, 0.42);
}

.assistant-fab:focus-visible,
.assistant-close:focus-visible,
.assistant-suggestion:focus-visible {
  outline: 3px solid rgba(64, 158, 255, 0.35);
  outline-offset: 2px;
}

.assistant-fab__badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.2);
  font-size: 11px;
  letter-spacing: 0.02em;
}

.assistant-drawer .el-drawer__body {
  padding: 0;
  overflow: hidden;
}

.assistant-shell {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  background: #f7f9fc;
  color: #303133;
}

.assistant-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 20px 12px;
  background: #fff;
  border-bottom: 1px solid #e4e7ed;
}

.assistant-heading {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.assistant-logo {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border-radius: 12px;
  background: #ecf5ff;
  color: #337ecc;
  font-size: 13px;
  font-weight: 700;
}

.assistant-title {
  margin: 0;
  font-size: 18px;
  line-height: 1.3;
}

.assistant-subtitle {
  margin: 4px 0 0;
  color: #909399;
  font-size: 12px;
}

.assistant-close {
  flex: none;
  width: 32px;
  height: 32px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: #909399;
  font-size: 17px;
  line-height: 1;
  cursor: pointer;
}

.assistant-close:hover {
  background: #f5f7fa;
  color: #303133;
}

.assistant-context {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 20px;
  border-bottom: 1px solid #d9ecff;
  background: #ecf5ff;
}

.assistant-context-info {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 3px 8px;
  min-width: 0;
}

.assistant-context-label {
  flex: none;
  color: #337ecc;
  font-size: 12px;
  font-weight: 600;
}

.assistant-context-title {
  color: #303133;
  font-size: 13px;
  overflow-wrap: anywhere;
}

.assistant-context-note {
  flex-basis: 100%;
  color: #909399;
  font-size: 11px;
  line-height: 1.4;
}

.assistant-context-clear {
  flex: none;
  padding: 4px 6px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #337ecc;
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}

.assistant-context-clear:disabled {
  color: #a0cfff;
  cursor: not-allowed;
}

.assistant-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 20px;
  background: #fff;
  border-bottom: 1px solid #e4e7ed;
}

.assistant-conversation-select {
  flex: 1;
  min-width: 0;
}

.assistant-messages {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 16px 20px 20px;
}

.assistant-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  min-height: 100%;
  padding: 24px 16px;
  color: #606266;
  text-align: center;
}

.assistant-state p {
  margin: 0;
}

.assistant-state-title {
  color: #303133;
  font-size: 15px;
  font-weight: 600;
}

.assistant-state-desc {
  max-width: 360px;
  color: #909399;
  font-size: 13px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.assistant-welcome {
  padding: 24px 4px;
  text-align: center;
}

.assistant-welcome-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border-radius: 14px;
  background: #ecf5ff;
  color: #337ecc;
  font-size: 15px;
  font-weight: 700;
}

.assistant-welcome h3 {
  margin: 12px 0 6px;
  font-size: 16px;
}

.assistant-welcome p {
  max-width: 380px;
  margin: 0 auto 14px;
  color: #606266;
  font-size: 13px;
  line-height: 1.7;
}

.assistant-suggestions {
  display: flex;
  flex-direction: column;
  gap: 8px;
  text-align: left;
}

.assistant-suggestion {
  padding: 9px 12px;
  border: 1px solid #d9ecff;
  border-radius: 10px;
  background: #f4f9ff;
  color: #337ecc;
  font: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}

.assistant-suggestion:hover {
  border-color: #409eff;
  background: #ecf5ff;
}

.assistant-message {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-bottom: 14px;
}

.assistant-message--user {
  flex-direction: row-reverse;
}

.assistant-avatar {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  font-size: 11px;
  font-weight: 700;
}

.assistant-message--assistant .assistant-avatar {
  background: #ecf5ff;
  color: #337ecc;
}

.assistant-message--assistant .assistant-bubble {
  flex: 1;
}

.assistant-message--user .assistant-avatar {
  background: #409eff;
  color: #fff;
}

.assistant-bubble {
  min-width: 0;
  max-width: calc(100% - 44px);
  padding: 10px 12px;
  border: 1px solid #e4e7ed;
  border-radius: 4px 14px 14px 14px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03);
}

.assistant-message--user .assistant-bubble {
  border-color: #409eff;
  border-radius: 14px 4px 14px 14px;
  background: #409eff;
  color: #fff;
}

.assistant-user-text {
  margin: 0;
  font-size: 14px;
  line-height: 1.65;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.assistant-bubble--typing {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #606266;
  font-size: 13px;
}

.assistant-dots {
  display: inline-flex;
  flex: none;
  gap: 3px;
}

.assistant-dots i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: #409eff;
  animation: assistant-blink 1.2s infinite ease-in-out;
}

.assistant-dots i:nth-child(2) {
  animation-delay: 0.2s;
}

.assistant-dots i:nth-child(3) {
  animation-delay: 0.4s;
}

@keyframes assistant-blink {
  0%, 80%, 100% { opacity: 0.25; }
  40% { opacity: 1; }
}

.assistant-spinner {
  width: 20px;
  height: 20px;
  border: 2px solid #d9ecff;
  border-top-color: #409eff;
  border-radius: 50%;
  animation: assistant-spin 0.8s linear infinite;
}

@keyframes assistant-spin {
  to { transform: rotate(360deg); }
}

.assistant-composer {
  padding: 12px 20px 16px;
  border-top: 1px solid #e4e7ed;
  background: #fff;
}

.assistant-send-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
  padding: 8px 10px;
  border: 1px solid #fde2e2;
  border-radius: 8px;
  background: #fef0f0;
  color: #f56c6c;
  font-size: 13px;
  overflow-wrap: anywhere;
}

.assistant-composer-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 8px;
  color: #909399;
  font-size: 12px;
}

@media (max-width: 600px) {
  .assistant-fab {
    right: 16px;
    bottom: 16px;
    padding: 10px;
  }

  .assistant-fab__label {
    display: none;
  }

  .assistant-toolbar {
    flex-wrap: wrap;
  }

  .assistant-conversation-select {
    flex-basis: 100%;
  }

  .assistant-header,
  .assistant-context,
  .assistant-toolbar,
  .assistant-messages,
  .assistant-composer {
    padding-left: 14px;
    padding-right: 14px;
  }

  .assistant-composer-footer > span {
    display: none;
  }

  .assistant-composer-footer {
    justify-content: flex-end;
  }
}
.assistant-load-older {
  display: flex;
  justify-content: center;
  margin: 0 0 12px;
}

.assistant-feedback-load-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: 0 0 10px;
  padding: 6px 8px;
  border: 1px solid #fde2e2;
  border-radius: 6px;
  background: #fef0f0;
  color: #f56c6c;
  font-size: 12px;
}

.assistant-feedback-retry {
  flex: none;
  padding: 1px 7px;
  border: 1px solid #fbc4c4;
  border-radius: 4px;
  background: #fff;
  color: #f56c6c;
  cursor: pointer;
}

.assistant-streaming-label {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
  color: #409eff;
  font-size: 12px;
}

.assistant-context-error {
  margin: 0 0 8px;
  padding: 0 20px;
  color: #f56c6c;
  font-size: 12px;
}

.assistant-composer-buttons {
  display: flex;
  align-items: center;
  gap: 8px;
}

</style>
