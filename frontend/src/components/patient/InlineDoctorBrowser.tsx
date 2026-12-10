import { useMemo, useState } from 'react'
import { Search } from 'lucide-react'
import type { DoctorRecord } from '../../types'
import { Button } from '../ui'
import { DoctorProfileCard } from './DoctorProfileCard'

interface InlineDoctorBrowserProps {
  doctors: DoctorRecord[]
  specialityOrIssue: string | null
  verifiedFromRoster: boolean
  selectedDoctorName: string | null
  disabled?: boolean
  onSelectDoctor: (doctor: DoctorRecord, date?: string, time?: string) => void
  onExcludeDoctor: (doctor: DoctorRecord) => void
  onShowAlternatives: () => void
  onOpenFullPanel: () => void
}

export function InlineDoctorBrowser({
  doctors,
  specialityOrIssue,
  verifiedFromRoster,
  selectedDoctorName,
  disabled = false,
  onSelectDoctor,
  onExcludeDoctor,
  onShowAlternatives,
  onOpenFullPanel,
}: InlineDoctorBrowserProps) {
  const [search, setSearch] = useState('')
  const [showCount, setShowCount] = useState(4)

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return doctors
    return doctors.filter((d) => d.doctor_name.toLowerCase().includes(q))
  }, [doctors, search])

  if (!doctors.length) return null

  const visible = filtered.slice(0, showCount)

  return (
    <section className="rounded-xl border border-stoneBorder dark:border-pine-border bg-white dark:bg-pine-surface overflow-hidden">
      <div className="px-4 py-3 bg-stoneWarm/60 dark:bg-pine-elevated/60 border-b border-stoneBorder dark:border-pine-border flex flex-wrap items-center justify-between gap-2">
        <div>
          <h4 className="font-serif text-[16px] font-medium text-charcoal dark:text-[#F3F2EE]">
            Available {specialityOrIssue || ''} Physicians ({doctors.length})
          </h4>
          <p className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9]">
            Select any physician below to inspect open schedule slots or book.
          </p>
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          {doctors.length > 1 && (
            <Button
              size="xs"
              variant="ghost"
              disabled={disabled}
              onClick={onShowAlternatives}
            >
              Show other doctors
            </Button>
          )}
          <Button size="xs" variant="secondary" onClick={onOpenFullPanel}>
            View all ({doctors.length})
          </Button>
        </div>
      </div>

      {doctors.length > 4 && (
        <div className="px-4 py-2.5 border-b border-stoneBorder/70 dark:border-pine-border">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-charcoal-subtle absolute left-3 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by doctor name or qualification..."
              className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg border border-stoneBorder dark:border-pine-border bg-ivory dark:bg-pine-elevated text-charcoal dark:text-[#F3F2EE] focus:outline-none focus:border-forest"
            />
          </div>
        </div>
      )}

      <div className="divide-y divide-stoneBorder/80 dark:divide-pine-border">
        {visible.length === 0 ? (
          <p className="px-4 py-6 text-xs text-center text-charcoal-subtle dark:text-[#A8AEA9]">
            No physicians match your search.
          </p>
        ) : (
          visible.map((doc) => (
            <DoctorProfileCard
              key={`${doc.id ?? ''}-${doc.doctor_name}`}
              doctor={doc}
              specialityOrIssue={specialityOrIssue}
              verifiedFromRoster={verifiedFromRoster}
              isSelected={selectedDoctorName === doc.doctor_name}
              disabled={disabled}
              onSelect={onSelectDoctor}
              onExclude={onExcludeDoctor}
              onShowAlternatives={onShowAlternatives}
            />
          ))
        )}
      </div>

      {filtered.length > visible.length && (
        <div className="px-4 py-2.5 bg-stoneWarm/40 dark:bg-pine-elevated/40 border-t border-stoneBorder/70 dark:border-pine-border flex items-center justify-between text-xs">
          <button
            type="button"
            onClick={() => setShowCount((c) => c + 6)}
            className="font-medium text-forest dark:text-forest-bright hover:underline"
          >
            Show {Math.min(6, filtered.length - visible.length)} more physicians
          </button>
          <span className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9]">
            Showing {visible.length} of {filtered.length}
          </span>
        </div>
      )}
    </section>
  )
}
