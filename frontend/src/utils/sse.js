/**
 * 很小的 SSE 文本解析器（不含网络、Vue、登录态）。
 * 网络 chunk 的边界不等于事件边界：调用方把每次解码出的文本交给 feed，
 * 返回已经完整的事件数组；流结束再调 finish。
 */
export function createSseParser() {
  let buffer = ''
  let eventName = ''
  let dataLines = []
  const output = []

  function dispatch() {
    const name = eventName || 'message'
    const hasData = dataLines.length > 0
    const raw = dataLines.join('\n')
    eventName = ''
    dataLines = []
    if (!hasData) return
    let data
    try {
      data = JSON.parse(raw)
    } catch {
      throw new Error('SSE 数据不是合法 JSON')
    }
    output.push({ event: name, data })
  }

  function processLine(line) {
    if (line === '') {
      dispatch()
      return
    }
    if (line.startsWith(':')) return
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') eventName = value
    else if (field === 'data') dataLines.push(value)
    // id/retry/未知字段按 SSE 规则忽略。
  }

  function feed(chunk = '') {
    buffer += chunk
    let position = 0
    while (position < buffer.length) {
      let lineEnd = position
      while (lineEnd < buffer.length && buffer[lineEnd] !== '\n' && buffer[lineEnd] !== '\r') lineEnd += 1
      if (lineEnd >= buffer.length) break
      // 块末尾单独一个 \r：还不知道下一块是不是 \n，先等一等。
      if (buffer[lineEnd] === '\r' && lineEnd === buffer.length - 1) break
      const line = buffer.slice(position, lineEnd)
      if (buffer[lineEnd] === '\r' && buffer[lineEnd + 1] === '\n') position = lineEnd + 2
      else position = lineEnd + 1
      processLine(line)
    }
    buffer = buffer.slice(position)
    return output.splice(0)
  }

  function finish() {
    if (buffer.length) {
      const rest = buffer.split(/\r\n|\r|\n/)
      buffer = ''
      for (const line of rest) processLine(line)
    }
    dispatch()
    return output.splice(0)
  }

  return { feed, finish }
}
