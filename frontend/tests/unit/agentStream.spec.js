import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const httpMock = vi.hoisted(() => ({
  token: 'token-123',
  post: vi.fn(),
  get: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
  patch: vi.fn(),
  getAuthToken: vi.fn(() => 'token-123'),
  handleUnauthorized: vi.fn(),
}))

vi.mock('../../src/api/http', () => ({ default: httpMock }))

import http from '../../src/api/http'
import {
  AGENT_STREAM_PATH,
  getConversationMessagesPage,
  isStreamFallbackError,
  saveConversationContext,
  sendRegenerateMessage,
  streamChatMessage,
  streamRegenerateMessage,
} from '../../src/api/agent.js'

function byteStream(text, step = 3) {
  const bytes = new TextEncoder().encode(text)
  return new ReadableStream({
    start(controller) {
      for (let index = 0; index < bytes.length; index += step) {
        controller.enqueue(bytes.slice(index, index + step))
      }
      controller.close()
    },
  })
}

function sseResponse(text, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers({ 'content-type': 'text/event-stream; charset=utf-8' }),
    body: byteStream(text),
  }
}

function jsonResponse(status, data) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers({ 'content-type': 'application/json' }),
    json: async () => data,
  }
}

const DONE_SSE = [
  'event: delta\ndata: {"delta":"你"}\n\n',
  'event: delta\ndata: {"delta":"好"}\n\n',
  'event: tool\ndata: {"call_id":"c1","tool":"search_items","phase":"started","status":"running","args_summary":"keyword=自行车"}\n\n',
  'event: evidence\ndata: {"sources":[],"items":[]}\n\n',
  'event: done\ndata: {"answer":"你好","tool_trace":[],"sources":[],"items":[],"message_id":"m1"}\n\n',
  '',
].join('')

beforeEach(() => {
  vi.clearAllMocks()
  httpMock.token = 'token-123'
  httpMock.getAuthToken.mockImplementation(() => httpMock.token)
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('streamChatMessage', () => {
  it('用 fetch + ReadableStream 读取被任意字节切碎的 UTF-8 SSE，JWT 只在 header', async () => {
    const fetchMock = vi.fn(async () => sseResponse(DONE_SSE))
    vi.stubGlobal('fetch', fetchMock)
    const events = []
    const controller = new AbortController()
    const done = await streamChatMessage('conv-1', '你好', 38, 'req-1', {
      signal: controller.signal,
      onEvent: (received) => events.push(received),
    })

    expect(done.answer).toBe('你好')
    expect(done.message_id).toBe('m1')
    expect(events.map((item) => item.event)).toEqual(['delta', 'delta', 'tool', 'evidence', 'done'])
    expect(events.filter((item) => item.event === 'delta').map((item) => item.data.delta).join('')).toBe('你好')

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(AGENT_STREAM_PATH)
    expect(String(url)).not.toContain('token-123')
    expect(init.method).toBe('POST')
    expect(init.headers.Authorization).toBe('Bearer token-123')
    expect(init.headers.Accept).toBe('text/event-stream')
    expect(JSON.parse(init.body)).toEqual({
      conversation_id: 'conv-1', message: '你好', item_id: 38, request_id: 'req-1',
    })
  })

  it('SSE error 事件保留 status/code，能被现有分类器处理', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => sseResponse(
      'event: error\ndata: {"detail":"模型响应超时，请稍后重试。","code":"MODEL_TIMEOUT","status":504}\n\n',
    )))
    await expect(streamChatMessage('conv-1', '你好', null, 'req-1')).rejects.toMatchObject({
      response: { status: 504, data: { code: 'MODEL_TIMEOUT' } },
    })
  })

  it('流接口 404 标为可回退，并在 401 时调用共享登录失效处理', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => jsonResponse(404, { detail: '没有流式接口' })))
    let missingError = null
    try { await streamChatMessage('conv-1', '你好') } catch (error) { missingError = error }
    expect(isStreamFallbackError(missingError)).toBe(true)
    expect(missingError.cause.response.status).toBe(404)

    vi.stubGlobal('fetch', vi.fn(async () => jsonResponse(401, { detail: '未登录' })))
    await expect(streamChatMessage('conv-1', '你好')).rejects.toMatchObject({ response: { status: 401 } })
    expect(http.handleUnauthorized).toHaveBeenCalledTimes(1)
  })

  it('用户 abort 的 DOMException 不包装成可回退错误', async () => {
    const controller = new AbortController()
    const abortError = new DOMException('Aborted', 'AbortError')
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      init.signal.addEventListener('abort', () => {})
      controller.abort()
      throw abortError
    }))
    await expect(streamChatMessage('conv-1', '你好', null, 'req-1', { signal: controller.signal }))
      .rejects.toBe(abortError)
  })

  it('流收到一半但没有 done 就结束，标为可回退而不是把半截回答当成功', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => sseResponse('event: delta\ndata: {"delta":"半截"}\n\n')))
    let incomplete = null
    try { await streamChatMessage('conv-1', '你好', null, 'req-1') } catch (error) { incomplete = error }
    expect(isStreamFallbackError(incomplete)).toBe(true)
    expect(incomplete.message).toContain('没有收到 done')
  })
})

describe('Day 14 API helpers', () => {
  it('分页请求带 limit，并原样传回 next_cursor', async () => {
    http.get.mockResolvedValue({ data: { messages: [{ role: 'user', content: 'a', message_id: 'u1' }], next_cursor: 'cur-1' } })
    const page = await getConversationMessagesPage('conv-1', { limit: 20, cursor: 'old-cursor' })
    expect(page.nextCursor).toBe('cur-1')
    expect(http.get).toHaveBeenCalledWith('/agent/conversations/conv-1/messages', {
      params: { include_evidence: true, limit: 20, cursor: 'old-cursor' },
    })
  })

  it('上下文保存用 PUT 路径和 item_id，重新生成走自己的 JSON 接口', async () => {
    http.put.mockResolvedValue({ data: { context_item_id: 38, available: true } })
    await saveConversationContext('conv-1', 38)
    expect(http.put).toHaveBeenCalledWith('/agent/conversations/conv-1/context', { item_id: 38 })

    http.post.mockResolvedValue({ data: { answer: '新回答', message_id: 'm2' } })
    await sendRegenerateMessage('conv-1', 'm1', 38, 'req-r')
    const [path, body, options] = http.post.mock.calls[0]
    expect(path).toBe('/agent/chat/regenerate')
    expect(body).toEqual({ conversation_id: 'conv-1', message_id: 'm1', item_id: 38, request_id: 'req-r' })
    expect(options).toEqual({ timeout: 180000 })
  })

  it('streamRegenerateMessage 发到 regenerate/stream，不夹带旧 message 字段', async () => {
    const fetchMock = vi.fn(async () => sseResponse('event: done\ndata: {"answer":"新回答","message_id":"m2","replaced_message_id":"m1"}\n\n'))
    vi.stubGlobal('fetch', fetchMock)
    const done = await streamRegenerateMessage('conv-1', 'm1', null, 'req-r')
    expect(done.replaced_message_id).toBe('m1')
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/agent/chat/regenerate/stream')
    expect(JSON.parse(init.body)).toEqual({ conversation_id: 'conv-1', message_id: 'm1', request_id: 'req-r' })
    expect(JSON.parse(init.body)).not.toHaveProperty('message')
  })
})
