import { useEffect, useState } from 'react'
import { PhoneCall, ShieldAlert } from 'lucide-react'
import type { DoctorRecord } from '../../types'
import { ChatComposer } from './ChatComposer'
import { ContextualCarePanel } from './ContextualCarePanel'
import { ConversationFeed } from './ConversationFeed'
import { GuidedBookingFlow } from './GuidedBookingFlow'
import { PatientHeader } from './PatientHeader'
import { usePatientSession } from './usePatientSession'
import { WelcomeView } from './WelcomeView'

export function PatientPortal() {
  const {
    sessionId,
    statusInfo,
    messages,
    recovering,
    sending,
    stageLabel,
    emergencyCategory,
    activeDoctors,
    guidanceSteps,
    specialityOrIssue,
    careType,
    mcpServerUsed,
    lastSymptoms,
    latestAppointment,
    sendMessage,
    retryMessage,
    startNewSession,
    appendConfirmedAppointment,
  } = usePatientSession()

  const [panelOpen, setPanelOpen] = useState(false)
  const [bookingOpen, setBookingOpen] = useState(false)
  const [bookingDoctor, setBookingDoctor] = useState<DoctorRecord | null>(null)
  const [bookingDate, setBookingDate] = useState<string | undefined>(undefined)
  const [bookingTime, setBookingTime] = useState<string | undefined>(undefined)

  const contextCount =
    activeDoctors.length +
    (guidanceSteps.length > 0 ? 1 : 0) +
    (latestAppointment ? 1 : 0)

  // Auto-open desktop contextual panel smoothly once physicians arrive on large screens
  useEffect(() => {
    if (
      activeDoctors.length > 0 &&
      typeof window !== 'undefined' &&
      window.innerWidth >= 1280
    ) {
      setPanelOpen(true)
    }
  }, [activeDoctors.length])

  const openBookingForDoctor = (
    doc: DoctorRecord,
    date?: string,
    time?: string
  ) => {
    setBookingDoctor(doc)
    setBookingDate(date)
    setBookingTime(time)
    setBookingOpen(true)
  }

  const handleExcludeDoctor = (doc: DoctorRecord) => {
    void sendMessage(`I don't want ${doc.doctor_name}. Show me other doctors.`)
  }

  const handleShowAlternatives = () => {
    void sendMessage('Show me other available doctors.')
  }

  const handleNewSession = () => {
    setPanelOpen(false)
    setBookingOpen(false)
    startNewSession()
  }

  const hospitalName =
    statusInfo?.hospital_name || 'Aegis Multi-Specialty Hospital'
  const emergencyPhone =
    statusInfo?.emergency_phone || '108 / +91-11-4000-0911'

  return (
    <div className="h-[100dvh] flex flex-col bg-aegis-canvas dark:bg-aegis-navy text-slate-900 dark:text-slate-100 overflow-hidden">
      <PatientHeader
        statusInfo={statusInfo}
        sessionId={sessionId}
        contextCount={contextCount}
        panelOpen={panelOpen}
        onTogglePanel={() => setPanelOpen((o) => !o)}
        onNewSession={handleNewSession}
      />

      {/* Persistent High-Contrast Emergency Strip when triggered */}
      {emergencyCategory && (
        <div
          role="alert"
          className="flex-shrink-0 bg-red-600 text-white border-b border-red-700 px-3 sm:px-6 py-2.5"
        >
          <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-medium min-w-0">
              <ShieldAlert className="w-4 h-4 flex-shrink-0" />
              <span className="truncate">
                <strong>EMERGENCY ALERT ({emergencyCategory}):</strong> Proceed immediately to the nearest Emergency Department.
              </span>
            </div>
            <a
              href={`tel:${emergencyPhone.split('/')[0].replace(/[^+\d]/g, '')}`}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-md bg-white text-red-700 text-xs font-bold flex-shrink-0"
            >
              <PhoneCall className="w-3.5 h-3.5" />
              {emergencyPhone}
            </a>
          </div>
        </div>
      )}

      {/* Main Conversational Workspace + Adaptive Contextual Panel */}
      <div className="flex-1 min-h-0 flex overflow-hidden">
        <main className="flex-1 min-w-0 flex flex-col">
          {messages.length === 0 && !recovering ? (
            <div className="flex-1 overflow-y-auto flex flex-col">
              <WelcomeView
                hospitalName={hospitalName}
                disabled={sending}
                onSelectPrompt={(prompt) => void sendMessage(prompt)}
              />
            </div>
          ) : (
            <ConversationFeed
              messages={messages}
              isStreaming={sending}
              stageLabel={stageLabel}
              hospitalName={hospitalName}
              emergencyPhone={emergencyPhone}
              selectedDoctorName={bookingDoctor?.doctor_name || null}
              onSelectDoctor={openBookingForDoctor}
              onExcludeDoctor={handleExcludeDoctor}
              onShowAlternatives={handleShowAlternatives}
              onOpenFullPanel={() => setPanelOpen(true)}
              onRetry={retryMessage}
            />
          )}

          <ChatComposer
            loading={sending}
            onSend={(text) => void sendMessage(text)}
          />
        </main>

        <ContextualCarePanel
          open={panelOpen}
          onClose={() => setPanelOpen(false)}
          statusInfo={statusInfo}
          emergencyCategory={emergencyCategory}
          specialityOrIssue={specialityOrIssue}
          careType={careType}
          mcpServerUsed={mcpServerUsed}
          guidanceSteps={guidanceSteps}
          doctors={activeDoctors}
          selectedDoctorName={bookingDoctor?.doctor_name || null}
          latestAppointment={latestAppointment}
          disabled={sending}
          onSelectDoctor={openBookingForDoctor}
          onExcludeDoctor={handleExcludeDoctor}
          onShowAlternatives={handleShowAlternatives}
        />
      </div>

      <GuidedBookingFlow
        open={bookingOpen}
        initialDoctor={bookingDoctor}
        initialDate={bookingDate}
        initialTime={bookingTime}
        availableDoctors={activeDoctors}
        specialityOrIssue={specialityOrIssue}
        careType={careType}
        symptomsSummary={lastSymptoms}
        onClose={() => setBookingOpen(false)}
        onBooked={appendConfirmedAppointment}
      />
    </div>
  )
}
