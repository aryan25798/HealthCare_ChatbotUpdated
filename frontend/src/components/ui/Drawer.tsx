import { useEffect, type ReactNode } from 'react'
import { X } from 'lucide-react'

interface DrawerProps {
  open: boolean
  onClose: () => void
  title: string
  subtitle?: string
  children: ReactNode
}

export function Drawer({
  open,
  onClose,
  title,
  subtitle,
  children,
}: DrawerProps) {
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
      className="fixed inset-0 z-50 flex justify-end items-end md:items-stretch bg-[#1C1E1D]/35 dark:bg-black/60"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
      role="dialog"
      aria-modal="true"
    >
      <div className="animate-panelIn w-full md:w-[440px] max-w-full h-[86dvh] md:h-full bg-ivory dark:bg-pine-surface border-t md:border-t-0 md:border-l border-stoneBorder dark:border-pine-border rounded-t-xl md:rounded-none shadow-xl flex flex-col overflow-hidden">
        <div className="px-5 py-3.5 bg-white dark:bg-pine-surface border-b border-stoneBorder dark:border-pine-border flex items-center justify-between gap-3 flex-shrink-0">
          <div className="min-w-0">
            <h2 className="font-serif text-[17px] font-medium text-charcoal dark:text-[#F3F2EE] truncate">
              {title}
            </h2>
            {subtitle && (
              <p className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9] truncate">
                {subtitle}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close panel"
            className="p-1.5 rounded-lg text-charcoal-subtle hover:text-charcoal dark:hover:text-[#F3F2EE] hover:bg-stoneWarm dark:hover:bg-pine-elevated transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-4 sm:p-5 pb-safe">{children}</div>
      </div>
    </div>
  )
}
