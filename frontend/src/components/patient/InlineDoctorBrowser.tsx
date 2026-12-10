import { useMemo, useState } from 'react'
import { PanelRightOpen, RefreshCw, Search } from 'lucide-react'
import type { DoctorRecord } from '../../types'
import { Button } from '../ui'
import { DoctorProfileCard } from './DoctorProfileCard'

interface InlineDoctorBrowserProps {
  doctors: DoctorRecord[]
  specialityOrIssue: string | null
  verifiedFromMcp: boolean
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
  verifiedFromMcp,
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
    <div className="mt-3 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs font-semibold text-slate-800 dark:text-slate-200">
          {doctors.length} {specialityOrIssue || ''} Physicians Available
        </p>
        <div className="flex items-center gap-1.5 flex-wrap">
          {doctors.length > 1 && (
            <Button
              size="xs"
              variant="ghost"
              disabled={disabled}
              onClick={onShowAlternatives}
            >
              <RefreshCw className="w-3 h-3" />
              Alternatives
            </Button>
          )}
          <Button size="xs" variant="secondary" onClick={onOpenFullPanel}>
            <PanelRightOpen className="w-3 h-3" />
            Compare all ({doctors.length})
          </Button>
        </div>
      </div>

      {doctors.length > 4 && (
        <div className="relative">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter physicians by name or qualification..."
            className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navySurface text-slate-800 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-teal-500/50"
          />
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
        {visible.map((doc) => (
          <DoctorProfileCard
            key={`${doc.id ?? ''}-${doc.doctor_name}`}
            doctor={doc}
            specialityOrIssue={specialityOrIssue}
            verifiedFromMcp={verifiedFromMcp}
            isSelected={selectedDoctorName === doc.doctor_name}
            disabled={disabled}
            onSelect={onSelectDoctor}
            onExclude={onExcludeDoctor}
          />
        ))}
      </div>

      {filtered.length > visible.length && (
        <div className="flex items-center justify-between pt-1">
          <button
            type="button"
            onClick={() => setShowCount((c) => c + 6)}
            className="text-xs font-medium text-aegis-teal dark:text-teal-400 hover:underline"
          >
            Show {Math.min(6, filtered.length - visible.length)} more inline
          </button>
          <span className="text-[11px] text-slate-500 dark:text-slate-400">
            Showing {visible.length} of {filtered.length}
          </span>
        </div>
      )}
    </div>
  )
}
