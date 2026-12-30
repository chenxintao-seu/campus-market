import http from './http'
import { classifyAgentError } from '../utils/agentError'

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

export async function sendChatMessage(conversationId, message, itemId = null, requestId = null) {
  const body = { conversation_id: conversationId, message }
  if (Number.isInteger(itemId) && itemId > 0) body.item_id = itemId
  if (typeof requestId === 'string' && requestId) body.request_id = requestId
  const response = await http.post(
    '/agent/chat',
    body,
    { timeout: AGENT_CHAT_TIMEOUT_MS },
  )
  return response.data
}

export function getAgentErrorMessage(error, fallback) {
  return classifyAgentError(error, fallback).message
}
