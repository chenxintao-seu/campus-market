import { test, expect } from '@playwright/test'

const CONVERSATION_ID = 'e2e-day16-proposal-conversation'
const ACTION_ID = '11111111-1111-4111-8111-111111111111'
const ASSISTANT_ID = 'assistant-day16-proposal-1'
const TOKEN = 'e2e-synthetic-token'
const USER = { id: 1, username: 'e2e_proposal_user', nickname: '提案验收用户', role: 'USER' }
const CONVERSATION = {
  conversation_id: CONVERSATION_ID, title: 'Day16 预约提案 E2E',
  created_at: '2026-12-30T00:00:00.000000Z', updated_at: '2026-12-30T00:00:00.000000Z',
}
const EMPTY_CONTEXT = { conversation_id: CONVERSATION_ID, context_item_id: null, available: false, item: null }

function makeProposal(now = Date.now()) {
  return {
    actionId: ACTION_ID,
    action: 'create_reservation',
    status: 'pending',
    conversationId: CONVERSATION_ID,
    target: { itemId: 276, title: 'E2E 提案自行车', price: 66.5, status: 1, statusLabel: '在售', imageUrl: '' },
    createdAt: '2026-12-30T00:00:00.000',
    expiresAt: '2099-12-30T00:00:00.000',
    expiresAtEpochMs: now + 5 * 60 * 1000,
    resolvedAt: null, orderId: null, orderStatus: null, failureCode: null, failureMessage: null,
  }
}

function makeMessages(proposal) {
  return [
    { role: 'user', content: '帮我预约这辆自行车', message_id: 'user-day16-proposal-1' },
    {
      role: 'assistant',
      content: '已生成待确认预约提案，请你在确认卡里点击“确认预约”。现在还没有下单。',
      message_id: ASSISTANT_ID,
      tool_trace: [{ tool: 'propose_reservation', status: 'success', call_id: 'call_e2e', args_summary: 'item_id=276' }],
      sources: [],
      items: [{ id: 276, title: 'E2E 提案自行车', price: 66.5, status: 1, categoryId: 1, imageUrl: '' }],
      proposals: [proposal],
    },
  ]
}

async function fulfillJson(route, status, payload) {
  await route.fulfill({ status, headers: { 'content-type': 'application/json; charset=utf-8' }, body: JSON.stringify(payload) })
}

async function installRoutes(page, { confirmMode = 'ok', expired = false } = {}) {
  const initial = makeProposal()
  if (expired) initial.expiresAtEpochMs = Date.now() - 1000
  const state = {
    proposal: initial,
    messages: makeMessages(initial),
    getCalls: 0,
    confirmCalls: [],
    cancelCalls: [],
    confirmMode,
  }
  await page.addInitScript(() => {
    try {
      window.localStorage.setItem('campus_market_token', 'e2e-synthetic-token')
      window.localStorage.setItem('campus_market_user', JSON.stringify({
        id: 1, username: 'e2e_proposal_user', nickname: '提案验收用户', role: 'USER',
      }))
    } catch { /* addInitScript 会先于应用脚本执行 */ }
  })
  await page.route((url) => url.pathname.startsWith('/api/'), async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname
    const method = request.method()
    if (method === 'GET' && path === '/api/user/me') return fulfillJson(route, 200, { code: 0, message: '成功', data: USER })
    if (method === 'GET' && path === '/api/items') return fulfillJson(route, 200, { code: 0, message: '成功', data: { records: [], total: 0 } })
    if (method === 'GET' && path === '/api/categories') return fulfillJson(route, 200, { code: 0, message: '成功', data: [] })
    if (method === 'GET' && path === '/api/agent/conversations') return fulfillJson(route, 200, { conversations: [CONVERSATION] })
    if (method === 'GET' && path === '/api/agent/conversations/' + CONVERSATION_ID + '/messages') {
      return fulfillJson(route, 200, { conversation_id: CONVERSATION_ID, messages: state.messages, next_cursor: null })
    }
    if (method === 'GET' && path === '/api/agent/conversations/' + CONVERSATION_ID + '/context') return fulfillJson(route, 200, EMPTY_CONTEXT)
    if (method === 'GET' && path === '/api/agent/conversations/' + CONVERSATION_ID + '/feedback') {
      return fulfillJson(route, 200, { conversation_id: CONVERSATION_ID, items: [] })
    }
    if (method === 'GET' && path === '/api/reservation-proposals/' + ACTION_ID) {
      state.getCalls += 1
      return fulfillJson(route, 200, { code: 0, message: '成功', data: state.proposal })
    }
    if (method === 'POST' && path === '/api/reservation-proposals/' + ACTION_ID + '/confirm') {
      const payload = request.postDataJSON()
      state.confirmCalls.push({ requestId: payload.requestId, authorization: request.headers()['authorization'] || '' })
      if (state.confirmMode === 'fail-once-503') {
        state.confirmMode = 'ok'
        return fulfillJson(route, 503, { code: 50300, message: '服务暂时不可用，请稍后重试' })
      }
      if (state.confirmMode === 'state-changed') {
        state.proposal = { ...state.proposal, status: 'failed', failureCode: 'ITEM_UNAVAILABLE',
          failureMessage: '商品已不在售或已被预约，请刷新后重试', resolvedAt: '2026-12-30T00:01:00.000' }
        return fulfillJson(route, 409, { code: 40913, message: '商品已不在售或已被预约，请刷新后重试' })
      }
      state.proposal = { ...state.proposal, status: 'confirmed', orderId: 501, orderStatus: 0,
        resolvedAt: '2026-12-30T00:01:00.000' }
      return fulfillJson(route, 200, { code: 0, message: '成功', data: state.proposal })
    }
    if (method === 'POST' && path === '/api/reservation-proposals/' + ACTION_ID + '/cancel') {
      const payload = request.postDataJSON()
      state.cancelCalls.push({ requestId: payload.requestId })
      state.proposal = { ...state.proposal, status: 'cancelled', resolvedAt: '2026-12-30T00:01:00.000' }
      return fulfillJson(route, 200, { code: 0, message: '成功', data: state.proposal })
    }
    return fulfillJson(route, 404, { detail: 'Day16 提案 E2E 未 mock：' + method + ' ' + path })
  })
  return state
}

