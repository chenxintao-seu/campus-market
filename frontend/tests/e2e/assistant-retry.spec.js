import { test, expect } from '@playwright/test'

const CONVERSATION_ID = 'e2e-conversation-0001'
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

const CONVERSATION = {
  conversation_id: CONVERSATION_ID,
  title: 'E2E 端到端会话',
  created_at: '2026-12-30T00:00:00.000000Z',
  updated_at: '2026-12-30T00:00:00.000000Z',
}

const USER = {
  id: 1,
  username: 'e2e_user',
  nickname: 'E2E 用户',
  role: 'USER',
}

function chatSuccess(answer) {
  return {
    status: 200,
    body: {
      answer,
      tool_trace: [
        {
          tool: 'search_items',
          args: { keyword: '自行车' },
          args_summary: 'keyword=自行车',
          call_id: 'call-e2e',
          status: 'success',
        },
        {
          tool: 'search_items',
          result: '找到 1 件商品',
          call_id: 'call-e2e',
          status: 'success',
        },
      ],
      sources: [
        {
          doc_title: '线下见面安全',
          section: '地点与时间',
          source: 'CampusTrade 项目自拟演示知识库（非官方）',
          updated_at: '2026-12-30',
          snippets: [{ chunk_id: 'kb-e2e', text: '选白天、人多、有监控的公共场所。' }],
        },
      ],
      items: [
        {
          id: 276,
          title: 'E2E 测试自行车',
          price: 350,
          status: 1,
          categoryId: 2,
          imageUrl: '',
        },
      ],
    },
  }
}

async function fulfillJson(route, status, payload, extraHeaders = {}) {
  await route.fulfill({
    status,
    headers: { 'content-type': 'application/json; charset=utf-8', ...extraHeaders },
    body: JSON.stringify(payload),
  })
}

/**
 * 装好 localStorage 登录态 + 全量 /api/** mock，打开首页并点开交易助手。
 * respondChat(body, index) 返回 {status, body, headers}；真正的浏览器、Vue、axios 都走真实代码。
 */
async function openAssistant(page, respondChat) {
  const chatRequests = []

  await page.addInitScript(() => {
    try {
      window.localStorage.setItem('campus_market_token', 'e2e-synthetic-token')
      window.localStorage.setItem('campus_market_user', JSON.stringify({
        id: 1, username: 'e2e_user', nickname: 'E2E 用户', role: 'USER',
      }))
    } catch {
      // about:blank 之类的文档没有 localStorage；真正的页面文档会再次执行并成功。
    }
  })

  // 只用 predicate 匹配真正的 /api/ 请求；glob **/api/** 会误伤 Vite 的 /src/api/*.js 模块。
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
      return fulfillJson(route, 200, { conversation_id: CONVERSATION_ID, messages: [] })
    }
    if (method === 'POST' && path === '/api/agent/chat') {
      const body = request.postDataJSON()
      chatRequests.push(body)
      const reply = await respondChat(body, chatRequests.length - 1)
      return fulfillJson(route, reply.status ?? 200, reply.body, reply.headers || {})
    }

    return fulfillJson(route, 404, { detail: 'E2E 未 mock 的请求：' + method + ' ' + path })
  })

  await page.goto('/')
  await page.locator('.assistant-fab').click()
  const textarea = page.locator('.assistant-composer textarea')
  await expect(textarea).toBeEnabled()
  const sendButton = page.locator('.assistant-composer-footer .el-button')
  return { chatRequests, textarea, sendButton }
}

