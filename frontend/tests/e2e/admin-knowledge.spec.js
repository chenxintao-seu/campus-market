import { test, expect } from '@playwright/test'

const ADMIN_USER = { id: 1, username: 'e2e_admin', nickname: '知识库验收管理员', role: 'ADMIN' }
const DOC_ID = 'kb-e2e-01'
const VALID_CONTENT = [
  '---',
  'doc_id: "kb-e2e-01"',
  'title: "E2E 蓝鲸规则"',
  'source: "CampusTrade E2E 测试夹具（非官方）"',
  'category: "测试"',
  'updated_at: "2026-12-30"',
  'demo_only: true',
  '---',
  '',
  '# E2E 蓝鲸规则',
  '',
  '## 蓝鲸测试时限',
  '- 蓝鲸测试必须在 30 分钟内完成。',
].join('\n')

async function fulfillJson(route, status, payload) {
  await route.fulfill({
    status,
    headers: { 'content-type': 'application/json; charset=utf-8' },
    body: JSON.stringify(payload),
  })
}

function result(data) {
  return { code: 0, message: '成功', data }
}

function resultError(code, message) {
  return { code, message, data: null }
}

async function installAdminRoutes(page, { failRebuild = false } = {}) {
  const initialDoc = {
    doc_id: 'kb-01', filename: '01-platform-rules-overview.md', title: '平台规则总览',
    category: '平台规则', source: 'CampusTrade 项目自拟演示知识库（非官方）',
    document_updated_at: '2026-12-29', revision: 1, published_revision: 1, pending: false,
    saved_at: '2026-12-30T00:00:00.000000Z', size_bytes: 1900,
  }
  const state = {
    docs: [initialDoc],
    contentById: new Map([['kb-01', '---\ndoc_id: "kb-01"\n---\n# 平台规则总览\n## 原规则\n- 旧内容']]),
    latestTask: null,
    activeTaskId: null,
    pollCount: 0,
    failRebuild,
    index: { last_task_id: null, built_at: null, doc_count: null, chunk_count: null },
    createPayloads: [],
    uploadCalls: 0,
  }

  function statePayload() {
    return {
      documents: state.docs,
      doc_count: state.docs.length,
      pending_count: state.docs.filter((doc) => doc.pending).length,
      active_task_id: state.activeTaskId,
      latest_task: state.latestTask,
      index: state.index,
    }
  }

  function makeTask(status, message, current, total, error = '') {
    return {
      task_id: 'kbt_e2e_1', status, progress_current: current, progress_total: total,
      message, error, created_at: '2026-12-30T00:00:00.000000Z',
      started_at: '2026-12-30T00:00:01.000000Z', finished_at: null,
      doc_count: state.docs.length, chunk_count: total,
    }
  }

  await page.addInitScript((user) => {
    try {
      window.localStorage.setItem('campus_market_token', 'e2e-synthetic-admin-token')
      window.localStorage.setItem('campus_market_user', JSON.stringify(user))
    } catch { /* 初始化文档没有 localStorage */ }
  }, ADMIN_USER)

  await page.route((url) => url.pathname.startsWith('/api/'), async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname
    const method = request.method()
    if (method === 'GET' && path === '/api/user/me') return fulfillJson(route, 200, result(ADMIN_USER))
    if (method === 'GET' && path === '/api/categories') return fulfillJson(route, 200, result([]))
    if (method === 'GET' && path === '/api/items') return fulfillJson(route, 200, result({ records: [], total: 0 }))
    if (method === 'GET' && path === '/api/admin/users') return fulfillJson(route, 200, result([]))
    if (method === 'GET' && path === '/api/admin/items') return fulfillJson(route, 200, result({ records: [], total: 0 }))
    if (method === 'GET' && path === '/api/admin/knowledge/documents') {
      return fulfillJson(route, 200, result(statePayload()))
    }
    if (method === 'GET' && path.startsWith('/api/admin/knowledge/documents/')) {
      const docId = decodeURIComponent(path.split('/').pop())
      const doc = state.docs.find((candidate) => candidate.doc_id === docId)
      if (!doc) return fulfillJson(route, 404, resultError(40401, '知识库文档不存在'))
      return fulfillJson(route, 200, result({ ...doc, content: state.contentById.get(docId) || '' }))
    }
    if (method === 'POST' && path === '/api/admin/knowledge/documents') {
      state.uploadCalls += 1
      const payload = request.postDataJSON()
      state.createPayloads.push(payload)
      if (!payload.content.includes('doc_id:') || !payload.content.trim().startsWith('---')) {
        return fulfillJson(route, 422, resultError(42202, 'Markdown 不符合约定：doc_id 必须是非空字符串'))
      }
      if (state.docs.some((doc) => doc.doc_id === DOC_ID)) {
        return fulfillJson(route, 409, resultError(40902, '已经存在相同 doc_id 的文档，请使用另一个 doc_id。'))
      }
      const doc = {
        doc_id: DOC_ID, filename: payload.filename, title: 'E2E 蓝鲸规则', category: '测试',
        source: 'CampusTrade E2E 测试夹具（非官方）', document_updated_at: '2026-12-30',
        revision: 1, published_revision: null, pending: true,
        saved_at: '2026-12-30T00:00:02.000000Z', size_bytes: payload.content.length,
      }
      state.docs.push(doc)
      state.contentById.set(DOC_ID, payload.content)
      return fulfillJson(route, 201, result({ ...doc, content: payload.content }))
    }
    if (method === 'PUT' && path.startsWith('/api/admin/knowledge/documents/')) {
      const docId = decodeURIComponent(path.split('/').pop())
      const doc = state.docs.find((candidate) => candidate.doc_id === docId)
      if (!doc) return fulfillJson(route, 404, resultError(40401, '知识库文档不存在'))
      const payload = request.postDataJSON()
      doc.revision += 1
      doc.pending = doc.revision !== doc.published_revision
      doc.saved_at = '2026-12-30T00:00:03.000000Z'
      state.contentById.set(docId, payload.content)
      return fulfillJson(route, 200, result({ ...doc, content: payload.content }))
    }
    if (method === 'POST' && path === '/api/admin/knowledge/rebuilds') {
      if (state.activeTaskId) return fulfillJson(route, 409, resultError(40902, '已有知识库重建任务正在进行，请等待完成或失败。'))
      state.pollCount = 0
      state.activeTaskId = 'kbt_e2e_1'
      state.latestTask = makeTask('pending', '已排队，等待后台线程…', 0, 0)
      return fulfillJson(route, 202, result(state.latestTask))
    }
    if (method === 'GET' && path === '/api/admin/knowledge/rebuilds/kbt_e2e_1') {
      state.pollCount += 1
      const steps = state.failRebuild
        ? [
            { status: 'validating', message: '正在校验暂存文档…', current: 0, total: 0 },
            { status: 'failed', message: '重建失败，旧索引仍在使用。', current: 0, total: 0, error: 'RuntimeError: 模拟 embedding 故障' },
          ]
        : [
            { status: 'validating', message: '正在校验暂存文档…', current: 0, total: 0 },
            { status: 'embedding', message: '正在生成向量：2/6', current: 2, total: 6 },
            { status: 'swapping', message: '候选索引已校验，正在原子切换…', current: 6, total: 6 },
            { status: 'done', message: '重建完成，新索引已经生效。', current: 6, total: 6 },
          ]
      const step = steps[Math.min(state.pollCount - 1, steps.length - 1)]
      state.latestTask = { ...makeTask(step.status, step.message, step.current, step.total, step.error || ''), chunk_count: 6 }
      if (step.status === 'done') {
        state.activeTaskId = null
        state.latestTask.finished_at = '2026-12-30T00:00:06.000000Z'
        for (const doc of state.docs) {
          doc.published_revision = doc.revision
          doc.pending = false
        }
        state.index = {
          last_task_id: 'kbt_e2e_1', built_at: '2026-12-30T00:00:06.000000Z',
          doc_count: state.docs.length, chunk_count: 6,
        }
      } else if (step.status === 'failed') {
        state.activeTaskId = null
        state.latestTask.finished_at = '2026-12-30T00:00:06.000000Z'
      }
      return fulfillJson(route, 200, result(state.latestTask))
    }
    return fulfillJson(route, 404, { detail: 'Day15 知识库 E2E 未 mock：' + method + ' ' + path })
  })
  return state
}

