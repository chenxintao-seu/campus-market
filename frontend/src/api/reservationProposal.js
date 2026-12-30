import http from './http'

// Day 16：这些是 Spring Boot 的 JWT 接口，不是 /api/agent 的 FastAPI 接口。
// request_id 在浏览器生成，并且必须同时带上当前登录拦截器注入的 JWT。
function proposalPath(actionId) {
  return `/reservation-proposals/${encodeURIComponent(actionId)}`
}

export async function getReservationProposal(actionId) {
  const response = await http.get(proposalPath(actionId))
  return response.data?.data
}

export async function confirmReservationProposal(actionId, requestId) {
  const response = await http.post(`${proposalPath(actionId)}/confirm`, { requestId })
  return response.data?.data
}

export async function cancelReservationProposal(actionId, requestId) {
  const response = await http.post(`${proposalPath(actionId)}/cancel`, { requestId })
  return response.data?.data
}
