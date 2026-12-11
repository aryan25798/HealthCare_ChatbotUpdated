import { useEffect, useRef, useState } from 'react'
import { Send, ShieldCheck, Square } from 'lucide-react'

interface ChatComposerProps {
  disabled?: boolean
  loading?: boolean
  isGenerating?: boolean
  emergencyPhone: string
  placeholder?: string
  onSend: (message: string) => void
  onStop?: () => void
}

export function ChatComposer({
  disabled = false,
  loading = false,
  isGenerating = false,
  emergencyPhone,
  placeholder = 'Type your message here...',
  onSend,
  onStop,
}: ChatComposerProps) {
  const [value, setValue] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const generating = isGenerating || loading

  useEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    const nextHeight = Math.min(el.scrollHeight, 144)
    el.style.height = `${Math.max(nextHeight, 42)}px`
  }, [value])

  const submit = () => {
    const trimmed = value.trim()
    if (!trimmed || disabled || generating) return

    const wasFocused = document.activeElement === textareaRef.current
    onSend(trimmed)
    setValue('')

    const el = textareaRef.current
    if (el) {
      el.style.height = '42px'
      // Preserve ChatGPT-style typing focus immediately after Enter or Send click
      if (wasFocused || !('ontouchstart' in window)) {
        requestAnimationFrame(() => {
          textareaRef.current?.focus({ preventScroll: true })
        })
      }
    }
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      if (!generating) {
        submit()
      }
    }
  }

  const canSend = Boolean(value.trim()) && !disabled && !generating
  const telHref = `tel:${emergencyPhone.split('/')[0].replace(/[^+\d]/g, '')}`

  return (
    <footer className="flex-shrink-0 relative z-20 px-3.5 sm:px-6 pt-2 pb-safe">
      <div className="max-w-[46rem] mx-auto space-y-2">
        <div className="flex items-end gap-2 rounded-[26px] border border-stoneBorder dark:border-pine-border bg-white/95 dark:bg-pine-surface/95 backdrop-blur-md pl-4 pr-2 py-1.5 shadow-[0_6px_28px_rgba(16,44,40,0.08)] transition-colors focus-within:border-forest dark:focus-within:border-forest-bright">
          <textarea
            ref={textareaRef}
            rows={1}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={disabled}
            aria-label="Message Aegis Care Coordinator"
            placeholder={
              generating
                ? 'Continue typing while response streams...'
                : placeholder
            }
            className="flex-1 resize-none bg-transparent text-[15px] leading-relaxed text-charcoal dark:text-[#EDF3F1] placeholder:text-charcoal-subtle dark:placeholder:text-[#768C87] focus:outline-none py-2 max-h-[144px] min-h-[42px] disabled:opacity-60"
          />

          {generating ? (
            <button
              type="button"
              onClick={onStop}
              aria-label="Stop generating"
              title="Stop generating"
              className="h-10 w-10 rounded-full flex items-center justify-center flex-shrink-0 transition-colors duration-150 mb-0.5 bg-charcoal hover:bg-charcoal/90 dark:bg-[#E7ECEA] dark:hover:bg-white text-white dark:text-[#111E1C]"
            >
              <Square className="w-3.5 h-3.5 fill-current" />
            </button>
          ) : (
            <button
              type="button"
              onClick={submit}
              disabled={!canSend}
              aria-label="Send message"
              title="Send message"
              className={`h-10 w-10 rounded-full flex items-center justify-center flex-shrink-0 transition-colors duration-150 mb-0.5 ${
                canSend
                  ? 'bg-forest hover:bg-forest-hover dark:bg-[#1E7C72] dark:hover:bg-[#17645C] text-white'
                  : 'bg-stoneWarm dark:bg-pine-elevated text-charcoal-subtle/60 dark:text-[#5C706B] cursor-not-allowed'
              }`}
            >
              <Send className="w-4 h-4" />
            </button>
          )}
        </div>

        {/* Quiet Single-Line Emergency & Care Disclaimer */}
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-2 text-[11px] text-charcoal-muted dark:text-[#A7BAB5]">
          <span className="inline-flex items-center gap-1.5 min-w-0">
            <ShieldCheck className="w-3.5 h-3.5 text-forest dark:text-forest-bright flex-shrink-0" />
            <span>
              In case of a medical emergency, visit our nearest{' '}
              <strong className="font-medium text-charcoal dark:text-[#EDF3F1]">
                emergency department
              </strong>{' '}
              or call{' '}
              <a
                href={telHref}
                className="font-medium text-forest dark:text-forest-bright underline underline-offset-2"
              >
                {emergencyPhone}
              </a>
              .
            </span>
          </span>
          <span className="hidden md:inline text-[10px] text-charcoal-subtle dark:text-[#768C87] flex-shrink-0">
            Enter to send · Shift+Enter for new line
          </span>
        </div>
      </div>
    </footer>
  )
}
