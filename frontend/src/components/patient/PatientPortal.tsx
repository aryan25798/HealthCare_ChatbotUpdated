import { useState } from 'react'
import { PhoneCall } from 'lucide-react'
import type { DoctorRecord } from '../../types'
import { AtmosphericBackground } from './AtmosphericBackground'
import { ChatComposer } from './ChatComposer'
import { ContextualCarePanel } from './ContextualCarePanel'
import { ConversationFeed } from './ConversationFeed'
import { GuidedBookingFlow } from './GuidedBookingFlow'
import { PatientHeader } from './PatientHeader'
import { usePatientSession } from './usePatientSession'
import { WelcomeView } from './WelcomeView'

export function PatientPortal() {
  const {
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
    stopGeneration,
    retryMessage,
    startNewSession,
    appendConfirmedAppointment,
  } = usePatientSession()

  const [drawerOpen, setDrawerOpen] = useState(false)
  const [bookingOpen, setBookingOpen] = useState(false)
  const [bookingDoctor, setBookingDoctor] = useState<DoctorRecord | null>(null)
  const [bookingDate, setBookingDate] = useState<string | undefined>(undefined)
  const [bookingTime, setBookingTime] = useState<string | undefined>(undefined)

  const hasCareContext =
    activeDoctors.length > 0 ||
    guidanceSteps.length > 0 ||
    Boolean(latestAppointment) ||
    Boolean(emergencyCategory)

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
    void sendMessage('Show me other doctors.')
  }

  const handleNewSession = () => {
    setDrawerOpen(false)
    setBookingOpen(false)
    startNewSession()
  }

  const hospitalName =
    statusInfo?.hospital_name || 'Aegis Multi-Specialty Hospital'
  const emergencyPhone =
    statusInfo?.emergency_phone || '108 / +91-11-4000-0911'

  const showWelcome = messages.length === 0 && !recovering

  return (
    <div className="relative h-[100dvh] flex flex-col text-charcoal dark:text-[#EDF3F1] overflow-hidden">
      <AtmosphericBackground hasActiveChat={messages.length > 0} />

      <PatientHeader
        hospitalName={hospitalName}
        hasMessages={messages.length > 0}
        doctorCount={activeDoctors.length}
        hasCareContext={hasCareContext}
        onOpenCareDrawer={() => setDrawerOpen(true)}
        onNewSession={handleNewSession}
      />

      {/* Urgent Clinical Emergency Banner (shown only when emergency safety triggers) */}
      {emergencyCategory && (
        <div
          role="alert"
          className="relative z-20 flex-shrink-0 bg-red-700/95 text-white border-b border-red-800 px-4 sm:px-6 py-2.5 backdrop-blur-sm"
        >
          <div className="max-w-5xl mx-auto flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-medium min-w-0 truncate">
              <strong className="font-semibold">
                Urgent Care Notice ({emergencyCategory}):
              </strong>{' '}
              Proceed immediately to the nearest Emergency Department.
            </p>
            <a
              href={`tel:${emergencyPhone.split('/')[0].replace(/[^+\d]/g, '')}`}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-md bg-white text-red-800 text-xs font-semibold flex-shrink-0"
            >
              <PhoneCall className="w-3.5 h-3.5" />
              {emergencyPhone}
            </a>
          </div>
        </div>
      )}

      {/* Full-Screen Conversation Canvas */}
      <main className="relative z-10 flex-1 min-h-0 flex flex-col">
        {showWelcome ? (
          <WelcomeView
            disabled={sending}
            onSend={(text) => void sendMessage(text)}
          />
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
            onOpenFullPanel={() => setDrawerOpen(true)}
            onRetry={retryMessage}
          />
        )}
      </main>

      {/* Consistent Bottom-Anchored Message Composer */}
      <ChatComposer
        loading={sending}
        isGenerating={sending}
        emergencyPhone={emergencyPhone}
        onSend={(text) => void sendMessage(text)}
        onStop={stopGeneration}
      />

      {/* On-Demand Contextual Care Drawer */}
      <ContextualCarePanel
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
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
