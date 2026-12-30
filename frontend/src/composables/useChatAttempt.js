import { ref } from 'vue'

function defaultCreateRequestId() {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return globalThis.crypto.randomUUID()
  }
  // 不降级成 Date.now/Math.random：没有安全随机 UUID 就直接报错，避免把假编号当幂等键。
  throw new Error('当前浏览器不支持 crypto.randomUUID()，请升级浏览器或使用 localhost/HTTPS 访问。')
}

export function normalizeItemId(itemId) {
  return Number.isInteger(itemId) && itemId > 0 ? itemId : null
}

/**
 * 管理“一次发送”的 request_id：
 * - beginNew：用户明确开始一条新消息时，生成新 request_id 并清掉旧的重试记录；
 * - rememberFailure：可重试的失败把这次 attempt 留下来；
 * - getRetryAttempt：点“重试”时原样取回，不生成新编号；
 * - clearAttempt：成功、编辑消息或切换上下文时清掉。
 */
export function useChatAttempt(createRequestId = defaultCreateRequestId) {
  const retryAttempt = ref(null)

  function beginNew({ conversationId, message, itemId = null }) {
    retryAttempt.value = null
    return Object.freeze({
      kind: 'send',
      conversationId,
      message,
      itemId: normalizeItemId(itemId),
      requestId: createRequestId(),
    })
  }

  function beginRegenerate({ conversationId, messageId, itemId = null }) {
    retryAttempt.value = null
    return Object.freeze({
      kind: 'regenerate',
      conversationId,
      messageId,
      itemId: normalizeItemId(itemId),
      requestId: createRequestId(),
    })
  }

  function rememberFailure(attempt) {
    retryAttempt.value = attempt || null
  }

  function getRetryAttempt() {
    return retryAttempt.value
  }

  function clearAttempt() {
    retryAttempt.value = null
  }

  return { retryAttempt, beginNew, beginRegenerate, rememberFailure, getRetryAttempt, clearAttempt }
}
