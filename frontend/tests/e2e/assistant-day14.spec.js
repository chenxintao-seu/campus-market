import { test, expect } from '@playwright/test'

const CONVERSATION_ID = 'e2e-day14-conversation-0001'
const CONVERSATION = {
  conversation_id: CONVERSATION_ID,
  title: 'Day14 流式 E2E',
  created_at: '2026-12-30T00:00:00.000000Z',
  updated_at: '2026-12-30T00:00:00.000000Z',
}
const USER = { id: 1, username: 'e2e_user', nickname: 'E2E 用户', role: 'USER' }
const EMPTY_CONTEXT = {
  conversation_id: CONVERSATION_ID, context_item_id: null, available: false, item: null,
}
const CONTEXT_ITEM = {
  conversation_id: CONVERSATION_ID,
  context_item_id: 507,
  available: true,
  item: {
    id: 507, title: 'E2E 上下文商品', price: 12.5, status: 1,
    categoryId: 2, imageUrl: '',
  },
}

function sse(event, data) {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`
}

async function fulfillJson(route, status, payload, extraHeaders = {}) {
  await route.fulfill({
    status,
    headers: { 'content-type': 'application/json; charset=utf-8', ...extraHeaders },
    body: JSON.stringify(payload),
  })
}

async function installStreamFetch(page) {
  await page.addInitScript(() => {
    try {
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { writeText: async (text) => { window.__copiedText = text } },
      })
    } catch { /* 测试也可用真实剪贴板；此处只记录调用文本 */ }
    window.__copiedText = ''
    window.__agentTest = {
      streams: [],
      send(text) {
        const record = this.streams[this.streams.length - 1]
        if (!record) throw new Error('没有流式请求')
        record.controller.enqueue(new TextEncoder().encode(text))
      },
    }
    const realFetch = window.fetch.bind(window)
    window.fetch = async (input, init = {}) => {
      const url = typeof input === 'string' ? input : (input?.url || '')
      const isStream = url.includes('/api/agent/chat/stream')
        || url.includes('/api/agent/chat/regenerate/stream')
      if (!isStream) return realFetch(input, init)
      const record = { url, body: init.body ? JSON.parse(init.body) : null, aborted: false }
      const stream = new ReadableStream({
        start(controller) {
          record.controller = controller
          const fail = () => {
            record.aborted = true
            try { controller.error(new DOMException('Aborted', 'AbortError')) } catch { /* already closed */ }
          }
          if (init.signal?.aborted) fail()
          else init.signal?.addEventListener('abort', fail, { once: true })
        },
      })
      window.__agentTest.streams.push(record)
      return new Response(stream, {
        status: 200,
        headers: { 'Content-Type': 'text/event-stream; charset=utf-8' },
      })
    }
  })
}

async function setupRoutes(page, { messages = [], context = EMPTY_CONTEXT, messagesForUrl = null } = {}) {
  let currentContext = context
  await page.addInitScript(() => {
    try {
      window.localStorage.setItem('campus_market_token', 'e2e-synthetic-token')
      window.localStorage.setItem('campus_market_user', JSON.stringify({
        id: 1, username: 'e2e_user', nickname: 'E2E 用户', role: 'USER',
      }))
    } catch { /* about:blank 没有 localStorage */ }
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
    if (path === `/api/agent/conversations/${CONVERSATION_ID}/messages` && method === 'GET') {
      if (messagesForUrl) return fulfillJson(route, 200, messagesForUrl(url.searchParams))
      return fulfillJson(route, 200, { conversation_id: CONVERSATION_ID, messages, next_cursor: null })
    }
    if (path === `/api/agent/conversations/${CONVERSATION_ID}/context` && method === 'GET') {
      return fulfillJson(route, 200, currentContext)
    }
    if (path === `/api/agent/conversations/${CONVERSATION_ID}/context` && method === 'DELETE') {
      currentContext = EMPTY_CONTEXT
      return fulfillJson(route, 200, EMPTY_CONTEXT)
    }
    return fulfillJson(route, 404, { detail: 'Day14 E2E 未 mock：' + method + ' ' + path })
  })
}

async function openAssistant(page) {
  await page.goto('/')
  await page.locator('.assistant-fab').click()
  const textarea = page.locator('.assistant-composer textarea')
  await expect(textarea).toBeEnabled()
  return textarea
}

test('流式重新生成：增量/工具进度、复制、无新 user、旧回答被替换', async ({ page }) => {
  const oldMessages = [
    { role: 'user', content: '旧的提问', message_id: 'user-old' },
    {
      role: 'assistant', content: '旧的回答', message_id: 'assistant-old',
      tool_trace: [], sources: [], items: [],
    },
  ]
  await installStreamFetch(page)
  await setupRoutes(page, { messages: oldMessages, context: CONTEXT_ITEM })
  const textarea = await openAssistant(page)
  const messages = page.locator('.assistant-messages')
  await expect(messages).toContainText('旧的回答')
  await expect(page.locator('.assistant-context')).toContainText('当前咨询商品')
  await expect(page.locator('.assistant-context')).toContainText('E2E 上下文商品')

  await page.getByRole('button', { name: '复制回答', exact: true }).click()
  await expect.poll(() => page.evaluate(() => window.__copiedText)).toBe('旧的回答')

  await page.getByRole('button', { name: '重新生成回答', exact: true }).click()
  await expect(page.locator('.assistant-streaming-label')).toContainText('重新生成中')
  await page.waitForFunction(() => window.__agentTest.streams.length === 1)
  const requestBody = await page.evaluate(() => window.__agentTest.streams[0].body)
  expect(requestBody).toMatchObject({
    conversation_id: CONVERSATION_ID, message_id: 'assistant-old', item_id: 507,
  })
  expect(requestBody).not.toHaveProperty('message')
  expect(requestBody.request_id).toBeTruthy()

  await page.evaluate((text) => window.__agentTest.send(text), sse('delta', { delta: '新回答' }))
  await expect(messages).toContainText('新回答')
  await expect(page.locator('.assistant-streaming-label')).toContainText('重新生成中')
  await page.evaluate((text) => window.__agentTest.send(text),
    sse('tool', { call_id: 'call-e2e', tool: 'search_items', phase: 'started', status: 'running', args_summary: 'keyword=自行车' })
    + sse('tool', { call_id: 'call-e2e', tool: 'search_items', phase: 'finished', status: 'success', args_summary: 'keyword=自行车', result_summary: '找到 1 件商品' }),
  )
  await expect(page.locator('.assistant-evidence-summary')).toContainText('工具调用 1 次')
  await page.getByText('工具调用 1 次').click()
  await expect(page.locator('.assistant-tool-list')).toContainText('keyword=自行车')

  const finalTrace = [
    { tool: 'search_items', args: { keyword: '自行车' }, args_summary: 'keyword=自行车', call_id: 'call-e2e', status: 'success' },
    { tool: 'search_items', result: '找到 1 件商品', call_id: 'call-e2e', status: 'success' },
  ]
  await page.evaluate((text) => window.__agentTest.send(text),
    sse('evidence', { sources: [], items: [] })
    + sse('done', {
      answer: '这是重新生成的新回答。', tool_trace: finalTrace, sources: [], items: [],
      message_id: 'assistant-new', replaced_message_id: 'assistant-old',
    }),
  )
  await expect(messages).toContainText('这是重新生成的新回答。')
  await expect(messages).not.toContainText('旧的回答')
  await expect(page.locator('.assistant-streaming-label')).toHaveCount(0)
  await expect(page.locator('.assistant-message--user')).toHaveCount(1)
  await expect(page.locator('.assistant-message--assistant')).toHaveCount(1)
  await expect(page.getByRole('button', { name: '重新生成回答', exact: true })).toBeVisible()
  expect(await page.evaluate(() => window.__agentTest.streams[0].aborted)).toBe(false)
  await expect(textarea).toBeEnabled()

  await page.locator('.assistant-context-clear').click()
  await expect(page.locator('.assistant-context')).toHaveCount(0)
})

test('生成中可点停止：AbortController 生效，保留同一 request_id 可手动重试', async ({ page }) => {
  await installStreamFetch(page)
  await setupRoutes(page, { messages: [] })
  const textarea = await openAssistant(page)
  const messages = page.locator('.assistant-messages')
  await textarea.fill('会停止的问题')
  await page.locator('.assistant-composer-footer .el-button').click()
  await page.waitForFunction(() => window.__agentTest.streams.length === 1)
  const firstRequestBody = await page.evaluate(() => window.__agentTest.streams[0].body)
  await page.evaluate((text) => window.__agentTest.send(text), sse('delta', { delta: '部分回答' }))
  await expect(messages).toContainText('部分回答')
  await expect(page.locator('.assistant-streaming-label')).toContainText('生成中')
  await expect(page.getByRole('button', { name: '停止生成', exact: true })).toBeVisible()

  await page.getByRole('button', { name: '停止生成', exact: true }).click()
  await expect.poll(() => page.evaluate(() => window.__agentTest.streams[0].aborted)).toBe(true)
  const alert = page.locator('.assistant-send-error')
  await expect(alert).toContainText('已停止生成')
  await expect(alert.getByRole('button', { name: '重试', exact: true })).toBeVisible()
  await expect(messages).not.toContainText('部分回答')
  await expect(messages).not.toContainText('会停止的问题')
  await expect(textarea).toBeEnabled()

  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await page.waitForFunction(() => window.__agentTest.streams.length === 2)
  const retryRequestBody = await page.evaluate(() => window.__agentTest.streams[1].body)
  expect(retryRequestBody.request_id).toBe(firstRequestBody.request_id)
  await page.evaluate((text) => window.__agentTest.send(text),
    sse('delta', { delta: '重试成功回答' }) + sse('done', {
      answer: '重试成功回答', tool_trace: [], sources: [], items: [], message_id: 'assistant-retry-ok',
    }),
  )
  await expect(messages).toContainText('重试成功回答')
  await expect(alert).toHaveCount(0)
  await expect(page.locator('.assistant-message--user')).toHaveCount(1)
  await expect(page.getByRole('button', { name: '重新生成回答', exact: true })).toBeVisible()
})

test('历史分页：顶部加载更早消息不重复，并在插入后保持滚动位置', async ({ page }) => {
  const allMessages = []
  for (let index = 0; index < 30; index += 1) {
    const role = index % 2 === 0 ? 'user' : 'assistant'
    allMessages.push({
      role, message_id: 'msg-' + index,
      content: '第 ' + index + ' 条：' + '这是一段足够长的历史内容，用来让消息列表可以滚动。'.repeat(4),
      ...(role === 'assistant' ? { tool_trace: [], sources: [], items: [] } : {}),
    })
  }
  await setupRoutes(page, {
    messagesForUrl(params) {
      if (params.get('cursor') === 'older-cursor-1') {
        expect(params.get('limit')).toBe('20')
        return { conversation_id: CONVERSATION_ID, messages: allMessages.slice(0, 10), next_cursor: null }
      }
      return {
        conversation_id: CONVERSATION_ID,
        messages: allMessages.slice(10),
        next_cursor: 'older-cursor-1',
      }
    },
  })
  const textarea = await openAssistant(page)
  const messageList = page.locator('.assistant-messages')
  await expect(messageList.locator('.assistant-message')).toHaveCount(20)
  await expect(textarea).toBeEnabled()
  const olderButton = page.locator('.assistant-load-older button')
  await expect(olderButton).toBeVisible()
  await olderButton.scrollIntoViewIfNeeded()
  await page.waitForTimeout(80)
  const before = await messageList.evaluate((el) => ({
    top: el.scrollTop, height: el.scrollHeight, clientHeight: el.clientHeight,
  }))
  expect(before.height).toBeGreaterThan(before.clientHeight)
  await olderButton.click()
  await expect(messageList.locator('.assistant-message')).toHaveCount(30)
  await expect(page.locator('.assistant-load-older')).toHaveCount(0)
  const after = await messageList.evaluate((el) => ({
    top: el.scrollTop, height: el.scrollHeight, clientHeight: el.clientHeight,
  }))
  expect(after.height).toBeGreaterThan(before.height)
  expect(Math.abs((after.top - before.top) - (after.height - before.height))).toBeLessThanOrEqual(4)
  await expect(messageList).toContainText('第 0 条：')
})
