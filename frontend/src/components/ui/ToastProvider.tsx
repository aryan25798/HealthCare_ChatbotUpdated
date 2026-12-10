import {
  createContext,
  useCallback,
  useContext,
  useState,
  type ReactNode,
} from 'react'
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react'

type ToastVariant = 'success' | 'error' | 'info' | 'warning'

interface ToastItem {
  id: string
  variant: ToastVariant
  title: string
  description?: string
}

interface ToastContextValue {
  pushToast: (toast: Omit<ToastItem, 'id'>) => void
}

const ToastContext = createContext<ToastContextValue | null>(null)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])

  const dismiss = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id))
  }, [])

  const pushToast = useCallback(
    (toast: Omit<ToastItem, 'id'>) => {
      const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`
      setToasts((prev) => [...prev.slice(-3), { ...toast, id }])
      window.setTimeout(() => dismiss(id), 4200)
    },
    [dismiss]
  )

  return (
    <ToastContext.Provider value={{ pushToast }}>
      {children}
      <div
        aria-live="polite"
        className="fixed bottom-4 right-4 z-[70] flex flex-col gap-2 max-w-sm w-[calc(100vw-2rem)] pointer-events-none"
      >
        {toasts.map((t) => {
          const Icon =
            t.variant === 'success'
              ? CheckCircle2
              : t.variant === 'error' || t.variant === 'warning'
              ? AlertCircle
              : Info

          const tone =
            t.variant === 'success'
              ? 'border-[#C5DEC9] dark:border-emerald-800/70 text-forest dark:text-emerald-300'
              : t.variant === 'error'
              ? 'border-red-200 dark:border-red-800/70 text-red-700 dark:text-red-300'
              : t.variant === 'warning'
              ? 'border-amber-200 dark:border-amber-800/70 text-amber-700 dark:text-amber-300'
              : 'border-stoneBorder dark:border-pine-border text-forest dark:text-forest-bright'

          return (
            <div
              key={t.id}
              role="status"
              className={`pointer-events-auto animate-fadeUp bg-white dark:bg-pine-surface border ${tone} rounded-lg shadow-md px-3.5 py-2.5 flex items-start gap-2.5`}
            >
              <Icon className="w-4 h-4 mt-0.5 flex-shrink-0" />
              <div className="flex-1 min-w-0">
                <p className="text-xs font-semibold text-charcoal dark:text-[#F3F2EE]">
                  {t.title}
                </p>
                {t.description && (
                  <p className="text-[11px] text-charcoal-muted dark:text-[#A8AEA9] mt-0.5 leading-snug">
                    {t.description}
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => dismiss(t.id)}
                aria-label="Dismiss notification"
                className="p-0.5 rounded text-charcoal-subtle hover:text-charcoal dark:hover:text-[#F3F2EE]"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )
        })}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext)
  if (!ctx) throw new Error('useToast must be used inside ToastProvider')
  return ctx
}
