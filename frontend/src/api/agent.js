import http from './http'
import { classifyAgentError } from '../utils/agentError'
import { createSseParser } from '../utils/sse'

// 真实 LLM 可能多轮调用工具，不能沿用通用 http 的 10 秒超时。
export const AGENT_CHAT_TIMEOUT_MS = 180000
export const AGENT_HISTORY_PAGE_SIZE = 20
export const AGENT_STREAM_PATH = '/api/agent/chat/stream'
export const AGENT_REGENERATE_STREAM_PATH = '/api/agent/chat/regenerate/stream'

function conversationPath(conversationId) {
  return `/agent/conversations/${encodeURIComponent(conversationId)}`
}

function validItemId(itemId) {
  return Number.isInteger(itemId) && itemId > 0 ? itemId : null
}

function buildChatBody(conversationId, message, itemId = null, requestId = null) {
  const body = { conversation_id: conversationId, message }
  const safeItemId = validItemId(itemId)
  if (safeItemId !== null) body.item_id = safeItemId
  if (typeof requestId === 'string' && requestId) body.request_id = requestId
  return body
}

function buildRegenerateBody(conversationId, messageId, itemId = null, requestId = null) {
  const body = { conversation_id: conversationId, message_id: messageId }
  const safeItemId = validItemId(itemId)
  if (safeItemId !== null) body.item_id = safeItemId
  if (typeof requestId === 'string' && requestId) body.request_id = requestId
  return body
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
  // 旧全量读取保持原来的参数和返回数组；新分页由 getConversationMessagesPage 提供。
  const response = await http.get(`${conversationPath(conversationId)}/messages`, {
    params: { include_evidence: true },
  })
  return Array.isArray(response.data?.messages) ? response.data.messages : []
}

export async function getConversationMessagesPage(
  conversationId,
  { limit = AGENT_HISTORY_PAGE_SIZE, cursor = null } = {},
) {
  const params = { include_evidence: true, limit }
  if (typeof cursor === 'string' && cursor) params.cursor = cursor
  const response = await http.get(`${conversationPath(conversationId)}/messages`, { params })
  return {
    messages: Array.isArray(response.data?.messages) ? response.data.messages : [],
    nextCursor: typeof response.data?.next_cursor === 'string' ? response.data.next_cursor : null,
  }
}

export async function getConversationContext(conversationId) {
  const response = await http.get(`${conversationPath(conversationId)}/context`)
  return response.data
}

export async function saveConversationContext(conversationId, itemId) {
  const response = await http.put(`${conversationPath(conversationId)}/context`, { item_id: itemId })
  return response.data
}

export async function clearConversationContext(conversationId) {
  const response = await http.delete(`${conversationPath(conversationId)}/context`)
  return response.data
}

export async function getConversationFeedback(conversationId) {
  const response = await http.get(`${conversationPath(conversationId)}/feedback`)
  return {
    conversationId: typeof response.data?.conversation_id === 'string'
      ? response.data.conversation_id
      : conversationId,
    items: Array.isArray(response.data?.items) ? response.data.items : [],
  }
}

export async function saveAnswerFeedback(conversationId, messageId, payload) {
  const response = await http.put(
    `${conversationPath(conversationId)}/feedback/${encodeURIComponent(messageId)}`,
    payload,
  )
  return response.data
}

export async function sendChatMessage(conversationId, message, itemId = null, requestId = null) {
  const body = buildChatBody(conversationId, message, itemId, requestId)
  const response = await http.post(
    '/agent/chat',
    body,
    { timeout: AGENT_CHAT_TIMEOUT_MS },
  )
  return response.data
}

export async function sendRegenerateMessage(conversationId, messageId, itemId = null, requestId = null) {
  const body = buildRegenerateBody(conversationId, messageId, itemId, requestId)
  const response = await http.post(
    '/agent/chat/regenerate',
    body,
    { timeout: AGENT_CHAT_TIMEOUT_MS },
  )
  return response.data
}

function createResponseError(status, data, headers = null) {
  const detail = data && typeof data === 'object' && typeof data.detail === 'string'
    ? data.detail
    : `HTTP ${status}`
  const error = new Error(detail)
  error.response = { status, data, headers }
  return error
}

function createStreamEventError(payload) {
  const data = payload && typeof payload === 'object' ? payload : {}
  const status = Number.isInteger(data.status) ? data.status : (data.code === 'MODEL_TIMEOUT' ? 504 : 502)
  return createResponseError(status, { detail: data.detail, code: data.code })
}

