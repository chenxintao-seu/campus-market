const DEFAULT_FALLBACK = '请求失败，请稍后重试。'

function result(kind, message, retryable = false, extra = {}) {
  return {
    kind,
    message,
    retryable,
    retryAfterSeconds: extra.retryAfterSeconds ?? null,
    code: extra.code || null,
  }
}

function headerValue(headers, name) {
  if (!headers) return null
  if (typeof headers.get === 'function') {
    const value = headers.get(name)
    if (value !== undefined && value !== null) return value
  }
  if (typeof headers === 'object') {
    const wanted = name.toLowerCase()
    for (const [key, value] of Object.entries(headers)) {
      if (key.toLowerCase() === wanted) return value
    }
  }
  return null
}

// Retry-After 按契约是整数秒；缺失或格式不对就返回 null，不编一个等待时间。
export function readRetryAfterSeconds(headers) {
  const raw = headerValue(headers, 'retry-after')
  if (raw === null || raw === undefined) return null
  const text = String(raw).trim()
  if (!/^\d+$/.test(text)) return null
  const seconds = Number(text)
  return Number.isSafeInteger(seconds) && seconds > 0 ? seconds : null
}

function readDetail(data) {
  if (!data || typeof data !== 'object') return ''
  const detail = data.detail
  if (typeof detail === 'string') return detail.trim()
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === 'string') return item.trim()
        if (item && typeof item.msg === 'string') return item.msg.trim()
        return ''
      })
      .filter(Boolean)
      .join('；')
  }
  if (typeof data.message === 'string') return data.message.trim()
  return ''
}

/**
 * 把 axios 错误归类成页面可直接使用的中文提示。
 * 返回 { kind, message, retryable, retryAfterSeconds, code }。
 */
export function classifyAgentError(error, fallback) {
  const fallbackMessage = typeof fallback === 'string' && fallback.trim()
    ? fallback.trim()
    : DEFAULT_FALLBACK
  const response = error?.response

  if (!response) {
    const errorCode = typeof error?.code === 'string' ? error.code : ''
    if (errorCode === 'ECONNABORTED' || errorCode === 'ETIMEDOUT' || /timeout/i.test(String(error?.message || ''))) {
      return result(
        'timeout',
        '等待回答超时（180 秒）。请求可能仍在服务端处理，请稍后点“重试”，会沿用同一 request_id。',
        true,
      )
    }
    return result(
      'unreachable',
      '无法连接交易助手服务。请确认 agent-service 已在 8000 端口启动，并检查网络后重试。',
      true,
    )
  }

  const status = Number(response.status) || 0
  const data = response.data
  const code = data && typeof data === 'object' && typeof data.code === 'string' ? data.code : ''
  const detail = readDetail(data)
  const retryAfterSeconds = readRetryAfterSeconds(response.headers)

  if (status === 401) {
    return result('unauthorized', detail || '登录已失效，请重新登录。', false, { code })
  }
  if (status === 429) {
    return result(
      'rate_limited',
      retryAfterSeconds
        ? '请求过于频繁，请在 ' + retryAfterSeconds + ' 秒后重试。'
        : (detail || '请求过于频繁，请稍后重试。'),
      true,
      { retryAfterSeconds, code },
    )
  }

  if (code === 'MODEL_TIMEOUT') {
    return result('model_timeout', detail || '模型响应超时，请稍后重试。', true, { code })
  }
  if (code.startsWith('MODEL_')) {
    return result('model_error', detail || '模型服务暂时不可用，请稍后重试。', true, { code })
  }
  if (code === 'IDEMPOTENCY_IN_PROGRESS') {
    return result('idempotency_pending', detail || '相同请求正在处理中，请稍后重试。', true, { code })
  }
  if (code === 'IDEMPOTENCY_MISMATCH') {
    return result(
      'idempotency_mismatch',
      detail || '同一 request_id 已用于不同的请求内容，请重新发送。',
      false,
      { code },
    )
  }
  if (code === 'IDEMPOTENCY_UNAVAILABLE') {
    return result('idempotency_unavailable', detail || '幂等保护服务暂不可用，请稍后重试。', true, { code })
  }
  if (code === 'REGENERATE_NOT_LATEST') {
    return result('regenerate_not_latest', detail || '只能重新生成当前最后一条助手回答。', false, { code })
  }

  if (status === 404) {
    if (detail.includes('商品')) {
      return result('item_not_found', '商品不存在或已被删除，请清除当前商品上下文后再发送。', false, { code })
    }
    if (detail.includes('会话')) {
      return result('conversation_not_found', '会话不存在或已被删除，请刷新会话列表或新建会话。', false, { code })
    }
    return result('not_found', detail || '请求的内容不存在。', false, { code })
  }

  if (status === 422 || status === 400) {
    return result(
      'validation',
      detail ? '请求内容不符合要求：' + detail : '请求内容不符合要求，请修改后重试。',
      false,
      { code },
    )
  }

  if (status === 503) {
    if (detail.includes('限流服务')) {
      return result('rate_limit_unavailable', detail || '请求频率保护服务暂不可用，请稍后重试。', true, { code })
    }
    if (detail.includes('查询失败') || detail.includes('连不上后端')) {
      return result('item_service_unavailable', detail || '暂时无法读取商品信息，请稍后重试。', true, { code })
    }
    return result('service_unavailable', detail || '服务暂时不可用，请稍后重试。', true, { code })
  }

  if (status === 403) {
    return result('forbidden', detail || '没有权限执行该操作。', false, { code })
  }

  if (status >= 500) {
    if (!detail) {
      return result(
        'unreachable',
        '交易助手服务暂时不可用。请确认 agent-service 已在 8000 端口启动，然后重试。',
        true,
        { code },
      )
    }
    return result('server_error', detail, true, { code })
  }

  return result('unknown', detail || fallbackMessage, status >= 500, { code })
}
