import { useState } from 'react'
import { Calendar, ChevronDown, ChevronUp, Loader2 } from 'lucide-react'
import { api } from '../../api/client'
import type { DoctorRecord, TimeSlot } from '../../types'
import { Button } from '../ui'

interface DoctorProfileCardProps {
  doctor: DoctorRecord
  specialityOrIssue: string | null
  verifiedFromRoster: boolean
  isSelected?: boolean
  disabled?: boolean
  onSelect: (doctor: DoctorRecord, preselectedDate?: string, preselectedTime?: string) => void
  onExclude: (doctor: DoctorRecord) => void
  onShowAlternatives?: () => void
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
  verifiedFromRoster,
  isSelected = false,
  disabled = false,
  onSelect,
  onExclude,
  onShowAlternatives,
}: DoctorProfileCardProps) {
  const { name, creds } = splitNameAndCredentials(doctor.doctor_name)
  const specialty = doctor.speciality_name
    ? doctor.speciality_name
    : doctor.issue_name && doctor.issue_name !== 'General Medicine'
    ? `General Medicine · ${doctor.issue_name}`
    : specialityOrIssue || 'General Medicine'

  const [slotsOpen, setSlotsOpen] = useState(false)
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
      setSlotError(err instanceof Error ? err.message : 'Unable to load availability')
    } finally {
      setLoadingSlots(false)
    }
  }

  const handleToggleSlots = () => {
    const next = !slotsOpen
    setSlotsOpen(next)
    if (next && slots === null) {
      void fetchSlotsForDate(selectedDate)
    }
  }

  const upcomingDates = [getUpcomingDate(0), getUpcomingDate(1), getUpcomingDate(2)]
  const openSlots = slots ? slots.filter((s) => s.available) : []

  return (
    <div
      className={`p-3.5 sm:p-4 transition-colors ${
        isSelected
          ? 'bg-forest-soft/65 dark:bg-[#192D29]'
          : 'bg-white/60 dark:bg-pine-surface/60 hover:bg-stoneWarm/50 dark:hover:bg-pine-elevated/50'
      }`}
    >
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
        <div className="min-w-0 space-y-0.5">
          <div className="flex items-center gap-2 flex-wrap">
            <h5 className="text-[14px] font-semibold text-charcoal dark:text-[#EDF3F1] truncate">
              {name}
            </h5>
            {verifiedFromRoster && (
              <span className="text-[10px] font-medium text-forest dark:text-forest-bright bg-forest-soft dark:bg-[#1C332B] px-1.5 py-0.5 rounded">
                Verified staff
              </span>
            )}
          </div>
          <p className="text-xs text-charcoal-muted dark:text-[#A7BAB5] break-words">
            {[specialty, creds].filter(Boolean).join(' · ')}
          </p>
        </div>

        <div className="flex items-center gap-2 flex-wrap sm:flex-nowrap flex-shrink-0">
          <button
            type="button"
            onClick={handleToggleSlots}
            className="inline-flex items-center gap-1 text-xs font-medium text-charcoal-muted dark:text-[#A7BAB5] hover:text-forest dark:hover:text-forest-bright px-2 py-1 rounded-md hover:bg-stoneWarm dark:hover:bg-pine-elevated transition-colors"
          >
            <Calendar className="w-3.5 h-3.5" />
            <span>{slotsOpen ? 'Hide slots' : 'View available slots'}</span>
            {slotsOpen ? (
              <ChevronUp className="w-3.5 h-3.5" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5" />
            )}
          </button>

          <button
            type="button"
            disabled={disabled}
            onClick={() => onExclude(doctor)}
            className="text-xs text-charcoal-subtle dark:text-[#768C87] hover:text-charcoal dark:hover:text-[#EDF3F1] px-2 py-1 rounded-md transition-colors disabled:opacity-40"
          >
            Hide
          </button>

          <Button
            size="xs"
            variant={isSelected ? 'primary' : 'subtle'}
            disabled={disabled}
            onClick={() => onSelect(doctor)}
          >
            {isSelected ? 'Selected' : 'Select doctor'}
          </Button>
        </div>
      </div>

      {slotsOpen && (
        <div className="mt-3 pt-3 border-t border-stoneBorder/70 dark:border-pine-border space-y-2.5 animate-fadeUp">
          <div className="flex items-center gap-1.5 flex-wrap">
            {upcomingDates.map((d) => (
              <button
                key={d.value}
                type="button"
                onClick={() => void fetchSlotsForDate(d.value)}
                className={`px-2.5 py-1 rounded-md text-[11px] font-medium border transition-colors ${
                  selectedDate === d.value
                    ? 'bg-forest dark:bg-[#1E7C72] text-white border-transparent'
                    : 'bg-white/90 dark:bg-pine-elevated text-charcoal-muted dark:text-[#A7BAB5] border-stoneBorder dark:border-pine-border hover:border-forest/50'
                }`}
              >
                {d.label} ({d.value})
              </button>
            ))}
          </div>

          {loadingSlots ? (
            <div className="flex items-center gap-2 text-xs text-charcoal-subtle py-1">
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              Checking clinic schedule...
            </div>
          ) : slotError ? (
            <p className="text-xs text-red-700 dark:text-red-400">{slotError}</p>
          ) : slots ? (
            openSlots.length === 0 ? (
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-charcoal-muted dark:text-[#A7BAB5] py-1">
                <span>No open slots on this date. Please choose another date or physician.</span>
                {onShowAlternatives && (
                  <button
                    type="button"
                    onClick={onShowAlternatives}
                    className="font-medium text-forest dark:text-forest-bright hover:underline"
                  >
                    Show other doctors
                  </button>
                )}
              </div>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {openSlots.map((s) => (
                  <button
                    key={s.time}
                    type="button"
                    disabled={disabled}
                    onClick={() => onSelect(doctor, selectedDate, s.time)}
                    className="px-2.5 py-1 rounded-md text-[11px] font-mono border bg-white dark:bg-pine-elevated border-stoneBorder dark:border-pine-border hover:border-forest dark:hover:border-forest-bright text-charcoal dark:text-[#EDF3F1] transition-colors"
                  >
                    {s.time}
                  </button>
                ))}
              </div>
            )
          ) : null}
        </div>
      )}
    </div>
  )
}
