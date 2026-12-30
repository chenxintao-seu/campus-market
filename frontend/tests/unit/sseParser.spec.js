import { describe, expect, it } from 'vitest'
import { createSseParser } from '../../src/utils/sse.js'

const LF_STREAM = 'event: delta\ndata: {"delta":"你好"}\n\nevent: tool\ndata: {"tool":"search_items","phase":"started"}\n\nevent: done\ndata: {"answer":"你好","message_id":"m1"}\n\n'

function parseAll(text, cuts) {
  const parser = createSseParser()
  const events = []
  let last = 0
  for (const cut of [...cuts, text.length]) {
    events.push(...parser.feed(text.slice(last, cut)))
    last = cut
  }
  events.push(...parser.finish())
  return events
}

describe('createSseParser', () => {
  it('在每一个字符边界切开都能得到相同事件，事件名和 JSON 正确', () => {
    const expected = [
      { event: 'delta', data: { delta: '你好' } },
      { event: 'tool', data: { tool: 'search_items', phase: 'started' } },
      { event: 'done', data: { answer: '你好', message_id: 'm1' } },
    ]
    for (let cut = 0; cut <= LF_STREAM.length; cut += 1) {
      expect(parseAll(LF_STREAM, cut === 0 ? [] : [cut])).toEqual(expected)
    }
    expect(parseAll(LF_STREAM, [])).toEqual(expected)
  })

  it('CRLF 被切成两个块、事件分隔符被切开时仍正确', () => {
    const crlf = LF_STREAM.replace(/\n/g, '\r\n')
    const expected = parseAll(LF_STREAM, [])
    expect(parseAll(crlf, [])).toEqual(expected)
    for (let cut = 0; cut < crlf.length - 1; cut += 1) {
      expect(parseAll(crlf, [cut])).toEqual(expected)
    }
    const events = []
    const parser = createSseParser()
    for (const char of crlf) events.push(...parser.feed(char))
    events.push(...parser.finish())
    expect(events).toEqual(expected)
  })

  it('多行 data 用换行拼接，注释被忽略，无空行结尾在 finish 时补发', () => {
    const parser = createSseParser()
    expect(parser.feed(': keepalive\n\nevent: delta\ndata: {"delta":\ndata: "a"}\n\n')).toEqual([
      { event: 'delta', data: { delta: 'a' } },
    ])
    expect(parser.feed('event: done\ndata: {"answer":"a"}')).toEqual([])
    expect(parser.finish()).toEqual([{ event: 'done', data: { answer: 'a' } }])
  })

  it('data 不是合法 JSON 会报错，不返回半个事件', () => {
    const parser = createSseParser()
    expect(() => parser.feed('event: delta\ndata: {bad json}\n\n')).toThrow('SSE 数据不是合法 JSON')
  })
})
