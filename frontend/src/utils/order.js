const ORDER_STATUS_META = {
  0: { label: '待确认', type: 'warning' },
  1: { label: '待交付（历史）', type: 'info' },
  2: { label: '已完成', type: 'success' },
  3: { label: '已取消', type: 'info' },
}

export function orderStatusMeta(status) {
  return ORDER_STATUS_META[status] || { label: '未知状态', type: 'info' }
}

export function formatDateTime(value) {
  if (!value) return '--'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}