async function openAssistant(page) {
  await page.goto('/')
  await page.locator('.assistant-fab').click()
  await expect(page.locator('.assistant-composer textarea')).toBeEnabled()
  await expect(page.locator('[data-testid="reservation-proposal-card"]')).toHaveCount(1)
}

test('确认卡：展示快照、带 JWT 确认；临时 503 重试复用 requestId，成功后刷新仍为已确认', async ({ page }) => {
  const state = await installRoutes(page, { confirmMode: 'fail-once-503' })
  await openAssistant(page)

  const card = page.locator('[data-testid="reservation-proposal-card"]')
  await expect(card).toContainText('需要你确认 · 尚未下单')
  await expect(card).toContainText('E2E 提案自行车')
  await expect(card).toContainText('商品 ID：276')
  await expect(card).toContainText('¥66.50')
  await expect(card).toContainText('提案时状态：在售')
  await expect(card).toContainText('模型不能替你确认')
  await expect(page.getByTestId('proposal-status')).toHaveText('待确认')
  await expect(page.getByRole('button', { name: '确认预约' })).toBeEnabled()
  await expect(page.getByRole('button', { name: '取消', exact: true })).toBeEnabled()
  expect(state.getCalls).toBeGreaterThanOrEqual(1)

  await page.getByRole('button', { name: '确认预约' }).click()
  await expect(card).toContainText('服务暂时不可用')
  await expect(page.getByRole('button', { name: '确认预约' })).toBeEnabled()
  await page.getByRole('button', { name: '确认预约' }).click()
  await expect(card).toContainText('已确认并创建预约订单 #501')
  await expect(card).toContainText('订单状态：待卖家确认')
  await expect(page.getByTestId('proposal-status')).toHaveText('已确认')
  await expect(page.getByRole('button', { name: '确认预约' })).toHaveCount(0)

  expect(state.confirmCalls).toHaveLength(2)
  expect(state.confirmCalls[0].requestId).toMatch(/^[A-Za-z0-9_-]{1,64}$/)
  expect(state.confirmCalls[0].requestId).toBe(state.confirmCalls[1].requestId)
  expect(state.confirmCalls[1].authorization).toBe('Bearer ' + TOKEN)

  // 刷新会先读到历史里旧的 pending 快照，随后 GET 最新状态变为 confirmed。
  await page.reload()
  await page.locator('.assistant-fab').click()
  await expect(card).toContainText('已确认并创建预约订单 #501')
  await expect(page.getByRole('button', { name: '确认预约' })).toHaveCount(0)
  expect(state.confirmCalls).toHaveLength(2)
})

test('取消提案：标记已取消且刷新后不回退成待确认；没有调用确认', async ({ page }) => {
  const state = await installRoutes(page)
  await openAssistant(page)
  await page.getByRole('button', { name: '取消', exact: true }).click()
  const card = page.locator('[data-testid="reservation-proposal-card"]')
  await expect(card).toContainText('已取消这个提案，没有创建订单。')
  await expect(page.getByTestId('proposal-status')).toHaveText('已取消')
  await expect(page.getByRole('button', { name: '确认预约' })).toHaveCount(0)
  expect(state.cancelCalls).toHaveLength(1)
  expect(state.cancelCalls[0].requestId).toMatch(/^[A-Za-z0-9_-]{1,64}$/)
  expect(state.confirmCalls).toHaveLength(0)

  await page.reload()
  await page.locator('.assistant-fab').click()
  await expect(card).toContainText('已取消这个提案，没有创建订单。')
  await expect(page.getByRole('button', { name: '确认预约' })).toHaveCount(0)
})

test('确认时商品状态变化：409 后显示失败原因并刷新为确认失败，不能重试下单', async ({ page }) => {
  const state = await installRoutes(page, { confirmMode: 'state-changed' })
  await openAssistant(page)
  await page.getByRole('button', { name: '确认预约' }).click()
  const card = page.locator('[data-testid="reservation-proposal-card"]')
  await expect(card).toContainText('确认失败，没有创建订单')
  await expect(card).toContainText('商品已不在售或已被预约')
  await expect(page.getByTestId('proposal-status')).toHaveText('确认失败')
  await expect(page.getByRole('button', { name: '确认预约' })).toHaveCount(0)
  expect(state.confirmCalls).toHaveLength(1)
})

test('已经到期的待确认提案：禁用并移除确认/取消按钮，不发确认请求', async ({ page }) => {
  const state = await installRoutes(page, { expired: true })
  await openAssistant(page)
  const card = page.locator('[data-testid="reservation-proposal-card"]')
  await expect(page.getByTestId('proposal-status')).toHaveText('已过期')
  await expect(card).toContainText('已超过有效期，请重新向助手发起预约提案。')
  await expect(page.getByRole('button', { name: '确认预约' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '取消', exact: true })).toHaveCount(0)
  expect(state.confirmCalls).toHaveLength(0)
  expect(state.cancelCalls).toHaveLength(0)
})
