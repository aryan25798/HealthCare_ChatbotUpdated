import { Fragment } from 'react'

function renderInline(text: string): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|\*[^*]+\*)/g)
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-charcoal dark:text-[#F3F2EE]">
          {part.slice(2, -2)}
        </strong>
      )
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return (
        <em key={idx} className="italic text-charcoal-muted dark:text-[#C5CAC6]">
          {part.slice(1, -1)}
        </em>
      )
    }
    return <Fragment key={idx}>{part}</Fragment>
  })
}

export function MarkdownText({
  content,
  className = '',
}: {
  content: string
  className?: string
}) {
  if (!content) return null
  const lines = content.split('\n')
  const blocks: Array<
    | { type: 'p'; lines: string[] }
    | { type: 'ul'; items: string[] }
    | { type: 'ol'; items: string[] }
  > = []

  for (const rawLine of lines) {
    const trimmed = rawLine.trim()
    if (!trimmed) {
      continue
    }
    if (/^[-•]\s+/.test(trimmed)) {
      const itemText = trimmed.replace(/^[-•]\s+/, '')
      const prev = blocks[blocks.length - 1]
      if (prev && prev.type === 'ul') {
        prev.items.push(itemText)
      } else {
        blocks.push({ type: 'ul', items: [itemText] })
      }
      continue
    }
    if (/^\d+\.\s+/.test(trimmed)) {
      const itemText = trimmed.replace(/^\d+\.\s+/, '')
      const prev = blocks[blocks.length - 1]
      if (prev && prev.type === 'ol') {
        prev.items.push(itemText)
      } else {
        blocks.push({ type: 'ol', items: [itemText] })
      }
      continue
    }

    const prev = blocks[blocks.length - 1]
    if (prev && prev.type === 'p') {
      prev.lines.push(trimmed)
    } else {
      blocks.push({ type: 'p', lines: [trimmed] })
    }
  }

  return (
    <div
      className={`space-y-3 text-[15px] leading-[1.68] text-charcoal dark:text-[#E5E7E4] ${className}`}
    >
      {blocks.map((block, idx) => {
        if (block.type === 'ul') {
          return (
            <ul
              key={idx}
              className="space-y-1.5 pl-4 list-disc marker:text-charcoal-subtle dark:marker:text-[#7B827D]"
            >
              {block.items.map((item, i) => (
                <li key={i}>{renderInline(item)}</li>
              ))}
            </ul>
          )
        }
        if (block.type === 'ol') {
          return (
            <ol
              key={idx}
              className="space-y-1.5 pl-5 list-decimal marker:text-forest dark:marker:text-forest-bright marker:font-medium"
            >
              {block.items.map((item, i) => (
                <li key={i}>{renderInline(item)}</li>
              ))}
            </ol>
          )
        }
        return (
          <p key={idx} className="break-words">
            {block.lines.map((l, i) => (
              <Fragment key={i}>
                {i > 0 && ' '}
                {renderInline(l)}
              </Fragment>
            ))}
          </p>
        )
      })}
    </div>
  )
}
