import { useEffect, useRef, useState } from 'react'
import { ArrowDown } from 'lucide-react'
import type { ChatMessage, DoctorRecord } from '../../types'
import { MessageRow } from './MessageRow'

interface ConversationFeedProps {
  messages: ChatMessage[]
  isStreaming: boolean
  stageLabel: string | null
  hospitalName: string
  emergencyPhone: string
  selectedDoctorName: string | null
  onSelectDoctor: (doctor: DoctorRecord, date?: string, time?: string) => void
  onExcludeDoctor: (doctor: DoctorRecord) => void
  onShowAlternatives: () => void
  onOpenFullPanel: () => void
  onRetry: (msgId: string, prompt: string) => void
}

export function ConversationFeed({
  messages,
  isStreaming,
  stageLabel,
  hospitalName,
  emergencyPhone,
  selectedDoctorName,
  onSelectDoctor,
  onExcludeDoctor,
  onShowAlternatives,
  onOpenFullPanel,
  onRetry,
}: ConversationFeedProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const bottomRef = useRef<HTMLDivElement>(null)
  const [autoScroll, setAutoScroll] = useState(true)
  const [showJumpButton, setShowJumpButton] = useState(false)

  const handleScroll = () => {
    const el = containerRef.current
    if (!el) return
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight
    const nearBottom = distanceFromBottom < 80
    setAutoScroll(nearBottom)
    setShowJumpButton(!nearBottom)
  }

  useEffect(() => {
    if (autoScroll) {
      bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
    }
  }, [messages, isStreaming, autoScroll])

  const jumpToLatest = () => {
    setAutoScroll(true)
    setShowJumpButton(false)
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }

  const lastAssistantId = [...messages]
    .reverse()
    .find((m) => m.role === 'assistant')?.id

  return (
    <div className="relative flex-1 min-h-0 flex flex-col">
      <div
        ref={containerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto px-3 sm:px-6 py-5"
      >
        <div className="max-w-3xl mx-auto space-y-6 pb-4">
          {messages.map((msg) => (
            <MessageRow
              key={msg.id}
              message={msg}
              isLatestAssistant={msg.id === lastAssistantId}
              isStreaming={isStreaming}
              stageLabel={stageLabel}
              hospitalName={hospitalName}
              emergencyPhone={emergencyPhone}
              selectedDoctorName={selectedDoctorName}
              onSelectDoctor={onSelectDoctor}
              onExcludeDoctor={onExcludeDoctor}
              onShowAlternatives={onShowAlternatives}
              onOpenFullPanel={onOpenFullPanel}
              onRetry={onRetry}
            />
          ))}
          <div ref={bottomRef} className="h-1" />
        </div>
      </div>

      {showJumpButton && (
        <div className="absolute bottom-3 left-1/2 -translate-x-1/2 z-10">
          <button
            type="button"
            onClick={jumpToLatest}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-white dark:bg-aegis-navyElevated border border-slate-200 dark:border-aegis-navyBorder shadow-md text-xs font-medium text-slate-700 dark:text-slate-200 hover:border-aegis-teal transition-colors"
          >
            <ArrowDown className="w-3.5 h-3.5" />
            Latest message
          </button>
        </div>
      )}
    </div>
  )
}
