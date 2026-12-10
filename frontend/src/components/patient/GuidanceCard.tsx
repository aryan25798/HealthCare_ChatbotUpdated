interface GuidanceCardProps {
  specialityOrIssue: string | null
  careType: 'Specialised' | 'General' | null
  steps: string[]
}

export function GuidanceCard({
  specialityOrIssue,
  careType,
  steps,
}: GuidanceCardProps) {
  if (!steps.length) return null

  const departmentLabel =
    careType === 'Specialised'
      ? specialityOrIssue || 'Specialist Care'
      : specialityOrIssue || 'General Medicine'

  return (
    <section className="rounded-xl border border-stoneBorder dark:border-pine-border bg-white dark:bg-pine-surface p-4 sm:p-5 space-y-3">
      <div className="flex items-baseline justify-between gap-2 pb-2.5 border-b border-stoneBorder/70 dark:border-pine-border">
        <h4 className="font-serif text-[16px] font-medium text-charcoal dark:text-[#F3F2EE]">
          Before your {departmentLabel} consultation
        </h4>
        <span className="text-[11px] font-medium text-forest dark:text-forest-bright flex-shrink-0">
          Preparation steps
        </span>
      </div>

      <ol className="space-y-2.5">
        {steps.map((step, idx) => (
          <li
            key={idx}
            className="flex items-start gap-3 text-[13px] text-charcoal-muted dark:text-[#C5CAC6] leading-relaxed"
          >
            <span className="font-serif text-[14px] font-medium text-forest dark:text-forest-bright flex-shrink-0 w-5 text-right tabular-nums">
              {String(idx + 1).padStart(2, '0')}
            </span>
            <span className="break-words">{step}</span>
          </li>
        ))}
      </ol>
    </section>
  )
}
