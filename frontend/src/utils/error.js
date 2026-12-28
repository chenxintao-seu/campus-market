export function getBackendErrorMessage(error, fallback) {
  const result = error.response?.data

  if (!result || typeof result.message !== 'string') {
    return fallback
  }

  const details = result.data && typeof result.data === 'object' && !Array.isArray(result.data)
    ? Object.values(result.data)
    : []

  return details.length > 0
    ? `${result.message}：${details.join('；')}`
    : result.message
}
