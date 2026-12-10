import { useMemo, useState } from 'react'
import { ChevronLeft, ChevronRight, PhoneCall, Search } from 'lucide-react'
import type { Appointment, DoctorRecord, SystemStatus } from '../../types'
import { Button, Drawer } from '../ui'
import { AppointmentReceiptCard } from './AppointmentReceiptCard'
import { DoctorProfileCard } from './DoctorProfileCard'
import { EmergencyAlertCard } from './EmergencyAlertCard'
import { GuidanceCard } from './GuidanceCard'

interface ContextualCarePanelProps {
  open: boolean
  onClose: () => void
  statusInfo: SystemStatus | null
  emergencyCategory: string | null
  specialityOrIssue: string | null
  careType: 'Specialised' | 'General' | null
  mcpServerUsed: string | null
  guidanceSteps: string[]
  doctors: DoctorRecord[]
  selectedDoctorName: string | null
  latestAppointment: Appointment | null
  disabled?: boolean
  onSelectDoctor: (doctor: DoctorRecord, date?: string, time?: string) => void
  onExcludeDoctor: (doctor: DoctorRecord) => void
  onShowAlternatives: () => void
}

const PAGE_SIZE = 8

/**
 * On-demand responsive contextual drawer (slide-over on desktop/tablet, bottom sheet on mobile).
 * Never permanently occupies desktop screen width.
 */
export function ContextualCarePanel({
  open,
  onClose,
  statusInfo,
  emergencyCategory,
  specialityOrIssue,
  careType,
  mcpServerUsed,
  guidanceSteps,
  doctors,
  selectedDoctorName,
  latestAppointment,
  disabled,
  onSelectDoctor,
  onExcludeDoctor,
  onShowAlternatives,
}: ContextualCarePanelProps) {
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)

  const filtered = useMemo(() => {
    const term = search.trim().toLowerCase()
    if (!term) return doctors
    return doctors.filter((d) => d.doctor_name.toLowerCase().includes(term))
  }, [doctors, search])

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const currentPage = Math.min(page, totalPages)
  const visible = filtered.slice(
    (currentPage - 1) * PAGE_SIZE,
    currentPage * PAGE_SIZE
  )

  const verifiedFromRoster =
    mcpServerUsed === 'mcp_specialist_sql' ||
    mcpServerUsed === 'mcp_general_excel' ||
    mcpServerUsed === 'recovered_mcp'

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title={specialityOrIssue ? `${specialityOrIssue} Care Summary` : 'Care Summary'}
      subtitle={
        doctors.length > 0
          ? `${doctors.length} available hospital physicians`
          : 'Preparation steps & appointment details'
      }
    >
      <div className="space-y-5">
        {emergencyCategory && (
          <EmergencyAlertCard
            category={emergencyCategory}
            emergencyPhone={statusInfo?.emergency_phone || '108 / +91-11-4000-0911'}
            hospitalName={statusInfo?.hospital_name || 'Aegis Multi-Specialty Hospital'}
          />
        )}

        {latestAppointment && (
          <AppointmentReceiptCard appointment={latestAppointment} />
        )}

        {guidanceSteps.length > 0 && (
          <GuidanceCard
            specialityOrIssue={specialityOrIssue}
            careType={careType}
            steps={guidanceSteps}
          />
        )}

        {doctors.length > 0 && (
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-serif text-[16px] font-medium text-charcoal dark:text-[#F3F2EE]">
                All Physicians ({doctors.length})
              </h3>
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
            </div>

            <div className="relative">
              <Search className="w-3.5 h-3.5 text-charcoal-subtle absolute left-3 top-2.5" />
              <input
                type="text"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value)
                  setPage(1)
                }}
                placeholder="Search physician by name or credential..."
                className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg border border-stoneBorder dark:border-pine-border bg-white dark:bg-pine-elevated text-charcoal dark:text-[#F3F2EE] focus:outline-none focus:border-forest"
              />
            </div>

            <div className="rounded-xl border border-stoneBorder dark:border-pine-border overflow-hidden divide-y divide-stoneBorder/80 dark:divide-pine-border">
              {visible.map((doc) => (
                <DoctorProfileCard
                  key={`${doc.id ?? ''}-${doc.doctor_name}`}
                  doctor={doc}
                  specialityOrIssue={specialityOrIssue}
                  verifiedFromRoster={verifiedFromRoster}
                  isSelected={selectedDoctorName === doc.doctor_name}
                  disabled={disabled}
                  onSelect={(d, dt, tm) => {
                    onClose()
                    onSelectDoctor(d, dt, tm)
                  }}
                  onExclude={onExcludeDoctor}
                />
              ))}
            </div>

            {totalPages > 1 && (
              <div className="flex items-center justify-between pt-1 text-xs text-charcoal-subtle dark:text-[#A8AEA9]">
                <span>
                  Page {currentPage} of {totalPages}
                </span>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    disabled={currentPage <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="p-1.5 rounded-md border border-stoneBorder dark:border-pine-border disabled:opacity-40"
                    aria-label="Previous page"
                  >
                    <ChevronLeft className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={currentPage >= totalPages}
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    className="p-1.5 rounded-md border border-stoneBorder dark:border-pine-border disabled:opacity-40"
                    aria-label="Next page"
                  >
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {statusInfo?.desk_phone && (
          <div className="rounded-lg border border-stoneBorder dark:border-pine-border bg-white dark:bg-pine-elevated p-3 flex items-center justify-between gap-2 text-xs">
            <span className="text-charcoal-muted dark:text-[#A8AEA9]">
              Hospital Appointment Desk
            </span>
            <a
              href={`tel:${statusInfo.desk_phone.replace(/[^+\d]/g, '')}`}
              className="inline-flex items-center gap-1 font-mono font-medium text-forest dark:text-forest-bright hover:underline"
            >
              <PhoneCall className="w-3.5 h-3.5" />
              {statusInfo.desk_phone}
            </a>
          </div>
        )}
      </div>
    </Drawer>
  )
}
