import { describe, expect, it } from 'vitest'
import { useChatAttempt } from '../../src/composables/useChatAttempt.js'

describe('Day 14 regenerate attempt', () => {
  it('beginRegenerate 带 kind/messageId，并用同一个 request_id 支持手动重试', () => {
    let calls = 0
    const api = useChatAttempt(() => 'req-' + (++calls))
    const attempt = api.beginRegenerate({ conversationId: 'c1', messageId: 'm1', itemId: 38 })
    expect(attempt).toMatchObject({
      kind: 'regenerate', conversationId: 'c1', messageId: 'm1', itemId: 38, requestId: 'req-1',
    })
    api.rememberFailure(attempt)
    expect(api.getRetryAttempt()).toBe(attempt)
    expect(api.getRetryAttempt().requestId).toBe('req-1')
    const next = api.beginRegenerate({ conversationId: 'c1', messageId: 'm2' })
    expect(next.requestId).toBe('req-2')
    expect(next.itemId).toBeNull()
    expect(api.getRetryAttempt()).toBeNull()
  })
})
