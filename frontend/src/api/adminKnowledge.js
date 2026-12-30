import http from './http'

const BASE = '/admin/knowledge'

export async function getKnowledgeState() {
  const response = await http.get(BASE + '/documents', { timeout: 30000 })
  return response.data.data
}

export async function getKnowledgeDocument(docId) {
  const response = await http.get(BASE + '/documents/' + encodeURIComponent(docId), { timeout: 30000 })
  return response.data.data
}

export async function createKnowledgeDocument(filename, content) {
  const response = await http.post(BASE + '/documents', { filename, content }, { timeout: 30000 })
  return response.data.data
}

export async function updateKnowledgeDocument(docId, content) {
  const response = await http.put(
    BASE + '/documents/' + encodeURIComponent(docId),
    { content },
    { timeout: 30000 },
  )
  return response.data.data
}

export async function startKnowledgeRebuild() {
  const response = await http.post(BASE + '/rebuilds', {}, { timeout: 30000 })
  return response.data.data
}

export async function getKnowledgeRebuild(taskId) {
  const response = await http.get(BASE + '/rebuilds/' + encodeURIComponent(taskId), { timeout: 30000 })
  return response.data.data
}
