import { test, expect } from '@playwright/test'

const CONVERSATION_ID = 'e2e-day15-feedback-conversation'
const CONVERSATION = {
  conversation_id: CONVERSATION_ID,
  title: 'Day15 反馈 E2E',
  created_at: '2026-12-30T00:00:00.000000Z',
  updated_at: '2026-12-30T00:00:00.000000Z',
}
const USER = { id: 1, username: 'e2e_feedback_user', nickname: '反馈验收用户', role: 'USER' }
const EMPTY_CONTEXT = {
  conversation_id: CONVERSATION_ID, context_item_id: null, available: false, item: null,
}
const ASSISTANT_ID = 'assistant-feedback-1'
const MESSAGES = [
  { role: 'user', content: '线下见面的地点应该注意什么？', message_id: 'user-feedback-1' },
  {
    role: 'assistant', content: '应选择白天、人多、有监控的公共场所 [线下见面安全·地点与时间]。',
    message_id: ASSISTANT_ID,
    tool_trace: [{ tool: 'search_knowledge', status: 'success', args_summary: 'query=见面地点' }],
    sources: [{
      doc_title: '线下见面安全', section: '地点与时间',
      source: 'CampusTrade 项目自拟演示知识库（非官方）', updated_at: '2026-12-29',
      snippets: [{ chunk_id: 'kb-04-e2e', text: '选白天、人多、有监控的公共场所。' }],
    }],
    items: [{ id: 276, title: 'E2E 证据商品', price: 350, status: 1, categoryId: 2, imageUrl: '' }],
  },
]

async function fulfillJson(route, status, payload) {
  await route.fulfill({
    status,
    headers: { 'content-type': 'application/json; charset=utf-8' },
    body: JSON.stringify(payload),
  })
}

async function installRoutes(page, feedbacks = []) {
  const state = {
    feedbackByMessage: new Map(feedbacks.map((item) => [item.message_id, item])),
    putCalls: [],
    failNextPut: false,
    failFeedbackGetOnce: false,
  }
  await page.addInitScript(() => {
    try {
      window.localStorage.setItem('campus_market_token', 'e2e-synthetic-token')
      window.localStorage.setItem('campus_market_user', JSON.stringify({
        id: 1, username: 'e2e_feedback_user', nickname: '反馈验收用户', role: 'USER',
      }))
    } catch { /* 初始化文档没有 localStorage 时下方真实页面会再设置一次 */ }
  })
  await page.route((url) => url.pathname.startsWith('/api/'), async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname
    const method = request.method()
    if (method === 'GET' && path === '/api/user/me') {
      return fulfillJson(route, 200, { code: 0, message: '成功', data: USER })
    }
    if (method === 'GET' && path === '/api/items') {
      return fulfillJson(route, 200, { code: 0, message: '成功', data: { records: [], total: 0 } })
    }
    if (method === 'GET' && path === '/api/categories') {
      return fulfillJson(route, 200, { code: 0, message: '成功', data: [] })
    }
    if (method === 'GET' && path === '/api/agent/conversations') {
      return fulfillJson(route, 200, { conversations: [CONVERSATION] })
    }
    if (method === 'GET' && path === '/api/agent/conversations/' + CONVERSATION_ID + '/messages') {
      return fulfillJson(route, 200, { conversation_id: CONVERSATION_ID, messages: MESSAGES, next_cursor: null })
    }
    if (method === 'GET' && path === '/api/agent/conversations/' + CONVERSATION_ID + '/context') {
      return fulfillJson(route, 200, EMPTY_CONTEXT)
    }
    if (method === 'GET' && path === '/api/agent/conversations/' + CONVERSATION_ID + '/feedback') {
      if (state.failFeedbackGetOnce) {
        state.failFeedbackGetOnce = false
        return fulfillJson(route, 500, { detail: '模拟反馈状态加载失败' })
      }
      return fulfillJson(route, 200, {
        conversation_id: CONVERSATION_ID,
        items: Array.from(state.feedbackByMessage.values()),
      })
    }
    if (method === 'PUT' && path.startsWith('/api/agent/conversations/' + CONVERSATION_ID + '/feedback/')) {
      const messageId = decodeURIComponent(path.split('/').pop())
      const payload = request.postDataJSON()
      state.putCalls.push({ messageId, payload })
      if (state.failNextPut) {
        state.failNextPut = false
        return fulfillJson(route, 500, { detail: '模拟反馈保存失败' })
      }
      const saved = {
        feedback_id: 'fb_e2e_1', message_id: messageId, rating: payload.rating,
        category: payload.category || null, note: payload.note || null,
        created_at: '2026-12-30T00:00:00.000000Z', updated_at: '2026-12-30T00:00:01.000000Z',
      }
      state.feedbackByMessage.set(messageId, saved)
      return fulfillJson(route, 200, saved)
    }
    return fulfillJson(route, 404, { detail: 'Day15 反馈 E2E 未 mock：' + method + ' ' + path })
  })
  return state
}

