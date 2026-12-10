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
      <div className="w-10 h-10 rounded-xl bg-stoneWarm dark:bg-pine-elevated border border-stoneBorder dark:border-pine-border flex items-center justify-center text-charcoal-subtle dark:text-[#A8AEA9] mb-3">
        {icon}
      </div>
      <p className="text-xs sm:text-sm font-medium text-charcoal dark:text-[#F3F2EE]">
        {title}
      </p>
      <p className="text-xs text-charcoal-subtle dark:text-[#A8AEA9] mt-1 max-w-sm">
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
      className="p-3.5 rounded-lg bg-red-50/90 dark:bg-red-950/35 border border-red-200 dark:border-red-900/60 text-xs text-red-800 dark:text-red-200 flex items-center justify-between gap-3"
    >
      <div className="flex items-start gap-2 min-w-0">
        <AlertCircle className="w-4 h-4 text-red-700 dark:text-red-400 flex-shrink-0 mt-0.5" />
        <span className="break-words leading-relaxed">{message}</span>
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
