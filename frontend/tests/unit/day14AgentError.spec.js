import { describe, expect, it } from 'vitest'
import { classifyAgentError } from '../../src/utils/agentError.js'

describe('Day 14 error codes', () => {
  it('REGENERATE_NOT_LATEST 保留中文原因并且不可自动重试', () => {
    const info = classifyAgentError({
      response: { status: 409, data: { detail: '只能重新生成当前最后一条助手回答', code: 'REGENERATE_NOT_LATEST' }, headers: {} },
    })
    expect(info.code).toBe('REGENERATE_NOT_LATEST')
    expect(info.message).toContain('最后一条助手回答')
    expect(info.retryable).toBe(false)
  })
})
