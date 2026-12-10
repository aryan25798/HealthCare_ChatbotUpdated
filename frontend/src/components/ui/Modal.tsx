import { useEffect, type ReactNode } from 'react'
import { X } from 'lucide-react'

interface ModalProps {
  open: boolean
  onClose: () => void
  title: string
  subtitle?: string
  maxWidth?: 'sm' | 'md' | 'lg' | '2xl'
  children: ReactNode
}

const WIDTH_CLASSES = {
  sm: 'max-w-sm',
  md: 'max-w-md',
  lg: 'max-w-lg',
  '2xl': 'max-w-2xl',
}

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  maxWidth = 'lg',
  children,
}: ModalProps) {
  useEffect(() => {
    if (!open) return
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    window.addEventListener('keydown', handleKey)
    return () => {
      document.body.style.overflow = prevOverflow
      window.removeEventListener('keydown', handleKey)
    }
  }, [open, onClose])

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 bg-[#1C1E1D]/40 dark:bg-black/65"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="aegis-modal-title"
    >
      <div
        className={`animate-scaleIn w-full ${WIDTH_CLASSES[maxWidth]} bg-white dark:bg-pine-surface border border-stoneBorder dark:border-pine-border rounded-t-xl sm:rounded-xl shadow-xl max-h-[92dvh] flex flex-col overflow-hidden`}
      >
        <div className="px-5 py-4 border-b border-stoneBorder dark:border-pine-border flex items-start justify-between gap-3 flex-shrink-0">
          <div className="min-w-0">
            <h2
              id="aegis-modal-title"
              className="font-serif text-[18px] font-medium text-charcoal dark:text-[#F3F2EE] truncate leading-snug"
            >
              {title}
            </h2>
            {subtitle && (
              <p className="text-xs text-charcoal-subtle dark:text-[#A8AEA9] mt-0.5">
                {subtitle}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="p-1.5 rounded-lg text-charcoal-subtle hover:text-charcoal dark:hover:text-[#F3F2EE] hover:bg-stoneWarm dark:hover:bg-pine-elevated transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="overflow-y-auto flex-1">{children}</div>
      </div>
    </div>
  )
}
