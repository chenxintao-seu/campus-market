const HEADING_RE = /^(#{1,6})\s+(.*)$/
const UNORDERED_LIST_RE = /^\s*[-*+]\s+(.*)$/
const ORDERED_LIST_RE = /^\s*\d+[.)]\s+(.*)$/
const QUOTE_RE = /^\s*>\s?(.*)$/
const FENCE_RE = /^(\x60\x60\x60|~~~)/

function safeHref(raw) {
  const value = String(raw || '').trim()
  if (!value || /[\u0000-\u001f\u007f]/.test(value)) return null
  if (value.startsWith('/') && !value.startsWith('//')) {
    return { href: value, external: false }
  }
  try {
    const url = new URL(value)
    if (url.protocol === 'http:' || url.protocol === 'https:') {
      return { href: url.href, external: true }
    }
  } catch {
    // 不是合法绝对 URL，就不生成链接。
  }
  return null
}

export function parseInline(source) {
  const text = String(source ?? '')
  const tokens = []
  let buffer = ''
  let i = 0

  function flushText() {
    if (buffer) {
      tokens.push({ type: 'text', text: buffer })
      buffer = ''
    }
  }

  while (i < text.length) {
    const ch = text[i]
    if (ch === '\n') {
      flushText()
      tokens.push({ type: 'break' })
      i += 1
      continue
    }

    if (ch === '\x60') {
      const end = text.indexOf('\x60', i + 1)
      if (end > i + 1) {
        flushText()
        tokens.push({ type: 'code', text: text.slice(i + 1, end) })
        i = end + 1
        continue
      }
    }

    if (text.startsWith('**', i)) {
      const end = text.indexOf('**', i + 2)
      if (end > i + 2) {
        flushText()
        tokens.push({ type: 'strong', text: text.slice(i + 2, end) })
        i = end + 2
        continue
      }
    }

    if (ch === '[') {
      const closeBracket = text.indexOf(']', i + 1)
      if (closeBracket !== -1 && text[closeBracket + 1] === '(') {
        const closeParen = text.indexOf(')', closeBracket + 2)
        if (closeParen !== -1) {
          const href = safeHref(text.slice(closeBracket + 2, closeParen))
          if (href) {
            flushText()
            tokens.push({
              type: 'link',
              text: text.slice(i + 1, closeBracket),
              href: href.href,
              external: href.external,
            })
            i = closeParen + 1
            continue
          }
        }
      }
    }

    buffer += ch
    i += 1
  }

  flushText()
  return tokens
}

export function parseMarkdown(source) {
  const lines = String(source ?? '').replace(/\r\n?/g, '\n').split('\n')
  const blocks = []
  let paragraph = []

  function flushParagraph() {
    const text = paragraph.join('\n').trim()
    paragraph = []
    if (text) blocks.push({ type: 'paragraph', tokens: parseInline(text) })
  }

  let i = 0
  while (i < lines.length) {
    const line = lines[i]
    const trimmed = line.trim()
    if (!trimmed) {
      flushParagraph()
      i += 1
      continue
    }

    const fence = trimmed.match(FENCE_RE)
    if (fence) {
      flushParagraph()
      const marker = fence[1]
      const codeLines = []
      i += 1
      while (i < lines.length && !lines[i].trim().startsWith(marker)) {
        codeLines.push(lines[i])
        i += 1
      }
      if (i < lines.length) i += 1
      blocks.push({ type: 'code', text: codeLines.join('\n') })
      continue
    }

    const heading = line.match(HEADING_RE)
    if (heading) {
      flushParagraph()
      blocks.push({
        type: 'heading',
        level: heading[1].length,
        tokens: parseInline(heading[2].trim()),
      })
      i += 1
      continue
    }

    const unordered = line.match(UNORDERED_LIST_RE)
    const ordered = line.match(ORDERED_LIST_RE)
    if (unordered || ordered) {
      flushParagraph()
      const matcher = ordered ? ORDERED_LIST_RE : UNORDERED_LIST_RE
      const items = []
      while (i < lines.length) {
        const item = lines[i].match(matcher)
        if (!item) break
        items.push(parseInline(item[1].trim()))
        i += 1
      }
      blocks.push({ type: 'list', ordered: Boolean(ordered), items })
      continue
    }

    if (QUOTE_RE.test(line)) {
      flushParagraph()
      const quoted = []
      while (i < lines.length) {
        const quote = lines[i].match(QUOTE_RE)
        if (!quote) break
        quoted.push(quote[1])
        i += 1
      }
      blocks.push({ type: 'blockquote', tokens: parseInline(quoted.join('\n').trim()) })
      continue
    }

    paragraph.push(line)
    i += 1
  }

  flushParagraph()
  return blocks
}
