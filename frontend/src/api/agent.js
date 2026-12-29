import http from './http'
import { getBackendErrorMessage } from '../utils/error'

// 真实 LLM 可能多轮调用工具，不能沿用通用 http 的 10 秒超时。
export const AGENT_CHAT_TIMEOUT_MS = 180000

function conversationPath(conversationId) {
  return `/agent/conversations/${encodeURIComponent(conversationId)}`
}

export async function listConversations() {
  const response = await http.get('/agent/conversations')
  return Array.isArray(response.data?.conversations) ? response.data.conversations : []
}

export async function createConversation() {
  const response = await http.post('/agent/conversations', {})
  return response.data
}

export async function renameConversation(conversationId, title) {
  const response = await http.patch(conversationPath(conversationId), { title })
  return response.data
}

export async function deleteConversation(conversationId) {
  await http.delete(conversationPath(conversationId))
}

export async function getConversationMessages(conversationId) {
  // 第 4 步开始会展示证据；这里先请求并把字段保存在消息对象中。
  const response = await http.get(`${conversationPath(conversationId)}/messages`, {
    params: { include_evidence: true },
  })
  return Array.isArray(response.data?.messages) ? response.data.messages : []
}

export async function sendChatMessage(conversationId, message, itemId = null) {
  const body = { conversation_id: conversationId, message }
  if (Number.isInteger(itemId) && itemId > 0) body.item_id = itemId
  const response = await http.post(
    '/agent/chat',
    body,
    { timeout: AGENT_CHAT_TIMEOUT_MS },
  )
  return response.data
}

export function getAgentErrorMessage(error, fallback) {
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) {
    return detail
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (typeof item === 'string' ? item : item?.msg))
      .filter(Boolean)
    if (messages.length > 0) return messages.join('；')
  }
  if (error?.code === 'ECONNABORTED' || /timeout/i.test(error?.message || '')) {
    return '等待回答超时，请稍后重试。'
  }
  return getBackendErrorMessage(error, fallback)
}