function streamFallbackError(message, cause) {
  const error = new Error(message)
  error.name = 'AgentStreamFallbackError'
  error.streamFallback = true
  if (cause !== undefined) error.cause = cause
  return error
}

export function isStreamFallbackError(error) {
  return Boolean(error?.streamFallback)
}

export function supportsAgentStreaming() {
  return typeof fetch === 'function'
    && typeof ReadableStream !== 'undefined'
    && typeof TextDecoder !== 'undefined'
}

async function readResponseJson(response) {
  try {
    return await response.json()
  } catch {
    return null
  }
}

async function consumeSseResponse(response, { signal, onEvent } = {}) {
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  const parser = createSseParser()
  let donePayload = null
  let errorPayload = null
  let terminal = false

  const accept = (events) => {
    for (const received of events) {
      if (typeof onEvent === 'function') onEvent(received)
      if (received.event === 'done') {
        donePayload = received.data && typeof received.data === 'object' ? received.data : {}
        terminal = true
        break
      }
      if (received.event === 'error') {
        errorPayload = received.data
        terminal = true
        break
      }
    }
  }

  try {
    while (!terminal) {
      const { value, done } = await reader.read()
      if (done) break
      accept(parser.feed(decoder.decode(value, { stream: true })))
    }
    if (terminal) {
      try { await reader.cancel() } catch { /* 已经收到终止事件，取消读取失败不影响结果 */ }
    } else {
      accept(parser.feed(decoder.decode()))
      if (!terminal) accept(parser.finish())
    }
  } catch (error) {
    if (signal?.aborted) throw error
    // 传输/解析失败（包括收到一半后断流）回退一次旧 JSON；服务端明确 error 事件不在此处。
    throw streamFallbackError('流式响应读取失败', error)
  } finally {
    try { reader.releaseLock() } catch { /* 忽略已释放或已关闭的 reader */ }
  }

  if (errorPayload) throw createStreamEventError(errorPayload)
  if (!terminal || !donePayload) throw streamFallbackError('流式连接提前结束，没有收到 done 事件')
  return donePayload
}

async function requestAgentStream(path, body, { signal, onEvent } = {}) {
  if (!supportsAgentStreaming()) throw streamFallbackError('当前浏览器不支持流式读取')
  const headers = {
    'Content-Type': 'application/json',
    Accept: 'text/event-stream',
  }
  // JWT 只放请求头：不进 URL、不用 EventSource。
  const token = typeof http.getAuthToken === 'function' ? http.getAuthToken() : ''
  if (token) headers.Authorization = `Bearer ${token}`

  let response
  try {
    response = await fetch(path, {
      method: 'POST',
      headers,
      body: JSON.stringify(body),
      signal,
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw streamFallbackError('无法连接流式接口', error)
  }

  if (response.status === 401) {
    const data = await readResponseJson(response)
    if (typeof http.handleUnauthorized === 'function') http.handleUnauthorized()
    throw createResponseError(401, data, response.headers)
  }
  if (!response.ok) {
    const data = await readResponseJson(response)
    const error = createResponseError(response.status, data, response.headers)
    // 旧服务没有这个接口（404/405/501）时，允许调用方一次回退旧 JSON。
    if ([404, 405, 501].includes(response.status)) throw streamFallbackError('流式接口不可用', error)
    throw error
  }
  const contentType = String(response.headers.get('content-type') || '').toLowerCase()
  if (!response.body || !contentType.includes('text/event-stream')) {
    throw streamFallbackError('流式接口返回了非 SSE 响应')
  }
  return consumeSseResponse(response, { signal, onEvent })
}

export async function streamChatMessage(
  conversationId, message, itemId = null, requestId = null, options = {},
) {
  return requestAgentStream(
    AGENT_STREAM_PATH,
    buildChatBody(conversationId, message, itemId, requestId),
    options,
  )
}

export async function streamRegenerateMessage(
  conversationId, messageId, itemId = null, requestId = null, options = {},
) {
  return requestAgentStream(
    AGENT_REGENERATE_STREAM_PATH,
    buildRegenerateBody(conversationId, messageId, itemId, requestId),
    options,
  )
}

export function getAgentErrorMessage(error, fallback) {
  return classifyAgentError(error, fallback).message
}
