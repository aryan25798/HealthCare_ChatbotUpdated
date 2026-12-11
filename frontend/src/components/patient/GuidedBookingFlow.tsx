import { useEffect, useMemo, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  Calendar,
  Check,
  Clock,
  Printer,
  Search,
} from 'lucide-react'
import { api, ApiError } from '../../api/client'
import type { Appointment, DoctorRecord, TimeSlot } from '../../types'
import { Button, ErrorState, Modal, Skeleton, useToast } from '../ui'

interface GuidedBookingFlowProps {
  open: boolean
  initialDoctor: DoctorRecord | null
  initialDate?: string
  initialTime?: string
  availableDoctors: DoctorRecord[]
  specialityOrIssue: string | null
  careType: 'Specialised' | 'General' | null
  symptomsSummary: string
  onClose: () => void
  onBooked: (appointment: Appointment) => void
}

const STAGES = [
  { id: 1, label: 'Patient' },
  { id: 2, label: 'Physician' },
  { id: 3, label: 'Date' },
  { id: 4, label: 'Time' },
  { id: 5, label: 'Review' },
  { id: 6, label: 'Confirmed' },
]

function getOffsetDate(days: number): string {
  const d = new Date()
  d.setDate(d.getDate() + days)
  const year = d.getFullYear()
  const month = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

export function GuidedBookingFlow({
  open,
  initialDoctor,
  initialDate,
  initialTime,
  availableDoctors,
  specialityOrIssue,
  careType,
  symptomsSummary,
  onClose,
  onBooked,
}: GuidedBookingFlowProps) {
  const { pushToast } = useToast()

  const [stage, setStage] = useState<number>(1)
  const [fullName, setFullName] = useState('')
  const [age, setAge] = useState('')
  const [gender, setGender] = useState('Female')
  const [phone, setPhone] = useState('')
  const [email, setEmail] = useState('')
  const [bloodGroup, setBloodGroup] = useState('')
  const [emergencyContact, setEmergencyContact] = useState('')
  const [notes, setNotes] = useState('')

  const [doctorSearch, setDoctorSearch] = useState('')
  const [selectedDoctorName, setSelectedDoctorName] = useState('')
  const [appointmentDate, setAppointmentDate] = useState(getOffsetDate(1))
  const [appointmentTime, setAppointmentTime] = useState('')

  const [slots, setSlots] = useState<TimeSlot[]>([])
  const [loadingSlots, setLoadingSlots] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirmedAppt, setConfirmedAppt] = useState<Appointment | null>(null)

  useEffect(() => {
    if (!open) return
    setStage(1)
    setError(null)
    setConfirmedAppt(null)
    setNotes(symptomsSummary)
    setSelectedDoctorName(
      initialDoctor?.doctor_name || availableDoctors[0]?.doctor_name || ''
    )
    setAppointmentDate(initialDate || getOffsetDate(1))
    setAppointmentTime(initialTime || '')
    setDoctorSearch('')
  }, [open, initialDoctor, initialDate, initialTime, availableDoctors, symptomsSummary])

  const loadSlots = async (docName: string, dateStr: string, preserveTime = false) => {
    if (!docName || !dateStr) return
    setLoadingSlots(true)
    setError(null)
    try {
      const res = await api.getSlots(docName, dateStr)
      setSlots(res.slots)
      if (
        !preserveTime ||
        !res.slots.some((s) => s.time === appointmentTime && s.available)
      ) {
        const firstAvailable = res.slots.find((s) => s.available)
        setAppointmentTime(firstAvailable ? firstAvailable.time : '')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to fetch clinic slots.')
      setSlots([])
    } finally {
      setLoadingSlots(false)
    }
  }

  useEffect(() => {
    if (open && stage === 4 && selectedDoctorName && appointmentDate) {
      void loadSlots(selectedDoctorName, appointmentDate, Boolean(initialTime))
    }
  }, [open, stage, selectedDoctorName, appointmentDate])

  const filteredDoctors = useMemo(() => {
    const q = doctorSearch.trim().toLowerCase()
    if (!q) return availableDoctors
    return availableDoctors.filter((d) => d.doctor_name.toLowerCase().includes(q))
  }, [availableDoctors, doctorSearch])

  const validatePatientInfo = (): boolean => {
    if (fullName.trim().length < 2) {
      setError('Full name must be at least 2 characters.')
      return false
    }
    const parsedAge = Number(age)
    if (!age || Number.isNaN(parsedAge) || parsedAge < 0 || parsedAge > 120) {
      setError('Please enter a valid age between 0 and 120.')
      return false
    }
    const digits = phone.replace(/\D/g, '')
    if (digits.length < 7 || digits.length > 15) {
      setError('Please enter a valid phone number (7 to 15 digits).')
      return false
    }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim())) {
      setError('Please enter a valid email address.')
      return false
    }
    setError(null)
    return true
  }

  const handleNext = () => {
    setError(null)
    if (stage === 1) {
      if (!validatePatientInfo()) return
      setStage(2)
      return
    }
    if (stage === 2) {
      if (!selectedDoctorName) {
        setError('Please select a hospital physician.')
        return
      }
      setStage(3)
      return
    }
    if (stage === 3) {
      if (!appointmentDate) {
        setError('Please choose a preferred appointment date.')
        return
      }
      setStage(4)
      return
    }
    if (stage === 4) {
      if (!appointmentTime) {
        setError('Please select an available time slot.')
        return
      }
      setStage(5)
    }
  }

  const handleConfirmBooking = async () => {
    setError(null)
    setSubmitting(true)
    try {
      const res = await api.bookAppointment({
        full_name: fullName.trim(),
        age: Number(age),
        gender,
        phone: phone.trim(),
        email: email.trim(),
        doctor_name: selectedDoctorName,
        speciality_or_issue: specialityOrIssue,
        care_type: careType,
        appointment_date: appointmentDate,
        appointment_time: appointmentTime,
        symptoms_summary: notes.trim(),
        blood_group: bloodGroup.trim() || undefined,
        emergency_contact: emergencyContact.trim() || undefined,
      })
      setConfirmedAppt(res.appointment)
      setStage(6)
      onBooked(res.appointment)
      pushToast({
        variant: 'success',
        title: 'Appointment confirmed',
        description: `Reference ${res.appointment.appointment_id}`,
      })
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setError(err.message)
        setStage(4)
        await loadSlots(selectedDoctorName, appointmentDate)
      } else {
        setError(err instanceof Error ? err.message : 'Unable to complete booking.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  const quickDates = [
    { label: 'Today', value: getOffsetDate(0) },
    { label: 'Tomorrow', value: getOffsetDate(1) },
    { label: 'In 2 days', value: getOffsetDate(2) },
    { label: 'In 3 days', value: getOffsetDate(3) },
  ]

  const inputCls =
    'w-full px-3 py-2 text-xs sm:text-[13px] rounded-lg border border-stoneBorder dark:border-pine-border bg-white dark:bg-pine-elevated text-charcoal dark:text-[#F3F2EE] focus:outline-none focus:border-forest dark:focus:border-forest-bright'

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Schedule Your Consultation"
      subtitle={specialityOrIssue || 'Patient appointment registration'}
      maxWidth="2xl"
    >
      <div className="p-5 space-y-5">
        {/* Clean 6-Stage Stepper */}
        <nav aria-label="Appointment booking steps" className="grid grid-cols-6 gap-1.5">
          {STAGES.map((s) => {
            const done = stage > s.id || stage === 6
            const active = stage === s.id
            return (
              <div key={s.id} className="flex flex-col items-center gap-1 min-w-0">
                <div
                  className={`w-full h-1 rounded-full transition-colors ${
                    done
                      ? 'bg-forest dark:bg-forest-bright'
                      : active
                      ? 'bg-forest/70 dark:bg-forest-bright/70'
                      : 'bg-stoneBorder dark:bg-pine-border'
                  }`}
                />
                <span
                  className={`text-[10px] font-medium truncate max-w-full ${
                    active
                      ? 'text-forest dark:text-forest-bright font-semibold'
                      : done
                      ? 'text-charcoal dark:text-[#F3F2EE]'
                      : 'text-charcoal-subtle dark:text-[#7B827D]'
                  }`}
                >
                  {s.label}
                </span>
              </div>
            )
          })}
        </nav>

        {error && <ErrorState message={error} />}

        {/* Stage 1: Patient Details */}
        {stage === 1 && (
          <div className="space-y-3.5 animate-fadeUp">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="sm:col-span-2">
                <label className="block text-xs font-medium text-charcoal-muted dark:text-[#C5CAC6] mb-1">
                  Full Name *
                </label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="e.g. Aarohi Sharma"
                  className={inputCls}
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs font-medium text-charcoal-muted dark:text-[#C5CAC6] mb-1">
                    Age *
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={120}
                    required
                    value={age}
                    onChange={(e) => setAge(e.target.value)}
                    placeholder="34"
                    className={inputCls}
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-charcoal-muted dark:text-[#C5CAC6] mb-1">
                    Gender *
                  </label>
                  <select
                    value={gender}
                    onChange={(e) => setGender(e.target.value)}
                    className={inputCls}
                  >
                    <option value="Female">Female</option>
                    <option value="Male">Male</option>
                    <option value="Other">Other</option>
                  </select>
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-charcoal-muted dark:text-[#C5CAC6] mb-1">
                  Phone Number *
                </label>
                <input
                  type="tel"
                  required
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+91 9876543210"
                  className={inputCls}
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-charcoal-muted dark:text-[#C5CAC6] mb-1">
                  Email Address *
                </label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="patient@example.com"
                  className={inputCls}
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-charcoal-muted dark:text-[#C5CAC6] mb-1">
                  Blood Group (Optional)
                </label>
                <input
                  type="text"
                  value={bloodGroup}
                  onChange={(e) => setBloodGroup(e.target.value)}
                  placeholder="e.g. O+"
                  className={inputCls}
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-charcoal-muted dark:text-[#C5CAC6] mb-1">
                  Emergency Contact (Optional)
                </label>
                <input
                  type="text"
                  value={emergencyContact}
                  onChange={(e) => setEmergencyContact(e.target.value)}
                  placeholder="Name & phone"
                  className={inputCls}
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-charcoal-muted dark:text-[#C5CAC6] mb-1">
                Reason for visit / symptom notes
              </label>
              <textarea
                rows={2}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                className={inputCls}
              />
            </div>
          </div>
        )}

        {/* Stage 2: Physician Selection */}
        {stage === 2 && (
          <div className="space-y-3 animate-fadeUp">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-charcoal-subtle absolute left-3 top-2.5" />
              <input
                type="text"
                value={doctorSearch}
                onChange={(e) => setDoctorSearch(e.target.value)}
                placeholder="Search hospital physicians..."
                className="w-full pl-8 pr-3 py-2 text-xs rounded-lg border border-stoneBorder dark:border-pine-border bg-white dark:bg-pine-elevated text-charcoal dark:text-[#F3F2EE]"
              />
            </div>

            <div className="max-h-64 overflow-y-auto rounded-lg border border-stoneBorder dark:border-pine-border divide-y divide-stoneBorder/70 dark:divide-pine-border">
              {filteredDoctors.map((doc) => {
                const active = selectedDoctorName === doc.doctor_name
                return (
                  <button
                    key={doc.doctor_name}
                    type="button"
                    onClick={() => setSelectedDoctorName(doc.doctor_name)}
                    className={`w-full text-left p-3 flex items-center justify-between gap-3 transition-colors ${
                      active
                        ? 'bg-forest-soft dark:bg-[#1C332B]'
                        : 'bg-white dark:bg-pine-surface hover:bg-stoneWarm/60 dark:hover:bg-pine-elevated'
                    }`}
                  >
                    <div className="min-w-0">
                      <p className="text-xs font-semibold text-charcoal dark:text-[#F3F2EE] truncate">
                        {doc.doctor_name}
                      </p>
                      <p className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9] mt-0.5">
                        {doc.speciality_name || doc.issue_name || specialityOrIssue}
                      </p>
                    </div>
                    <span
                      className={`w-5 h-5 rounded-full flex items-center justify-center border flex-shrink-0 ${
                        active
                          ? 'bg-forest border-forest text-white'
                          : 'border-stoneBorder dark:border-pine-border'
                      }`}
                    >
                      {active && <Check className="w-3 h-3" />}
                    </span>
                  </button>
                )
              })}
            </div>
          </div>
        )}

        {/* Stage 3: Appointment Date */}
        {stage === 3 && (
          <div className="space-y-4 animate-fadeUp">
            <div>
              <p className="text-xs font-medium text-charcoal-muted dark:text-[#C5CAC6] mb-2">
                Select a date
              </p>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                {quickDates.map((d) => (
                  <button
                    key={d.value}
                    type="button"
                    onClick={() => setAppointmentDate(d.value)}
                    className={`p-2.5 rounded-lg border text-left transition-colors ${
                      appointmentDate === d.value
                        ? 'border-forest bg-forest-soft dark:bg-[#1C332B] text-forest dark:text-[#A3D5C3]'
                        : 'border-stoneBorder dark:border-pine-border hover:bg-stoneWarm dark:hover:bg-pine-elevated text-charcoal dark:text-[#F3F2EE]'
                    }`}
                  >
                    <span className="block text-xs font-semibold">{d.label}</span>
                    <span className="block text-[11px] font-mono text-charcoal-subtle dark:text-[#A8AEA9] mt-0.5">
                      {d.value}
                    </span>
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-charcoal-muted dark:text-[#C5CAC6] mb-1.5">
                Or choose another calendar date
              </label>
              <div className="relative max-w-xs">
                <Calendar className="w-4 h-4 text-charcoal-subtle absolute left-3 top-2.5 pointer-events-none" />
                <input
                  type="date"
                  min={getOffsetDate(0)}
                  max={getOffsetDate(30)}
                  value={appointmentDate}
                  onChange={(e) => setAppointmentDate(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 text-xs rounded-lg border border-stoneBorder dark:border-pine-border bg-white dark:bg-pine-elevated text-charcoal dark:text-[#F3F2EE]"
                />
              </div>
            </div>
          </div>
        )}

        {/* Stage 4: Live Available Time Slots */}
        {stage === 4 && (
          <div className="space-y-3 animate-fadeUp">
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="text-charcoal-muted dark:text-[#C5CAC6]">
                Availability for <strong className="text-charcoal dark:text-[#F3F2EE]">{selectedDoctorName}</strong> on{' '}
                <span className="font-mono">{appointmentDate}</span>
              </span>
              <button
                type="button"
                onClick={() => setStage(3)}
                className="text-forest dark:text-forest-bright font-medium hover:underline"
              >
                Change date
              </button>
            </div>

            {loadingSlots ? (
              <div className="grid grid-cols-3 sm:grid-cols-5 gap-2">
                {Array.from({ length: 10 }).map((_, i) => (
                  <Skeleton key={i} className="h-9 w-full" />
                ))}
              </div>
            ) : slots.filter((s) => s.available).length === 0 ? (
              <div className="rounded-lg border border-stoneBorder dark:border-pine-border bg-stoneWarm/50 dark:bg-pine-elevated/60 p-4 text-xs text-charcoal-muted dark:text-[#A7BAB5] flex flex-wrap items-center justify-between gap-2">
                <span>
                  No open time slots remain on {appointmentDate}. Please pick another date or physician.
                </span>
                <div className="flex items-center gap-2">
                  <Button size="xs" variant="secondary" onClick={() => setStage(3)}>
                    Pick another date
                  </Button>
                  <Button size="xs" variant="subtle" onClick={() => setStage(2)}>
                    Change physician
                  </Button>
                </div>
              </div>
            ) : (
              <div className="grid grid-cols-3 sm:grid-cols-5 gap-2">
                {slots
                  .filter((slot) => slot.available)
                  .map((slot) => {
                    const selected = appointmentTime === slot.time
                    return (
                      <button
                        key={slot.time}
                        type="button"
                        onClick={() => setAppointmentTime(slot.time)}
                        className={`py-2 px-2 rounded-lg text-xs font-mono border flex items-center justify-center gap-1.5 transition-colors ${
                          selected
                            ? 'bg-forest dark:bg-[#1E7C72] border-forest text-white'
                            : 'bg-white dark:bg-pine-elevated border-stoneBorder dark:border-pine-border hover:border-forest text-charcoal dark:text-[#EDF3F1]'
                        }`}
                      >
                        <Clock className="w-3 h-3" />
                        {slot.time}
                      </button>
                    )
                  })}
              </div>
            )}
          </div>
        )}

        {/* Stage 5: Review Details */}
        {stage === 5 && (
          <div className="space-y-3 animate-fadeUp">
            <div className="rounded-xl border border-stoneBorder dark:border-pine-border bg-ivory dark:bg-pine-elevated/60 p-4 grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div>
                <span className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9] block">
                  Patient
                </span>
                <p className="font-semibold text-charcoal dark:text-[#F3F2EE] mt-0.5">
                  {fullName} ({age} yrs · {gender})
                </p>
                <p className="text-charcoal-muted dark:text-[#A8AEA9] mt-0.5">
                  {phone} · {email}
                </p>
              </div>
              <div>
                <span className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9] block">
                  Consultation
                </span>
                <p className="font-semibold text-charcoal dark:text-[#F3F2EE] mt-0.5">
                  {selectedDoctorName}
                </p>
                <p className="text-charcoal-muted dark:text-[#A8AEA9] mt-0.5 font-mono">
                  {appointmentDate} at {appointmentTime}
                </p>
              </div>
              {notes.trim() && (
                <div className="sm:col-span-2 pt-2 border-t border-stoneBorder dark:border-pine-border">
                  <span className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9] block">
                    Visit notes
                  </span>
                  <p className="text-charcoal dark:text-[#E5E7E4] mt-0.5">{notes}</p>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Stage 6: Backend-Confirmed Receipt */}
        {stage === 6 && confirmedAppt && (
          <div className="space-y-4 animate-fadeUp">
            <div className="rounded-xl bg-[#F3F8F5] dark:bg-[#162620] border border-[#C6DDD2] dark:border-[#2C4D41] p-4 flex items-start gap-3">
              <span className="w-5 h-5 rounded-full bg-forest dark:bg-[#235E4C] text-white inline-flex items-center justify-center flex-shrink-0 mt-0.5">
                <Check className="w-3 h-3" />
              </span>
              <div>
                <h3 className="font-serif text-[16px] font-medium text-charcoal dark:text-[#F3F2EE]">
                  Your appointment is confirmed
                </h3>
                <p className="text-xs text-charcoal-muted dark:text-[#C5CAC6] mt-0.5">
                  Please arrive 15 minutes before your scheduled time with any prior test reports.
                </p>
              </div>
            </div>

            <div className="rounded-xl border border-stoneBorder dark:border-pine-border bg-ivory dark:bg-pine-elevated/60 p-4 grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div>
                <span className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9] block">
                  Confirmation Reference
                </span>
                <span className="font-mono text-sm font-semibold text-charcoal dark:text-[#F3F2EE]">
                  {confirmedAppt.appointment_id}
                </span>
              </div>
              <div>
                <span className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9] block">
                  Status
                </span>
                <span className="inline-block mt-0.5 px-2 py-0.5 rounded bg-forest-soft dark:bg-[#1C332B] text-forest dark:text-[#A3D5C3] font-medium">
                  {confirmedAppt.status}
                </span>
              </div>
              <div>
                <span className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9] block">
                  Patient
                </span>
                <span className="font-semibold text-charcoal dark:text-[#F3F2EE]">
                  {confirmedAppt.patient_name}
                </span>
              </div>
              <div>
                <span className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9] block">
                  Physician
                </span>
                <span className="font-semibold text-charcoal dark:text-[#F3F2EE]">
                  {confirmedAppt.doctor_name}
                </span>
              </div>
              <div>
                <span className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9] block">
                  Department / Focus
                </span>
                <span className="font-medium text-charcoal dark:text-[#E5E7E4]">
                  {confirmedAppt.speciality_or_issue}
                </span>
              </div>
              <div>
                <span className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9] block">
                  Date &amp; Time
                </span>
                <span className="font-mono font-semibold text-charcoal dark:text-[#F3F2EE]">
                  {confirmedAppt.appointment_date} · {confirmedAppt.appointment_time}
                </span>
              </div>
            </div>
          </div>
        )}

        {/* Modal Footer */}
        <div className="pt-3 border-t border-stoneBorder dark:border-pine-border flex items-center justify-between gap-2">
          {stage < 6 ? (
            <>
              <Button
                variant="ghost"
                onClick={() => (stage > 1 ? setStage((s) => s - 1) : onClose())}
              >
                <ArrowLeft className="w-3.5 h-3.5" />
                {stage > 1 ? 'Back' : 'Cancel'}
              </Button>

              {stage < 5 ? (
                <Button variant="primary" onClick={handleNext}>
                  Continue
                  <ArrowRight className="w-3.5 h-3.5" />
                </Button>
              ) : (
                <Button
                  variant="primary"
                  loading={submitting}
                  onClick={() => void handleConfirmBooking()}
                >
                  Confirm Appointment
                </Button>
              )}
            </>
          ) : (
            <div className="w-full flex items-center justify-end gap-2">
              <Button variant="secondary" onClick={() => window.print()}>
                <Printer className="w-3.5 h-3.5" />
                Print receipt
              </Button>
              <Button variant="primary" onClick={onClose}>
                Done
              </Button>
            </div>
          )}
        </div>
      </div>
    </Modal>
  )
}
