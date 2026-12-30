const STATUS_META = {
  running: { label: '进行中', type: 'warning' },
  success: { label: '成功', type: 'success' },
  empty: { label: '无结果', type: 'info' },
  error: { label: '失败', type: 'danger' },
}

export function toolStatusMeta(status) {
  return STATUS_META[status] || { label: '状态未记录', type: 'info' }
}

function fallbackArgsSummary(args) {
  if (!args || typeof args !== 'object') return ''
  const parts = []
  for (const [key, value] of Object.entries(args)) {
    if (value === null || value === undefined) continue
    let rendered
    if (typeof value === 'string') {
      rendered = value.trim().replace(/\s+/g, ' ')
    } else {
      try {
        rendered = JSON.stringify(value)
      } catch {
        rendered = String(value)
      }
    }
    parts.push(key + '=' + rendered)
  }
  const summary = parts.join('；')
  return summary.length > 120 ? summary.slice(0, 119) + '…' : summary
}

// 后端 tool_trace 是“调用事件 + 返回事件”的扁平列表；按 call_id 配成一次工具调用。
// 只展示参数摘要和结果摘要，不展示模型隐藏思维链。
export function groupToolTrace(trace) {
  const groups = []
  const byCallId = new Map()
  const events = Array.isArray(trace) ? trace : []

  events.forEach((event, index) => {
    if (!event || typeof event !== 'object') return
    const callId = typeof event.call_id === 'string' && event.call_id ? event.call_id : ''
    const isResult = typeof event.result === 'string'
    let group = callId ? byCallId.get(callId) : null
    if (!group) {
      group = {
        key: callId || 'event-' + index,
        tool: typeof event.tool === 'string' && event.tool ? event.tool : '未知工具',
        status: typeof event.status === 'string' && event.status ? event.status : 'unknown',
        argsSummary: '',
        resultSummary: '',
      }
      groups.push(group)
      if (callId) byCallId.set(callId, group)
    }

    if (isResult) {
      group.resultSummary = event.result
      if (typeof event.status === 'string' && event.status) group.status = event.status
    } else {
      if (typeof event.tool === 'string' && event.tool) group.tool = event.tool
      if (typeof event.status === 'string' && event.status) group.status = event.status
      group.argsSummary = typeof event.args_summary === 'string'
        ? event.args_summary
        : fallbackArgsSummary(event.args)
    }
  })

  return groups
}