test.describe('交易助手：失败体验与 request_id', () => {
  test('模型超时后点重试复用 request_id，成功显示答案和证据；新消息换新编号', async ({ page }) => {
    const { chatRequests, textarea, sendButton } = await openAssistant(page, (body, index) => {
      if (index === 0) {
        return { status: 504, body: { detail: '模型响应超时，请稍后重试。', code: 'MODEL_TIMEOUT' } }
      }
      if (index === 1) return chatSuccess('重试后的答案：这是来自假模型的真实页面展示。')
      return chatSuccess('新消息的新答案。')
    })

    await textarea.fill('帮我找自行车')
    await sendButton.click()

    const alert = page.locator('.assistant-send-error')
    await expect(alert).toBeVisible()
    await expect(alert).toContainText('模型响应超时')
    const retryButton = alert.getByRole('button', { name: '重试', exact: true })
    await expect(retryButton).toBeVisible()
    await expect(page.locator('.assistant-messages')).not.toContainText('重试后的答案')

    expect(chatRequests).toHaveLength(1)
    const firstId = chatRequests[0].request_id
    expect(firstId).toMatch(UUID_RE)
    expect(chatRequests[0].conversation_id).toBe(CONVERSATION_ID)
    expect(chatRequests[0].message).toBe('帮我找自行车')

    // 没有任何自动重试：停在错误提示，等用户自己点。
    await page.waitForTimeout(400)
    expect(chatRequests).toHaveLength(1)

    await retryButton.click()
    await expect(page.locator('.assistant-messages')).toContainText('重试后的答案')
    expect(chatRequests).toHaveLength(2)
    expect(chatRequests[1].request_id).toBe(firstId)
    expect(chatRequests[1].message).toBe('帮我找自行车')
    await expect(alert).toHaveCount(0)

    const evidence = page.locator('.assistant-evidence')
    await expect(evidence).toContainText('工具调用 1 次')
    await expect(evidence).toContainText('检索来源 1 个')
    await expect(evidence).toContainText('工具查到的商品 1 件')

    await textarea.fill('这是第二条新消息')
    await sendButton.click()
    await expect(page.locator('.assistant-messages')).toContainText('新消息的新答案')
    expect(chatRequests).toHaveLength(3)
    expect(chatRequests[2].message).toBe('这是第二条新消息')
    expect(chatRequests[2].request_id).not.toBe(firstId)
  })

  test('429 显示 Retry-After 秒数并禁用重试；倒计时完不自动发送，手动重试仍复用编号', async ({ page }) => {
    const { chatRequests, textarea, sendButton } = await openAssistant(page, (body, index) => {
      if (index === 0) {
        return {
          status: 429,
          body: { detail: '请求过于频繁，请稍后重试' },
          headers: { 'Retry-After': '2' },
        }
      }
      return chatSuccess('等完秒数后的答案。')
    })

    await textarea.fill('会被限流的问题')
    await sendButton.click()

    const alert = page.locator('.assistant-send-error')
    await expect(alert).toContainText('请在 2 秒后重试')
    await expect(alert).toContainText('还需等待')
    const retryButton = alert.getByRole('button', { name: /重试/ })
    await expect(retryButton).toBeDisabled()
    expect(chatRequests).toHaveLength(1)

    await expect(retryButton).toBeEnabled({ timeout: 6_000 })
    await page.waitForTimeout(300)
    expect(chatRequests).toHaveLength(1)

    await retryButton.click()
    await expect(page.locator('.assistant-messages')).toContainText('等完秒数后的答案')
    expect(chatRequests).toHaveLength(2)
    expect(chatRequests[1].request_id).toBe(chatRequests[0].request_id)
  })

  test('编辑消息后再发送会生成新的 request_id，旧重试按钮消失', async ({ page }) => {
    const { chatRequests, textarea, sendButton } = await openAssistant(page, (body, index) => {
      if (index === 0) {
        return { status: 504, body: { detail: '模型响应超时，请稍后重试。', code: 'MODEL_TIMEOUT' } }
      }
      return chatSuccess('编辑后新请求的答案。')
    })

    await textarea.fill('原始失败消息')
    await sendButton.click()

    const alert = page.locator('.assistant-send-error')
    await expect(alert).toBeVisible()
    const firstId = chatRequests[0].request_id
    await expect(alert.getByRole('button', { name: /重试/ })).toBeVisible()

    await textarea.fill('编辑后的新消息')
    await expect(alert.getByRole('button', { name: /重试/ })).toHaveCount(0)
    await sendButton.click()

    await expect(page.locator('.assistant-messages')).toContainText('编辑后新请求的答案')
    expect(chatRequests).toHaveLength(2)
    expect(chatRequests[1].message).toBe('编辑后的新消息')
    expect(chatRequests[1].request_id).not.toBe(firstId)
    await expect(alert).toHaveCount(0)
  })
})