async function reopenAssistant(page) {
  await page.goto('/')
  await page.locator('.assistant-fab').click()
  await expect(page.locator('.assistant-composer textarea')).toBeEnabled()
  await expect(page.locator('.assistant-message--assistant')).toHaveCount(1)
}

test('反馈：点赞、差评分类备注、失败重试、刷新回显；证据区仍保留', async ({ page }) => {
  const state = await installRoutes(page)
  await reopenAssistant(page)

  const evidence = page.locator('.assistant-evidence')
  await expect(evidence).toContainText('检索来源 1 个')
  await expect(evidence).toContainText('工具查到的商品 1 件')
  await expect(evidence).toContainText('E2E 证据商品')
  await expect(page.getByRole('button', { name: '有帮助' })).toBeEnabled()

  await page.getByRole('button', { name: '有帮助' }).click()
  await expect(page.locator('.assistant-feedback-status')).toHaveText('已反馈：有帮助')
  expect(state.putCalls).toEqual([{ messageId: ASSISTANT_ID, payload: { rating: 'up' } }])

  await page.getByRole('button', { name: '没帮助' }).click()
  await expect(page.getByRole('group', { name: '反馈详情' })).toContainText('哪里不满意')
  await page.getByRole('radio', { name: '引用不对' }).check()
  await page.getByLabel('反馈备注').fill('来源小节对不上')
  state.failNextPut = true
  await page.getByRole('button', { name: '提交反馈' }).click()
  await expect(page.locator('.assistant-feedback-error')).toContainText('模拟反馈保存失败')
  expect(state.putCalls).toHaveLength(2)
  expect(state.putCalls[1].payload).toEqual({ rating: 'down', category: '引用不对', note: '来源小节对不上' })

  await page.locator('.assistant-feedback-error').getByRole('button', { name: '重试' }).click()
  await expect(page.locator('.assistant-feedback-status')).toHaveText('已反馈：没帮助（引用不对）')
  await expect(page.locator('.assistant-feedback-note')).toContainText('来源小节对不上')
  expect(state.putCalls).toHaveLength(3)
  expect(state.putCalls[2]).toEqual(state.putCalls[1])
  await expect(evidence).toContainText('E2E 证据商品')

  await page.reload()
  await page.locator('.assistant-fab').click()
  await expect(page.locator('.assistant-feedback-status')).toHaveText('已反馈：没帮助（引用不对）')
  await expect(page.locator('.assistant-feedback-note')).toContainText('来源小节对不上')
  await page.getByRole('button', { name: '查看反馈' }).click()
  await expect(page.getByRole('radio', { name: '引用不对' })).toBeChecked()
  await expect(page.getByLabel('反馈备注')).toHaveValue('来源小节对不上')
  await expect(page.locator('.assistant-evidence')).toContainText('E2E 证据商品')
})

test('反馈状态加载失败时不遮挡回答，重试后按钮恢复可用', async ({ page }) => {
  const state = await installRoutes(page)
  state.failFeedbackGetOnce = true
  await reopenAssistant(page)

  const loadError = page.locator('.assistant-feedback-load-error')
  await expect(loadError).toContainText('模拟反馈状态加载失败')
  await expect(page.locator('.assistant-messages')).toContainText('线下见面的地点应该注意什么')
  await expect(page.getByRole('button', { name: '有帮助' })).toBeDisabled()
  await loadError.getByRole('button', { name: '重试' }).click()
  await expect(loadError).toHaveCount(0)
  await expect(page.getByRole('button', { name: '有帮助' })).toBeEnabled()
  await expect(page.locator('.assistant-evidence')).toContainText('E2E 证据商品')
})
