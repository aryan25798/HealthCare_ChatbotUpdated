interface StatusDotProps {
  tone?: 'emerald' | 'amber' | 'red' | 'teal' | 'slate'
  label: string
  pulse?: boolean
  className?: string
}

const DOT_COLORS = {
  emerald: 'bg-emerald-500',
  amber: 'bg-amber-500',
  red: 'bg-red-500',
  teal: 'bg-teal-500',
  slate: 'bg-slate-400',
}

export function StatusDot({
  tone = 'slate',
  label,
  pulse = false,
  className = '',
}: StatusDotProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 text-[11px] font-medium text-slate-600 dark:text-slate-300 ${className}`}
    >
      <span className="relative flex h-2 w-2 flex-shrink-0">
        {pulse && (
          <span
            className={`animate-ping absolute inline-flex h-full w-full rounded-full opacity-60 ${DOT_COLORS[tone]}`}
          />
        )}
        <span
          className={`relative inline-flex rounded-full h-2 w-2 ${DOT_COLORS[tone]}`}
        />
      </span>
      <span className="truncate">{label}</span>
    </span>
  )
}