async function openKnowledgeTab(page) {
  await page.goto('/admin')
  await expect(page.locator('.page-title')).toHaveText('管理后台')
  const tab = page.getByRole('tab', { name: '知识库', exact: true })
  await expect(tab).toBeVisible()
  await tab.click()
  await expect(page.locator('.knowledge-panel')).toBeVisible()
  await expect(page.locator('.knowledge-panel')).toContainText('平台规则总览')
}

test('知识库：暂存上传校验→待重建→进度→成功上线，编辑修改仍先进入暂存', async ({ page }) => {
  const state = await installAdminRoutes(page)
  await openKnowledgeTab(page)
  await expect(page.locator('.knowledge-summary')).toContainText('共 1 篇文档')
  await expect(page.locator('.knowledge-summary')).toContainText('尚未通过管理端重建')

  await page.getByRole('button', { name: '上传 Markdown', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  await dialog.getByPlaceholder('例如 13-new-topic.md').fill('13-e2e-whale.md')
  await dialog.getByRole('textbox', { name: 'Markdown 内容' }).fill('没有 frontmatter')
  await dialog.getByRole('button', { name: '保存到暂存区' }).click()
  await expect(dialog.locator('.knowledge-editor-error')).toContainText('doc_id')
  await expect(dialog).toBeVisible()

  await dialog.getByRole('textbox', { name: 'Markdown 内容' }).fill(VALID_CONTENT)
  await dialog.getByRole('button', { name: '保存到暂存区' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(page.locator('.knowledge-panel')).toContainText('E2E 蓝鲸规则')
  await expect(page.locator('.knowledge-panel')).toContainText('待重建 1 篇')
  const newRow = page.locator('.el-table__row').filter({ hasText: 'E2E 蓝鲸规则' })
  await expect(newRow).toContainText('待重建')
  expect(state.createPayloads[1]).toMatchObject({ filename: '13-e2e-whale.md', content: VALID_CONTENT })

  await page.getByRole('button', { name: '重建索引', exact: true }).click()
  await page.getByRole('button', { name: '开始重建', exact: true }).click()
  const task = page.locator('.knowledge-task')
  await expect(task).toContainText('生成向量中', { timeout: 6000 })
  await expect(task).toContainText('向量进度：2 / 6')
  await expect(task).toContainText('重建完成', { timeout: 10000 })
  await expect(page.locator('.knowledge-summary')).toContainText('待重建 0 篇')
  await expect(page.locator('.knowledge-summary')).toContainText('已上线：2 篇文档，6 个块')
  await expect(newRow).toContainText('已上线')
  expect(state.pollCount).toBeGreaterThanOrEqual(3)

  await newRow.getByRole('button', { name: '编辑 Markdown' }).click()
  const editDialog = page.getByRole('dialog')
  const editor = editDialog.getByRole('textbox', { name: 'Markdown 内容' })
  await expect(editor).toHaveValue(VALID_CONTENT)
  await editor.fill(VALID_CONTENT.replace('30 分钟', '45 分钟'))
  await editDialog.getByRole('button', { name: '保存到暂存区' }).click()
  await expect(editDialog).toHaveCount(0)
  await expect(page.locator('.knowledge-summary')).toContainText('待重建 1 篇')
  await expect(newRow).toContainText('待重建')
  await expect(page.locator('.knowledge-panel')).toContainText('E2E 蓝鲸规则')
  expect(state.docs.find((doc) => doc.doc_id === DOC_ID).revision).toBe(2)
})

test('知识库：重建失败显示失败阶段并强调旧索引仍在使用，文档保持待重建', async ({ page }) => {
  const state = await installAdminRoutes(page, { failRebuild: true })
  state.docs.push({
    doc_id: DOC_ID, filename: '13-e2e-whale.md', title: 'E2E 蓝鲸规则', category: '测试',
    source: 'CampusTrade E2E 测试夹具（非官方）', document_updated_at: '2026-12-30',
    revision: 1, published_revision: null, pending: true,
    saved_at: '2026-12-30T00:00:00.000000Z', size_bytes: 300,
  })
  state.contentById.set(DOC_ID, VALID_CONTENT)
  await openKnowledgeTab(page)
  await expect(page.locator('.knowledge-summary')).toContainText('待重建 1 篇')
  await page.getByRole('button', { name: '重建索引', exact: true }).click()
  await page.getByRole('button', { name: '开始重建', exact: true }).click()
  const task = page.locator('.knowledge-task')
  await expect(task).toContainText('重建失败', { timeout: 6000 })
  await expect(task).toContainText('模拟 embedding 故障')
  await expect(task).toContainText('旧索引仍在使用')
  await expect(page.locator('.knowledge-summary')).toContainText('待重建 1 篇')
  await expect(page.locator('.el-table__row').filter({ hasText: 'E2E 蓝鲸规则' })).toContainText('待重建')
  await expect(page.locator('.el-table__row').filter({ hasText: '平台规则总览' })).toContainText('已上线')
})
