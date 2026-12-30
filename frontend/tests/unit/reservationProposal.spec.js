import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/api/http', () => ({ default: { get: vi.fn(), post: vi.fn() } }))

import http from '../../src/api/http'
import {
  cancelReservationProposal,
  confirmReservationProposal,
  getReservationProposal,
} from '../../src/api/reservationProposal.js'
import {
  createProposalRequestId,
  isProposalExpired,
  orderStatusLabel,
  proposalErrorMessage,
  proposalExpiresAtMs,
  proposalRemainingLabel,
  proposalStatusLabel,
} from '../../src/utils/reservationProposal.js'

beforeEach(() => vi.clearAllMocks())

describe('reservation proposal API', () => {
  it('读取和确认/取消都使用 Spring 路径、编码 actionId，body 字段是 requestId', async () => {
    http.get.mockResolvedValue({ data: { code: 0, data: { actionId: 'a/b', status: 'pending' } } })
    http.post.mockResolvedValueOnce({ data: { code: 0, data: { status: 'confirmed' } } })
    http.post.mockResolvedValueOnce({ data: { code: 0, data: { status: 'cancelled' } } })

    expect(await getReservationProposal('a/b')).toEqual({ actionId: 'a/b', status: 'pending' })
    expect(http.get).toHaveBeenCalledWith('/reservation-proposals/a%2Fb')
    await confirmReservationProposal('a/b', 'req-1')
    expect(http.post.mock.calls[0]).toEqual(['/reservation-proposals/a%2Fb/confirm', { requestId: 'req-1' }])
    await cancelReservationProposal('a/b', 'req-2')
    expect(http.post.mock.calls[1]).toEqual(['/reservation-proposals/a%2Fb/cancel', { requestId: 'req-2' }])
  })
})

describe('reservation proposal display helpers', () => {
  const proposal = { status: 'pending', expiresAtEpochMs: 1_000_000 }

  it('过期判断以 expiresAtEpochMs 为准，边界时刻视为过期；终态不再算 pending 过期', () => {
    expect(isProposalExpired(proposal, 999_999)).toBe(false)
    expect(isProposalExpired(proposal, 1_000_000)).toBe(true)
    expect(isProposalExpired({ ...proposal, status: 'cancelled' }, 2_000_000)).toBe(false)
    expect(proposalExpiresAtMs(proposal)).toBe(1_000_000)
    expect(proposalRemainingLabel(proposal, 940_000)).toBe('01:00')
  })

  it('状态和订单状态有中文标签，requestId 是 UUID 且不同', () => {
    expect(proposalStatusLabel('pending')).toBe('待确认')
    expect(proposalStatusLabel('failed')).toBe('确认失败')
    expect(orderStatusLabel(0)).toBe('待卖家确认')
    expect(proposalStatusLabel('new-status')).toBe('未知状态')
    const a = createProposalRequestId()
    const b = createProposalRequestId()
    expect(a).toMatch(/^[A-Za-z0-9_-]{1,64}$/)
    expect(b).not.toBe(a)
  })

  it('错误提示优先使用后端 message，再按网络/超时分类', () => {
    expect(proposalErrorMessage({ response: { status: 409, data: { message: '商品价格已变化' } } })).toBe('商品价格已变化')
    expect(proposalErrorMessage({ response: { status: 401 } })).toContain('重新登录')
    expect(proposalErrorMessage({ code: 'ECONNABORTED' })).toContain('超时')
    expect(proposalErrorMessage(new Error('network'))).toContain('网络')
  })
})
