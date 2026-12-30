import { describe, expect, it } from 'vitest'
import { normalizeItemId, useChatAttempt } from '../../src/composables/useChatAttempt.js'

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

describe('useChatAttempt', () => {
  it('重试取回原 requestId，新发送（含编辑后）才生成新编号', () => {
    let calls = 0
    const api = useChatAttempt(() => 'req-' + (++calls))

    const first = api.beginNew({ conversationId: 'c1', message: '找自行车', itemId: 38 })
    expect(first.requestId).toBe('req-1')
    expect(calls).toBe(1)

    api.rememberFailure(first)
    expect(api.getRetryAttempt()).toBe(first)
    expect(api.getRetryAttempt().requestId).toBe('req-1')
    expect(calls).toBe(1)

    const edited = api.beginNew({ conversationId: 'c1', message: '改成找山地车', itemId: 38 })
    expect(edited.requestId).toBe('req-2')
    expect(api.getRetryAttempt()).toBeNull()
    expect(api.retryAttempt.value).toBeNull()

    api.rememberFailure(edited)
    api.clearAttempt()
    expect(api.getRetryAttempt()).toBeNull()
  })

  it('itemId 只保留正整数，其余归一为 null', () => {
    expect(normalizeItemId(38)).toBe(38)
    expect(normalizeItemId(0)).toBeNull()
    expect(normalizeItemId(-1)).toBeNull()
    expect(normalizeItemId('38')).toBeNull()
    expect(normalizeItemId(3.5)).toBeNull()
    expect(normalizeItemId(undefined)).toBeNull()

    const api = useChatAttempt(() => 'req-x')
    expect(api.beginNew({ conversationId: 'c1', message: 'm', itemId: 0 }).itemId).toBeNull()
    expect(api.beginNew({ conversationId: 'c1', message: 'm' }).itemId).toBeNull()
  })

  it('默认使用 crypto.randomUUID，两次新发送的编号不同', () => {
    const api = useChatAttempt()
    const first = api.beginNew({ conversationId: 'c1', message: 'm' })
    const second = api.beginNew({ conversationId: 'c1', message: 'm' })
    expect(first.requestId).toMatch(UUID_RE)
    expect(second.requestId).toMatch(UUID_RE)
    expect(first.requestId).not.toBe(second.requestId)
  })

  it('rememberFailure 接受 null 时清空记录', () => {
    const api = useChatAttempt(() => 'req-y')
    api.rememberFailure(api.beginNew({ conversationId: 'c1', message: 'm' }))
    api.rememberFailure(null)
    expect(api.getRetryAttempt()).toBeNull()
  })
})
