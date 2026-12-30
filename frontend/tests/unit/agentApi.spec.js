import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/api/http', () => ({ default: { post: vi.fn() } }))

import http from '../../src/api/http'
import { AGENT_CHAT_TIMEOUT_MS, getAgentErrorMessage, sendChatMessage } from '../../src/api/agent.js'

beforeEach(() => {
  vi.clearAllMocks()
})

describe('sendChatMessage', () => {
  it('把 attempt 的 requestId 放进请求体，保留超时和 item_id', async () => {
    http.post.mockResolvedValue({ data: { answer: 'ok' } })
    const result = await sendChatMessage('conv-1', '你好', 38, 'req-1')
    expect(result).toEqual({ answer: 'ok' })
    expect(http.post).toHaveBeenCalledTimes(1)
    const [url, body, options] = http.post.mock.calls[0]
    expect(url).toBe('/agent/chat')
    expect(body).toEqual({
      conversation_id: 'conv-1',
      message: '你好',
      item_id: 38,
      request_id: 'req-1',
    })
    expect(options).toEqual({ timeout: AGENT_CHAT_TIMEOUT_MS })
  })

  it('旧调用不传 requestId 时请求体没有 request_id 或 item_id 字段', async () => {
    http.post.mockResolvedValue({ data: { answer: 'ok' } })
    await sendChatMessage('conv-1', '旧客户端问题')
    const body = http.post.mock.calls[0][1]
    expect(body).toEqual({ conversation_id: 'conv-1', message: '旧客户端问题' })
    expect(body).not.toHaveProperty('request_id')
    expect(body).not.toHaveProperty('item_id')
  })

  it('itemId 非正整数、requestId 为空时不写入请求体', async () => {
    http.post.mockResolvedValue({ data: { answer: 'ok' } })
    await sendChatMessage('conv-1', '你好', 0, '')
    expect(http.post.mock.calls[0][1]).toEqual({ conversation_id: 'conv-1', message: '你好' })
  })
})

describe('getAgentErrorMessage', () => {
  it('使用统一分类器的中文提示（429 带等待秒数）', () => {
    const error = {
      response: {
        status: 429,
        data: { detail: '请求过于频繁，请稍后重试' },
        headers: { 'Retry-After': '5' },
      },
    }
    expect(getAgentErrorMessage(error, 'fallback')).toContain('5 秒')
  })
})
