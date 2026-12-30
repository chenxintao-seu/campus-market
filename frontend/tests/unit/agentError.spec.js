import { describe, expect, it } from 'vitest'
import { classifyAgentError, readRetryAfterSeconds } from '../../src/utils/agentError.js'

function httpError(status, data, headers = {}) {
  return { response: { status, data, headers } }
}

describe('classifyAgentError', () => {
  it('401 保持登录失效语义，不可重试', () => {
    const info = classifyAgentError(httpError(401, { detail: '未登录或登录已过期' }))
    expect(info.kind).toBe('unauthorized')
    expect(info.message).toBe('未登录或登录已过期')
    expect(info.retryable).toBe(false)
    expect(info.retryAfterSeconds).toBeNull()
  })

  it('429 从 Retry-After 读取整数秒并写入提示', () => {
    const info = classifyAgentError(
      httpError(429, { detail: '请求过于频繁，请稍后重试' }, { 'Retry-After': '12' }),
    )
    expect(info.kind).toBe('rate_limited')
    expect(info.retryAfterSeconds).toBe(12)
    expect(info.message).toContain('12 秒')
    expect(info.message).toContain('重试')
    expect(info.retryable).toBe(true)

    const axiosHeadersLike = { get: (name) => (name.toLowerCase() === 'retry-after' ? '7' : null) }
    expect(classifyAgentError(httpError(429, {}, axiosHeadersLike)).retryAfterSeconds).toBe(7)
    expect(readRetryAfterSeconds({})).toBeNull()
    expect(readRetryAfterSeconds({ 'retry-after': '1.5' })).toBeNull()
  })

  it('区分客户端等待超时与 Agent 不可达', () => {
    const timeout = classifyAgentError({ code: 'ECONNABORTED', message: 'timeout of 180000ms exceeded' })
    expect(timeout.kind).toBe('timeout')
    expect(timeout.retryable).toBe(true)
    expect(timeout.message).toContain('request_id')

    const network = classifyAgentError({ code: 'ERR_NETWORK', message: 'Network Error' })
    expect(network.kind).toBe('unreachable')
    expect(network.retryable).toBe(true)
    expect(network.message).toContain('8000')
  })

  it('区分模型超时与其它模型错误', () => {
    const timeout = classifyAgentError(httpError(504, {
      detail: '模型响应超时，请稍后重试。', code: 'MODEL_TIMEOUT',
    }))
    expect(timeout.kind).toBe('model_timeout')
    expect(timeout.retryable).toBe(true)
    expect(timeout.message).toBe('模型响应超时，请稍后重试。')

    const failure = classifyAgentError(httpError(502, {
      detail: '连不上模型服务，请检查网络和 .env 的 OPENAI_BASE_URL。', code: 'MODEL_UNAVAILABLE',
    }))
    expect(failure.kind).toBe('model_error')
    expect(failure.retryable).toBe(true)
    expect(failure.message).toContain('连不上模型服务')
  })

  it('识别幂等的处理中、载荷不同、服务不可用三种 code', () => {
    expect(classifyAgentError(httpError(409, {
      detail: '相同请求正在处理中，请稍后重试。', code: 'IDEMPOTENCY_IN_PROGRESS',
    }))).toMatchObject({ kind: 'idempotency_pending', retryable: true })

    expect(classifyAgentError(httpError(409, {
      detail: '同一 request_id 已用于不同的请求内容，请重新发送。', code: 'IDEMPOTENCY_MISMATCH',
    }))).toMatchObject({ kind: 'idempotency_mismatch', retryable: false })

    expect(classifyAgentError(httpError(503, {
      detail: '幂等保护服务暂不可用，请稍后重试。', code: 'IDEMPOTENCY_UNAVAILABLE',
    }))).toMatchObject({ kind: 'idempotency_unavailable', retryable: true })
  })

  it('404 区分商品不存在与会话不存在', () => {
    const item = classifyAgentError(httpError(404, { detail: '商品 999 不存在或已被删除' }))
    expect(item.kind).toBe('item_not_found')
    expect(item.message).toContain('清除当前商品上下文')
    expect(item.retryable).toBe(false)

    const conversation = classifyAgentError(httpError(404, { detail: '会话不存在' }))
    expect(conversation.kind).toBe('conversation_not_found')
    expect(conversation.message).toContain('新建会话')
  })

  it('503 区分限流 Redis 不可用与商品读取失败', () => {
    const rate = classifyAgentError(httpError(503, { detail: '限流服务暂不可用，请稍后重试' }))
    expect(rate.kind).toBe('rate_limit_unavailable')
    expect(rate.retryable).toBe(true)

    const item = classifyAgentError(httpError(503, {
      detail: '查询失败：连不上后端：Spring Boot 未启动或不可达',
    }))
    expect(item.kind).toBe('item_service_unavailable')
    expect(item.retryable).toBe(true)
  })

  it('422 把 detail 数组拼成中文提示，不可自动重试', () => {
    const info = classifyAgentError(httpError(422, {
      detail: [{ msg: 'String should match pattern' }, { msg: 'Field required' }],
    }))
    expect(info.kind).toBe('validation')
    expect(info.retryable).toBe(false)
    expect(info.message).toContain('String should match pattern')
    expect(info.message).toContain('Field required')
  })

  it('500 且没有结构化 detail 时视为 Agent 不可达', () => {
    const info = classifyAgentError(httpError(500, 'proxy error'))
    expect(info.kind).toBe('unreachable')
    expect(info.message).toContain('8000')
    expect(info.retryable).toBe(true)
  })
})
