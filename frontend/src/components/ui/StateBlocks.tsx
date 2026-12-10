import type { ReactNode } from 'react'
import { AlertCircle, RefreshCw } from 'lucide-react'
import { Button } from './Button'

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: ReactNode
  title: string
  description: string
  action?: ReactNode
}) {
  return (
    <div className="py-10 px-4 text-center flex flex-col items-center justify-center">
      <div className="w-10 h-10 rounded-xl bg-slate-100 dark:bg-aegis-navyElevated border border-slate-200 dark:border-aegis-navyBorder flex items-center justify-center text-slate-500 dark:text-slate-400 mb-3">
        {icon}
      </div>
      <p className="text-xs sm:text-sm font-semibold text-slate-900 dark:text-slate-100">
        {title}
      </p>
      <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 max-w-sm">
        {description}
      </p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string
  onRetry?: () => void
}) {
  return (
    <div
      role="alert"
      className="p-3.5 rounded-lg bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900/70 text-xs text-red-800 dark:text-red-200 flex items-center justify-between gap-3"
    >
      <div className="flex items-start gap-2 min-w-0">
        <AlertCircle className="w-4 h-4 text-red-600 dark:text-red-400 flex-shrink-0 mt-0.5" />
        <span className="break-words">{message}</span>
      </div>
      {onRetry && (
        <Button size="xs" variant="secondary" onClick={onRetry} className="flex-shrink-0">
          <RefreshCw className="w-3 h-3" />
          Retry
        </Button>
      )}
    </div>
  )
}
