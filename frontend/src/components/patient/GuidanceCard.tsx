import { ClipboardCheck } from 'lucide-react'

interface GuidanceCardProps {
  specialityOrIssue: string | null
  careType: 'Specialised' | 'General' | null
  steps: string[]
  compact?: boolean
}

export function GuidanceCard({
  specialityOrIssue,
  careType,
  steps,
  compact = false,
}: GuidanceCardProps) {
  if (!steps.length) return null

  return (
    <div className="rounded-xl border border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navySurface p-3.5 sm:p-4">
      <div className="flex items-center justify-between gap-2 mb-2.5">
        <div className="flex items-center gap-2 min-w-0">
          <ClipboardCheck className="w-4 h-4 text-aegis-teal dark:text-teal-400 flex-shrink-0" />
          <h4 className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
            Pre-Consultation Steps
            {specialityOrIssue ? ` · ${specialityOrIssue}` : ''}
          </h4>
        </div>
        {careType && (
          <span className="text-[10px] font-semibold uppercase tracking-wide px-2 py-0.5 rounded-md bg-teal-50 dark:bg-teal-950/60 text-teal-800 dark:text-teal-300 border border-teal-200/70 dark:border-teal-800/50 flex-shrink-0">
            {careType}
          </span>
        )}
      </div>
      <ol className={compact ? 'space-y-2' : 'space-y-2.5'}>
        {steps.map((step, idx) => (
          <li
            key={idx}
            className="flex items-start gap-2.5 text-xs text-slate-600 dark:text-slate-300 leading-relaxed"
          >
            <span className="flex-shrink-0 w-4 h-4 rounded-full bg-teal-600/10 dark:bg-teal-400/15 text-teal-800 dark:text-teal-300 font-semibold text-[10px] flex items-center justify-center mt-0.5">
              {idx + 1}
            </span>
            <span className="break-words">{step}</span>
          </li>
        ))}
      </ol>
    </div>
  )
}
