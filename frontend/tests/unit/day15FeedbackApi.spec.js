import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/api/http', () => ({ default: { get: vi.fn(), put: vi.fn(), post: vi.fn() } }))

import http from '../../src/api/http'
import { getConversationFeedback, saveAnswerFeedback } from '../../src/api/agent.js'
import {
  createKnowledgeDocument,
  getKnowledgeDocument,
  getKnowledgeRebuild,
  getKnowledgeState,
  startKnowledgeRebuild,
  updateKnowledgeDocument,
} from '../../src/api/adminKnowledge.js'

beforeEach(() => vi.clearAllMocks())

describe('Day 15 反馈 API', () => {
  it('读取反馈时按会话编码路径并容错空 items', async () => {
    http.get.mockResolvedValue({ data: { conversation_id: 'conv 1', items: null } })
    const result = await getConversationFeedback('conv 1')
    expect(http.get).toHaveBeenCalledWith('/agent/conversations/conv%201/feedback')
    expect(result).toEqual({ conversationId: 'conv 1', items: [] })
  })

  it('提交反馈用 PUT，messageId 必须编码', async () => {
    const payload = { rating: 'down', category: '引用不对', note: '来源不符' }
    http.put.mockResolvedValue({ data: { message_id: 'msg/1', rating: 'down' } })
    const result = await saveAnswerFeedback('conv 1', 'msg/1', payload)
    expect(http.put).toHaveBeenCalledWith('/agent/conversations/conv%201/feedback/msg%2F1', payload)
    expect(result).toEqual({ message_id: 'msg/1', rating: 'down' })
  })
})

describe('Day 15 管理端知识库 API', () => {
  it('所有调用只走经过 JWT 的 /api 基类 http 实例', async () => {
    http.get.mockResolvedValueOnce({ data: { data: { documents: [] } } })
    http.get.mockResolvedValueOnce({ data: { data: { doc_id: 'kb-01', content: 'text' } } })
    http.post.mockResolvedValueOnce({ data: { data: { doc_id: 'kb-new' } } })
    http.put.mockResolvedValueOnce({ data: { data: { doc_id: 'kb-01' } } })
    http.post.mockResolvedValueOnce({ data: { data: { task_id: 't1', status: 'pending' } } })
    http.get.mockResolvedValueOnce({ data: { data: { task_id: 't1', status: 'done' } } })

    expect(await getKnowledgeState()).toEqual({ documents: [] })
    expect(await getKnowledgeDocument('kb-01')).toEqual({ doc_id: 'kb-01', content: 'text' })
    await createKnowledgeDocument('13-a.md', 'content')
    await updateKnowledgeDocument('kb-01', 'new content')
    await startKnowledgeRebuild()
    await getKnowledgeRebuild('t1')

    expect(http.get.mock.calls[0][0]).toBe('/admin/knowledge/documents')
    expect(http.get.mock.calls[1][0]).toBe('/admin/knowledge/documents/kb-01')
    expect(http.post.mock.calls[0]).toEqual(['/admin/knowledge/documents', { filename: '13-a.md', content: 'content' }, { timeout: 30000 }])
    expect(http.put.mock.calls[0]).toEqual(['/admin/knowledge/documents/kb-01', { content: 'new content' }, { timeout: 30000 }])
    expect(http.post.mock.calls[1][0]).toBe('/admin/knowledge/rebuilds')
    expect(http.get.mock.calls[2][0]).toBe('/admin/knowledge/rebuilds/t1')
  })
})
