import { useMemo, useState } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  PhoneCall,
  Search,
  Stethoscope,
  X,
} from 'lucide-react'
import type { Appointment, DoctorRecord, SystemStatus } from '../../types'
import { Button, Drawer, EmptyState } from '../ui'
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

const PAGE_SIZE = 6

function PanelInner({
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
}: Omit<ContextualCarePanelProps, 'open' | 'onClose'>) {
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

  const verifiedFromMcp =
    mcpServerUsed === 'mcp_specialist_sql' ||
    mcpServerUsed === 'mcp_general_excel' ||
    mcpServerUsed === 'recovered_mcp'

  const hasContent =
    Boolean(emergencyCategory) ||
    Boolean(latestAppointment) ||
    guidanceSteps.length > 0 ||
    doctors.length > 0

  if (!hasContent) {
    return (
      <EmptyState
        icon={<Stethoscope className="w-5 h-5" />}
        title="No active care context yet"
        description="Start describing your symptoms in the conversation to populate verified physicians and preparation steps here."
      />
    )
  }

  return (
    <div className="space-y-4">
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
            <div>
              <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                Available Physicians ({doctors.length})
              </h3>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Compare verified doctors or check live slots
              </p>
            </div>
            {doctors.length > 1 && (
              <Button
                size="xs"
                variant="subtle"
                disabled={disabled}
                onClick={onShowAlternatives}
              >
                Show others
              </Button>
            )}
          </div>

          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
                setPage(1)
              }}
              placeholder="Search physician..."
              className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-800 dark:text-slate-100"
            />
          </div>

          <div className="space-y-2.5">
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

          {totalPages > 1 && (
            <div className="flex items-center justify-between pt-2 border-t border-slate-200 dark:border-aegis-navyBorder text-[11px] text-slate-500 dark:text-slate-400">
              <span>
                Page {currentPage} of {totalPages}
              </span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={currentPage <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="p-1 rounded border border-slate-200 dark:border-aegis-navyBorder disabled:opacity-40"
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  disabled={currentPage >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  className="p-1 rounded border border-slate-200 dark:border-aegis-navyBorder disabled:opacity-40"
                >
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {statusInfo?.desk_phone && (
        <div className="rounded-xl border border-slate-200 dark:border-aegis-navyBorder bg-slate-50/70 dark:bg-aegis-navyElevated/50 p-3 flex items-center justify-between gap-2 text-[11px]">
          <span className="text-slate-600 dark:text-slate-300">
            Hospital Care Desk
          </span>
          <a
            href={`tel:${statusInfo.desk_phone.replace(/[^+\d]/g, '')}`}
            className="inline-flex items-center gap-1 font-mono font-medium text-aegis-teal dark:text-teal-400 hover:underline"
          >
            <PhoneCall className="w-3 h-3" />
            {statusInfo.desk_phone}
          </a>
        </div>
      )}
    </div>
  )
}

export function ContextualCarePanel(props: ContextualCarePanelProps) {
  if (!props.open) return null

  return (
    <>
      {/* Desktop Collapsible Side Panel (>= 1280px) */}
      <aside className="hidden xl:flex flex-col w-[380px] flex-shrink-0 border-l border-slate-200 dark:border-aegis-navyBorder bg-white/70 dark:bg-aegis-navySurface/80 animate-panelIn">
        <div className="px-4 py-3 border-b border-slate-200 dark:border-aegis-navyBorder flex items-center justify-between gap-2">
          <div className="min-w-0">
            <h2 className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
              Clinical Care Context
            </h2>
            <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
              {props.specialityOrIssue || 'Live guidance & roster'}
            </p>
          </div>
          <button
            type="button"
            onClick={props.onClose}
            aria-label="Collapse care context panel"
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4">
          <PanelInner {...props} />
        </div>
      </aside>

      {/* Tablet Slide-Over & Mobile Bottom Sheet (< 1280px) */}
      <div className="xl:hidden">
        <Drawer
          open={props.open}
          onClose={props.onClose}
          title="Clinical Care Context"
          subtitle={props.specialityOrIssue || 'Live guidance & physician roster'}
        >
          <PanelInner {...props} />
        </Drawer>
      </div>
    </>
  )
}
