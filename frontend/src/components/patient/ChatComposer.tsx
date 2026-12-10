import { useEffect, useRef, useState } from 'react'
import { ArrowUp, Loader2, ShieldAlert } from 'lucide-react'

interface ChatComposerProps {
  disabled?: boolean
  loading?: boolean
  onSend: (message: string) => void
}

export function ChatComposer({
  disabled = false,
  loading = false,
  onSend,
}: ChatComposerProps) {
  const [value, setValue] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    const nextHeight = Math.min(el.scrollHeight, 144)
    el.style.height = `${Math.max(nextHeight, 44)}px`
  }, [value])

  const submit = () => {
    const trimmed = value.trim()
    if (!trimmed || disabled || loading) return
    onSend(trimmed)
    setValue('')
    if (textareaRef.current) {
      textareaRef.current.style.height = '44px'
    }
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      submit()
    }
  }

  const canSend = Boolean(value.trim()) && !disabled && !loading

  return (
    <div className="flex-shrink-0 border-t border-slate-200/80 dark:border-aegis-navyBorder bg-aegis-canvas/95 dark:bg-aegis-navy/95 px-3 sm:px-6 pt-3 pb-safe">
      <div className="max-w-3xl mx-auto">
        <div className="flex items-end gap-2 rounded-2xl border border-slate-300/90 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navySurface px-3 py-2 shadow-sm focus-within:border-aegis-teal dark:focus-within:border-teal-500 focus-within:ring-2 focus-within:ring-teal-500/15 transition-all duration-150">
          <textarea
            ref={textareaRef}
            rows={1}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={disabled || loading}
            aria-label="Message Aegis Hospital Care Coordinator"
            placeholder="Describe symptoms, ask for other doctors, or share booking details..."
            className="flex-1 resize-none bg-transparent text-[14px] leading-relaxed text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none py-1.5 max-h-36 min-h-[44px] disabled:opacity-60"
          />

          <button
            type="button"
            onClick={submit}
            disabled={!canSend}
            aria-label="Send message"
            className={`h-9 w-9 rounded-xl flex items-center justify-center flex-shrink-0 transition-all duration-150 mb-0.5 ${
              canSend
                ? 'bg-aegis-teal hover:bg-aegis-tealHover dark:bg-teal-600 dark:hover:bg-teal-500 text-white active:scale-95 shadow-xs'
                : 'bg-slate-100 dark:bg-aegis-navyElevated text-slate-400 dark:text-slate-600 cursor-not-allowed'
            }`}
          >
            {loading ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <ArrowUp className="w-4 h-4" />
            )}
          </button>
        </div>

        <div className="mt-1.5 flex items-center justify-between gap-2 px-1 text-[10px] text-slate-500 dark:text-slate-400">
          <span className="inline-flex items-center gap-1">
            <ShieldAlert className="w-3 h-3 text-amber-600 dark:text-amber-400 flex-shrink-0" />
            Care coordination only — does not diagnose or prescribe. Call emergency services for urgent symptoms.
          </span>
          <span className="hidden sm:inline text-slate-400 flex-shrink-0">
            Enter to send · Shift+Enter for newline
          </span>
        </div>
      </div>
    </div>
  )
}
