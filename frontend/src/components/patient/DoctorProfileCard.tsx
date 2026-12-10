import { useState } from 'react'
import {
  BadgeCheck,
  Calendar,
  ChevronDown,
  ChevronUp,
  Clock,
  Loader2,
  UserX,
} from 'lucide-react'
import { api } from '../../api/client'
import type { DoctorRecord, TimeSlot } from '../../types'
import { Button } from '../ui'

interface DoctorProfileCardProps {
  doctor: DoctorRecord
  specialityOrIssue: string | null
  verifiedFromMcp: boolean
  isSelected?: boolean
  disabled?: boolean
  onSelect: (doctor: DoctorRecord, preselectedDate?: string, preselectedTime?: string) => void
  onExclude: (doctor: DoctorRecord) => void
}

function splitNameAndCredentials(full: string): { name: string; creds: string } {
  const idx = full.indexOf(',')
  if (idx === -1) return { name: full.trim(), creds: '' }
  return {
    name: full.slice(0, idx).trim(),
    creds: full.slice(idx + 1).trim(),
  }
}

function getUpcomingDate(offsetDays: number): { value: string; label: string } {
  const d = new Date()
  d.setDate(d.getDate() + offsetDays)
  const value = d.toISOString().slice(0, 10)
  const label =
    offsetDays === 0
      ? 'Today'
      : offsetDays === 1
      ? 'Tomorrow'
      : d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
  return { value, label }
}

export function DoctorProfileCard({
  doctor,
  specialityOrIssue,
  verifiedFromMcp,
  isSelected = false,
  disabled = false,
  onSelect,
  onExclude,
}: DoctorProfileCardProps) {
  const { name, creds } = splitNameAndCredentials(doctor.doctor_name)
  const category = doctor.speciality_name || doctor.issue_name || specialityOrIssue

  const [slotsExpanded, setSlotsExpanded] = useState(false)
  const [selectedDate, setSelectedDate] = useState(() => getUpcomingDate(1).value)
  const [slots, setSlots] = useState<TimeSlot[] | null>(null)
  const [loadingSlots, setLoadingSlots] = useState(false)
  const [slotError, setSlotError] = useState<string | null>(null)

  const fetchSlotsForDate = async (dateVal: string) => {
    setSelectedDate(dateVal)
    setLoadingSlots(true)
    setSlotError(null)
    try {
      const res = await api.getSlots(doctor.doctor_name, dateVal)
      setSlots(res.slots)
    } catch (err) {
      setSlotError(err instanceof Error ? err.message : 'Unable to check slots')
    } finally {
      setLoadingSlots(false)
    }
  }

  const toggleSlots = () => {
    const next = !slotsExpanded
    setSlotsExpanded(next)
    if (next && slots === null) {
      void fetchSlotsForDate(selectedDate)
    }
  }

  const upcomingDates = [getUpcomingDate(0), getUpcomingDate(1), getUpcomingDate(2)]

  return (
    <div
      className={`rounded-xl border transition-all duration-150 p-3.5 ${
        isSelected
          ? 'border-aegis-teal dark:border-teal-500 bg-teal-50/40 dark:bg-teal-950/20'
          : 'border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navySurface hover:border-slate-300 dark:hover:border-slate-700'
      }`}
    >
      <div className="flex items-start justify-between gap-2.5">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 flex-wrap">
            <h5 className="text-[13px] font-semibold text-slate-900 dark:text-slate-100 truncate">
              {name}
            </h5>
            {verifiedFromMcp && (
              <span
                title="Verified in live hospital MCP roster"
                className="inline-flex items-center gap-1 text-[10px] font-medium text-teal-700 dark:text-teal-300 bg-teal-50 dark:bg-teal-950/60 border border-teal-200/70 dark:border-teal-800/60 px-1.5 py-0.2 rounded"
              >
                <BadgeCheck className="w-3 h-3" />
                Verified
              </span>
            )}
          </div>
          {creds && (
            <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5 truncate">
              {creds}
            </p>
          )}
          {category && (
            <p className="text-[11px] font-medium text-slate-600 dark:text-slate-300 mt-1">
              {category}
            </p>
          )}
        </div>

        <button
          type="button"
          disabled={disabled}
          onClick={() => onExclude(doctor)}
          title="Exclude doctor and view alternatives"
          className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors flex-shrink-0 disabled:opacity-40"
          aria-label={`Exclude ${name}`}
        >
          <UserX className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* On-demand Live Availability Check */}
      <div className="mt-2.5 pt-2.5 border-t border-slate-100 dark:border-aegis-navyBorder flex items-center justify-between gap-2 flex-wrap">
        <button
          type="button"
          onClick={toggleSlots}
          className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-600 dark:text-slate-300 hover:text-aegis-teal dark:hover:text-teal-400 transition-colors"
        >
          <Calendar className="w-3 h-3" />
          <span>{slotsExpanded ? 'Hide schedule' : 'Check live slots'}</span>
          {slotsExpanded ? (
            <ChevronUp className="w-3 h-3" />
          ) : (
            <ChevronDown className="w-3 h-3" />
          )}
        </button>

        <Button
          size="xs"
          variant={isSelected ? 'primary' : 'subtle'}
          disabled={disabled}
          onClick={() => onSelect(doctor)}
        >
          {isSelected ? 'Selected · Book' : 'Select & Book'}
        </Button>
      </div>

      {slotsExpanded && (
        <div className="mt-2.5 pt-2.5 border-t border-slate-100 dark:border-aegis-navyBorder space-y-2 animate-fadeUp">
          <div className="flex items-center gap-1.5 flex-wrap">
            {upcomingDates.map((d) => (
              <button
                key={d.value}
                type="button"
                onClick={() => void fetchSlotsForDate(d.value)}
                className={`px-2 py-1 rounded-md text-[10px] font-medium border transition-colors ${
                  selectedDate === d.value
                    ? 'bg-aegis-teal text-white border-aegis-teal'
                    : 'bg-slate-50 dark:bg-aegis-navyElevated text-slate-600 dark:text-slate-300 border-slate-200 dark:border-aegis-navyBorder'
                }`}
              >
                {d.label}
              </button>
            ))}
          </div>

          {loadingSlots ? (
            <div className="flex items-center gap-1.5 text-[11px] text-slate-500 py-1">
              <Loader2 className="w-3 h-3 animate-spin" />
              Loading clinic schedule...
            </div>
          ) : slotError ? (
            <p className="text-[11px] text-red-600 dark:text-red-400">{slotError}</p>
          ) : slots ? (
            <div className="flex flex-wrap gap-1.5">
              {slots.slice(0, 8).map((s) => (
                <button
                  key={s.time}
                  type="button"
                  disabled={!s.available || disabled}
                  onClick={() => onSelect(doctor, selectedDate, s.time)}
                  className={`inline-flex items-center gap-1 px-2 py-1 rounded-md text-[10px] font-mono border transition-colors ${
                    !s.available
                      ? 'bg-slate-100 dark:bg-slate-900 border-slate-200 dark:border-slate-800 text-slate-400 line-through cursor-not-allowed'
                      : 'bg-white dark:bg-aegis-navyElevated border-slate-200 dark:border-aegis-navyBorder hover:border-aegis-teal text-slate-700 dark:text-slate-200'
                  }`}
                >
                  <Clock className="w-2.5 h-2.5" />
                  {s.time}
                </button>
              ))}
            </div>
          ) : null}
        </div>
      )}
    </div>
  )
}
