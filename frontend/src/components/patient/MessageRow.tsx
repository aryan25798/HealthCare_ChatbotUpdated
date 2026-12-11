import { useState } from 'react'
import { Check, Copy, RefreshCw, User } from 'lucide-react'
import type { ChatMessage, DoctorRecord } from '../../types'
import { AegisLotusMark, Button, ErrorState, MarkdownText } from '../ui'
import { AppointmentReceiptCard } from './AppointmentReceiptCard'
import { EmergencyAlertCard } from './EmergencyAlertCard'
import { GuidanceCard } from './GuidanceCard'
import { InlineDoctorBrowser } from './InlineDoctorBrowser'

interface MessageRowProps {
  message: ChatMessage
  isLatestAssistant: boolean
  isStreaming: boolean
  stageLabel: string | null
  hospitalName: string
  emergencyPhone: string
  selectedDoctorName: string | null
  onSelectDoctor: (doctor: DoctorRecord, date?: string, time?: string) => void
  onExcludeDoctor: (doctor: DoctorRecord) => void
  onShowAlternatives: () => void
  onOpenFullPanel: () => void
  onRetry: (msgId: string, prompt: string) => void
}

export function MessageRow({
  message,
  isLatestAssistant,
  isStreaming,
  stageLabel,
  hospitalName,
  emergencyPhone,
  selectedDoctorName,
  onSelectDoctor,
  onExcludeDoctor,
  onShowAlternatives,
  onOpenFullPanel,
  onRetry,
}: MessageRowProps) {
  const [copied, setCopied] = useState(false)

  const handleCopy = async () => {
    if (!message.content) return
    try {
      await navigator.clipboard.writeText(message.content)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      // ignore clipboard permission denial
    }
  }

  if (message.role === 'user') {
    return (
      <div className="flex items-start justify-end gap-2.5 animate-fadeUp">
        <div className="max-w-[82%] sm:max-w-[70%] space-y-1">
          <div className="rounded-2xl rounded-br-sm bg-[#CFE4DF]/95 dark:bg-[#1B3B35]/95 border border-[#BBD6CF] dark:border-[#29544B] px-4 py-2.5 text-[#132A26] dark:text-[#EDF3F1] shadow-[0_2px_12px_rgba(16,44,40,0.05)]">
            <p className="text-[15px] leading-relaxed whitespace-pre-wrap break-words">
              {message.content}
            </p>
          </div>
          <p className="text-[10px] text-charcoal-subtle dark:text-[#768C87] text-right pr-1">
            {message.timestamp}
          </p>
        </div>
        <span
          aria-hidden="true"
          className="hidden sm:flex h-8 w-8 rounded-full border border-stoneBorder dark:border-pine-border bg-white/90 dark:bg-pine-surface/90 items-center justify-center text-charcoal-muted dark:text-[#A7BAB5] flex-shrink-0 mt-0.5"
        >
          <User className="w-4 h-4" />
        </span>
      </div>
    )
  }

  const meta = message.meta
  const verifiedFromRoster =
    meta?.mcp_server_used === 'mcp_specialist_sql' ||
    meta?.mcp_server_used === 'mcp_general_excel' ||
    meta?.mcp_server_used === 'recovered_mcp'

  const showThinking =
    isLatestAssistant && isStreaming && !message.content && !message.error

  const showStructuredClinicalCards =
    meta?.response_type === 'doctor_results' ||
    meta?.response_type === 'appointment_options'

  const departmentBadge =
    meta && !meta.emergency_flag && meta.speciality_or_issue && (
      showStructuredClinicalCards || meta.response_type === 'booking_confirmation'
    )
      ? meta.speciality_or_issue
      : null

  return (
    <article className="flex items-start gap-2.5 sm:gap-3 animate-fadeUp group">
      <div className="mt-1 flex-shrink-0 hidden sm:block">
        <AegisLotusMark size={28} />
      </div>

      <div className="flex-1 min-w-0 rounded-2xl border border-stoneBorder/90 dark:border-pine-border bg-white/86 dark:bg-pine-surface/88 backdrop-blur-md px-4 py-3.5 sm:px-5 sm:py-4 shadow-[0_4px_24px_rgba(16,44,40,0.06)] space-y-3">
        {/* Coordinator Header — Zero robot avatar, zero AI/MCP metadata */}
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0 flex-wrap">
            <span className="text-xs font-semibold text-forest dark:text-forest-bright">
              Aegis Care Coordinator
            </span>
            {departmentBadge && (
              <>
                <span aria-hidden="true" className="text-charcoal-subtle/50">
                  ·
                </span>
                <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-forest-soft dark:bg-[#1C332B] text-forest dark:text-[#A3D5C3]">
                  {departmentBadge}
                </span>
              </>
            )}
          </div>

          <div className="flex items-center gap-1.5 flex-shrink-0">
            {message.stopped && (
              <span className="text-[10px] font-medium px-1.5 py-0.5 rounded bg-stoneWarm dark:bg-pine-elevated text-charcoal-muted dark:text-[#A7BAB5]">
                Stopped
              </span>
            )}
            <span className="text-[10px] text-charcoal-subtle dark:text-[#768C87]">
              {message.timestamp}
            </span>
            {message.content && (
              <button
                type="button"
                onClick={() => void handleCopy()}
                aria-label="Copy response"
                title="Copy response"
                className="p-1 rounded-md text-charcoal-subtle hover:text-charcoal dark:hover:text-[#EDF3F1] hover:bg-stoneWarm dark:hover:bg-pine-elevated transition-colors sm:opacity-0 sm:group-hover:opacity-100 focus:opacity-100"
              >
                {copied ? (
                  <Check className="w-3.5 h-3.5 text-forest dark:text-forest-bright" />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
              </button>
            )}
          </div>
        </div>

        {showThinking ? (
          <div
            role="status"
            aria-live="polite"
            className="space-y-3 py-0.5"
          >
            <div className="inline-flex items-center gap-2.5 px-3 py-1.5 rounded-full bg-forest-soft/80 dark:bg-[#162C25]/90 border border-forest/15 dark:border-forest-bright/20 text-xs font-medium text-forest dark:text-[#A3D5C3]">
              <span className="relative flex items-center justify-center w-4 h-4 flex-shrink-0" aria-hidden="true">
                <svg className="w-4 h-4 animate-spin" style={{ animationDuration: '1.35s' }} viewBox="0 0 24 24" fill="none">
                  <circle
                    cx="12"
                    cy="12"
                    r="9.5"
                    stroke="currentColor"
                    strokeOpacity="0.2"
                    strokeWidth="2.25"
                  />
                  <path
                    d="M12 2.5A9.5 9.5 0 0 1 21.5 12"
                    stroke="currentColor"
                    strokeWidth="2.25"
                    strokeLinecap="round"
                  />
                </svg>
                <span className="absolute w-1.5 h-1.5 rounded-full bg-forest dark:bg-forest-bright animate-pulse" />
              </span>
              <span className="tracking-[-0.005em]">
                {stageLabel || 'Preparing your care guidance'}
              </span>
            </div>

            <div className="space-y-2 max-w-md" aria-hidden="true">
              <div className="h-2.5 w-4/5 rounded-full bg-stoneWarm/90 dark:bg-pine-elevated/85 animate-pulse" />
              <div
                className="h-2.5 w-3/5 rounded-full bg-stoneWarm/70 dark:bg-pine-elevated/60 animate-pulse"
                style={{ animationDelay: '180ms' }}
              />
            </div>
          </div>
        ) : message.error ? (
          <div className="space-y-2">
            <ErrorState message={message.error} />
            {message.failedPrompt && (
              <Button
                size="xs"
                variant="secondary"
                onClick={() => onRetry(message.id, message.failedPrompt!)}
              >
                <RefreshCw className="w-3 h-3" />
                Retry message
              </Button>
            )}
          </div>
        ) : (
          <div className="space-y-1">
            <MarkdownText content={message.content} />
            {isLatestAssistant && isStreaming && message.streaming && (
              <span
                aria-hidden="true"
                className="inline-block w-[2px] h-[1.05em] align-middle bg-forest dark:bg-forest-bright rounded-full animate-pulse ml-0.5"
              />
            )}
          </div>
        )}

        {/* Urgent Emergency Care Directive */}
        {meta?.emergency_flag && (
          <EmergencyAlertCard
            category={meta.emergency_category}
            emergencyPhone={emergencyPhone}
            hospitalName={hospitalName}
          />
        )}

        {/* Confirmed Appointment Receipt */}
        {message.confirmedAppointment && (
          <AppointmentReceiptCard appointment={message.confirmedAppointment} />
        )}

        {/* Pre-Consultation Steps & Physician Directory — rendered ONLY for discovery responses */}
        {meta && !meta.emergency_flag && !meta.fallback_triggered && meta.response_type === 'doctor_results' && (
          <div className="space-y-3 pt-1">
            {meta.guidance_steps && meta.guidance_steps.length > 0 && (
              <GuidanceCard
                specialityOrIssue={meta.speciality_or_issue}
                careType={meta.care_type}
                steps={meta.guidance_steps}
              />
            )}

            {meta.doctors && meta.doctors.length > 0 && (
              <InlineDoctorBrowser
                doctors={meta.doctors}
                specialityOrIssue={meta.speciality_or_issue}
                verifiedFromRoster={verifiedFromRoster}
                selectedDoctorName={selectedDoctorName}
                disabled={isStreaming}
                onSelectDoctor={onSelectDoctor}
                onExcludeDoctor={onExcludeDoctor}
                onShowAlternatives={onShowAlternatives}
                onOpenFullPanel={onOpenFullPanel}
              />
            )}
          </div>
        )}
      </div>
    </article>
  )
}
