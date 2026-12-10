import { useState } from 'react'
import { Check, Copy, RefreshCw } from 'lucide-react'
import type { ChatMessage, DoctorRecord } from '../../types'
import { AegisLogo, Button, ErrorState, MarkdownText } from '../ui'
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
      // ignore clipboard permission denials
    }
  }

  if (message.role === 'user') {
    return (
      <div className="flex justify-end animate-fadeUp">
        <div className="max-w-[85%] sm:max-w-[75%] rounded-2xl rounded-br-sm bg-slate-900 dark:bg-aegis-navyElevated border border-slate-800 dark:border-aegis-navyBorder px-4 py-2.5 text-slate-50 shadow-xs">
          <p className="text-[14px] leading-relaxed whitespace-pre-wrap break-words">
            {message.content}
          </p>
          <p className="mt-1 text-[10px] text-slate-400 text-right">
            {message.timestamp}
          </p>
        </div>
      </div>
    )
  }

  const meta = message.meta
  const verifiedFromMcp =
    meta?.mcp_server_used === 'mcp_specialist_sql' ||
    meta?.mcp_server_used === 'mcp_general_excel' ||
    meta?.mcp_server_used === 'recovered_mcp'

  const showThinking = isLatestAssistant && isStreaming && !message.content && !message.error

  return (
    <div className="flex items-start gap-3 animate-fadeUp group">
      <div className="mt-0.5 flex-shrink-0">
        <AegisLogo size={26} />
      </div>

      <div className="flex-1 min-w-0 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <span className="text-xs font-semibold text-slate-900 dark:text-slate-100">
              Aegis Care Coordinator
            </span>
            {meta?.intent && !meta.emergency_flag && (
              <span className="text-[10px] font-medium px-1.5 py-0.5 rounded bg-slate-100 dark:bg-aegis-navyElevated text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-aegis-navyBorder">
                {meta.intent}
                {meta.speciality_or_issue ? ` · ${meta.speciality_or_issue}` : ''}
              </span>
            )}
          </div>

          <div className="flex items-center gap-1.5 flex-shrink-0">
            <span className="text-[10px] text-slate-400">{message.timestamp}</span>
            {message.content && (
              <button
                type="button"
                onClick={() => void handleCopy()}
                aria-label="Copy assistant response"
                className="p-1 rounded-md text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors sm:opacity-0 sm:group-hover:opacity-100 focus:opacity-100"
              >
                {copied ? (
                  <Check className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
              </button>
            )}
          </div>
        </div>

        {showThinking ? (
          <div className="inline-flex items-center gap-2.5 px-3 py-2 rounded-lg bg-slate-100/80 dark:bg-aegis-navyElevated/70 border border-slate-200/70 dark:border-aegis-navyBorder text-xs text-slate-600 dark:text-slate-300">
            <span className="flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-aegis-teal dark:bg-teal-400 animate-typingDot1" />
              <span className="w-1.5 h-1.5 rounded-full bg-aegis-teal dark:bg-teal-400 animate-typingDot2" />
              <span className="w-1.5 h-1.5 rounded-full bg-aegis-teal dark:bg-teal-400 animate-typingDot3" />
            </span>
            <span>{stageLabel || 'Evaluating clinical triage'}...</span>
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
                Retry request
              </Button>
            )}
          </div>
        ) : (
          <MarkdownText content={message.content} />
        )}

        {/* Emergency Directive Card */}
        {meta?.emergency_flag && (
          <EmergencyAlertCard
            category={meta.emergency_category}
            emergencyPhone={emergencyPhone}
            hospitalName={hospitalName}
          />
        )}

        {/* Confirmed Appointment Receipt Card */}
        {message.confirmedAppointment && (
          <AppointmentReceiptCard appointment={message.confirmedAppointment} />
        )}

        {/* Structured Clinical Guidance & Inline Doctor Discovery */}
        {isLatestAssistant && meta && !meta.emergency_flag && !meta.fallback_triggered && (
          <div className="space-y-2.5 pt-1">
            {meta.guidance_steps && meta.guidance_steps.length > 0 && (
              <GuidanceCard
                specialityOrIssue={meta.speciality_or_issue}
                careType={meta.care_type}
                steps={meta.guidance_steps}
                compact
              />
            )}

            {meta.doctors && meta.doctors.length > 0 && (
              <InlineDoctorBrowser
                doctors={meta.doctors}
                specialityOrIssue={meta.speciality_or_issue}
                verifiedFromMcp={verifiedFromMcp}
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

        {meta?.llm_provider && meta.llm_provider !== 'deterministic' && (
          <p className="text-[10px] text-slate-400 dark:text-slate-500">
            Routed via {meta.llm_provider} ({meta.llm_model}) · {meta.latency_ms} ms
          </p>
        )}
      </div>
    </div>
  )
}
