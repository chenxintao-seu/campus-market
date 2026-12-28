const STATUS_META = {
  1: { label: '在售', type: 'success' },
  2: { label: '已售出', type: 'info' },
  3: { label: '已下架', type: 'warning' },
  4: { label: '已预约', type: 'primary' },
}

export function itemStatusMeta(status) {
  return STATUS_META[status] || { label: '未知状态', type: 'info' }
}

export function formatPrice(price) {
  const number = Number(price)
  return Number.isFinite(number) ? `¥${number.toFixed(2)}` : `¥${price ?? '--'}`
}
