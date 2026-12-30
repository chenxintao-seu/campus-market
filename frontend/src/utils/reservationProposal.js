// Day 16 纯函数：确认卡只做展示/禁用按钮的客户端判断，最终是否有效永远以后端为准。
export const PROPOSAL_STATUS_LABELS = {
  pending: '待确认',
  confirmed: '已确认',
  cancelled: '已取消',
  expired: '已过期',
  failed: '确认失败',
}

export const ORDER_STATUS_LABELS = {
  0: '待卖家确认',
  1: '待交付（历史状态）',
  2: '已完成',
  3: '已取消',
}

export function proposalStatusLabel(status) {
  return PROPOSAL_STATUS_LABELS[status] || '未知状态'
}

export function orderStatusLabel(status) {
  return ORDER_STATUS_LABELS[status] || '状态未知'
}

export function proposalExpiresAtMs(proposal) {
  if (Number.isFinite(proposal?.expiresAtEpochMs)) return proposal.expiresAtEpochMs
  const parsed = Date.parse(proposal?.expiresAt || '')
  return Number.isFinite(parsed) ? parsed : null
}

export function isProposalExpired(proposal, nowMs = Date.now()) {
  if (proposal?.status !== 'pending') return false
  const expiresAt = proposalExpiresAtMs(proposal)
  return expiresAt !== null && nowMs >= expiresAt
}

export function proposalRemainingLabel(proposal, nowMs = Date.now()) {
  const expiresAt = proposalExpiresAtMs(proposal)
  if (expiresAt === null) return ''
  const seconds = Math.max(0, Math.ceil((expiresAt - nowMs) / 1000))
  const minutes = Math.floor(seconds / 60)
  const rest = seconds % 60
  return String(minutes).padStart(2, '0') + ':' + String(rest).padStart(2, '0')
}

export function createProposalRequestId() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID()
  return 'proposal-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 14)
}

export function proposalErrorMessage(error, fallback = '操作失败，请稍后重试。') {
  const data = error?.response?.data
  if (typeof data?.message === 'string' && data.message.trim()) return data.message.trim()
  if (typeof data?.detail === 'string' && data.detail.trim()) return data.detail.trim()
  if (error?.response?.status === 401) return '登录已失效，请重新登录。'
  if (error?.code === 'ECONNABORTED') return '请求超时，请稍后重试。'
  if (!error?.response) return '网络异常，请检查网络后重试。'
  return fallback
}
