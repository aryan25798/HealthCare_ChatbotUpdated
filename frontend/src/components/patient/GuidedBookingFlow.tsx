import { useEffect, useMemo, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  BadgeCheck,
  Calendar,
  Check,
  CheckCircle2,
  Clock,
  Printer,
  Search,
  User,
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
  { id: 2, label: 'Doctor' },
  { id: 3, label: 'Date' },
  { id: 4, label: 'Slot' },
  { id: 5, label: 'Review' },
  { id: 6, label: 'Confirmed' },
]

function getOffsetDate(days: number): string {
  const d = new Date()
  d.setDate(d.getDate() + days)
  return d.toISOString().slice(0, 10)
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
      if (!preserveTime || !res.slots.some((s) => s.time === appointmentTime && s.available)) {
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
        setError('Please select a verified physician.')
        return
      }
      setStage(3)
      return
    }
    if (stage === 3) {
      if (!appointmentDate) {
        setError('Please choose an appointment date.')
        return
      }
      setStage(4)
      return
    }
    if (stage === 4) {
      if (!appointmentTime) {
        setError('Please choose an available time slot.')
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
        description: `Reference ${res.appointment.appointment_id} scheduled.`,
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

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Schedule Consultation"
      subtitle={specialityOrIssue ? `${specialityOrIssue} · ${careType || 'Care'}` : 'Guided patient intake'}
      maxWidth="2xl"
    >
      <div className="p-5 space-y-5">
        {/* 6-Stage Progress Stepper */}
        <nav aria-label="Booking progress" className="grid grid-cols-6 gap-1.5">
          {STAGES.map((s) => {
            const done = stage > s.id || stage === 6
            const active = stage === s.id
            return (
              <div key={s.id} className="flex flex-col items-center gap-1 min-w-0">
                <div
                  className={`w-full h-1.5 rounded-full transition-colors ${
                    done
                      ? 'bg-emerald-500'
                      : active
                      ? 'bg-aegis-teal dark:bg-teal-400'
                      : 'bg-slate-200 dark:bg-aegis-navyBorder'
                  }`}
                />
                <span
                  className={`text-[10px] font-medium truncate max-w-full ${
                    active
                      ? 'text-aegis-teal dark:text-teal-300 font-semibold'
                      : done
                      ? 'text-emerald-700 dark:text-emerald-400'
                      : 'text-slate-400'
                  }`}
                >
                  {s.label}
                </span>
              </div>
            )
          })}
        </nav>

        {error && <ErrorState message={error} />}

        {/* Stage 1: Patient Information */}
        {stage === 1 && (
          <div className="space-y-3.5 animate-fadeUp">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="sm:col-span-2">
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Full Name *
                </label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="e.g. Aarohi Sharma"
                  className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-teal-500/40"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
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
                    className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-teal-500/40"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Gender *
                  </label>
                  <select
                    value={gender}
                    onChange={(e) => setGender(e.target.value)}
                    className="w-full px-2 py-2 text-xs rounded-lg border border-slate-300 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100"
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
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Phone Number *
                </label>
                <input
                  type="tel"
                  required
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+91 9876543210"
                  className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-teal-500/40"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Email Address *
                </label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="patient@example.com"
                  className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-teal-500/40"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Blood Group (Optional)
                </label>
                <input
                  type="text"
                  value={bloodGroup}
                  onChange={(e) => setBloodGroup(e.target.value)}
                  placeholder="e.g. O+"
                  className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Emergency Contact (Optional)
                </label>
                <input
                  type="text"
                  value={emergencyContact}
                  onChange={(e) => setEmergencyContact(e.target.value)}
                  placeholder="Name & phone"
                  className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Symptom Notes for Physician
              </label>
              <textarea
                rows={2}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100"
              />
            </div>
          </div>
        )}

        {/* Stage 2: Doctor Selection */}
        {stage === 2 && (
          <div className="space-y-3 animate-fadeUp">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                value={doctorSearch}
                onChange={(e) => setDoctorSearch(e.target.value)}
                placeholder="Search verified physicians..."
                className="w-full pl-8 pr-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100"
              />
            </div>

            <div className="max-h-64 overflow-y-auto space-y-2 pr-1">
              {filteredDoctors.map((doc) => {
                const active = selectedDoctorName === doc.doctor_name
                return (
                  <button
                    key={doc.doctor_name}
                    type="button"
                    onClick={() => setSelectedDoctorName(doc.doctor_name)}
                    className={`w-full text-left p-3 rounded-lg border flex items-center justify-between gap-3 transition-colors ${
                      active
                        ? 'border-aegis-teal dark:border-teal-500 bg-teal-50/60 dark:bg-teal-950/30'
                        : 'border-slate-200 dark:border-aegis-navyBorder hover:bg-slate-50 dark:hover:bg-aegis-navyElevated'
                    }`}
                  >
                    <div className="min-w-0">
                      <p className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
                        {doc.doctor_name}
                      </p>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400 flex items-center gap-1 mt-0.5">
                        <BadgeCheck className="w-3 h-3 text-aegis-teal dark:text-teal-400" />
                        {doc.speciality_name || doc.issue_name || specialityOrIssue}
                      </p>
                    </div>
                    <span
                      className={`w-5 h-5 rounded-full flex items-center justify-center border flex-shrink-0 ${
                        active
                          ? 'bg-aegis-teal border-aegis-teal text-white'
                          : 'border-slate-300 dark:border-slate-600'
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
              <p className="text-xs font-medium text-slate-700 dark:text-slate-300 mb-2">
                Quick date options
              </p>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                {quickDates.map((d) => (
                  <button
                    key={d.value}
                    type="button"
                    onClick={() => setAppointmentDate(d.value)}
                    className={`p-2.5 rounded-lg border text-left transition-colors ${
                      appointmentDate === d.value
                        ? 'border-aegis-teal bg-teal-50/70 dark:bg-teal-950/40 text-teal-900 dark:text-teal-200'
                        : 'border-slate-200 dark:border-aegis-navyBorder hover:bg-slate-50 dark:hover:bg-aegis-navyElevated text-slate-700 dark:text-slate-200'
                    }`}
                  >
                    <span className="block text-xs font-semibold">{d.label}</span>
                    <span className="block text-[11px] font-mono text-slate-500 dark:text-slate-400 mt-0.5">
                      {d.value}
                    </span>
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1.5">
                Or select any upcoming date
              </label>
              <div className="relative max-w-xs">
                <Calendar className="w-4 h-4 text-slate-400 absolute left-3 top-2.5 pointer-events-none" />
                <input
                  type="date"
                  min={getOffsetDate(0)}
                  value={appointmentDate}
                  onChange={(e) => setAppointmentDate(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100"
                />
              </div>
            </div>
          </div>
        )}

        {/* Stage 4: Available Time Slots */}
        {stage === 4 && (
          <div className="space-y-3 animate-fadeUp">
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="text-slate-600 dark:text-slate-300">
                Schedule for <strong>{selectedDoctorName}</strong> on{' '}
                <span className="font-mono">{appointmentDate}</span>
              </span>
              <button
                type="button"
                onClick={() => setStage(3)}
                className="text-aegis-teal dark:text-teal-400 font-medium hover:underline"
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
            ) : (
              <div className="grid grid-cols-3 sm:grid-cols-5 gap-2">
                {slots.map((slot) => {
                  const selected = appointmentTime === slot.time
                  return (
                    <button
                      key={slot.time}
                      type="button"
                      disabled={!slot.available}
                      onClick={() => setAppointmentTime(slot.time)}
                      className={`py-2 px-2 rounded-lg text-xs font-mono border flex items-center justify-center gap-1.5 transition-all ${
                        !slot.available
                          ? 'bg-slate-100 dark:bg-slate-900 border-slate-200 dark:border-slate-800 text-slate-400 line-through cursor-not-allowed'
                          : selected
                          ? 'bg-aegis-teal border-aegis-teal text-white shadow-xs'
                          : 'bg-white dark:bg-aegis-navyElevated border-slate-200 dark:border-aegis-navyBorder hover:border-aegis-teal text-slate-700 dark:text-slate-200'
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

        {/* Stage 5: Review Information */}
        {stage === 5 && (
          <div className="space-y-3 animate-fadeUp">
            <div className="rounded-xl border border-slate-200 dark:border-aegis-navyBorder bg-slate-50/70 dark:bg-aegis-navyElevated/60 p-4 grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div>
                <span className="text-[11px] text-slate-500 dark:text-slate-400 flex items-center gap-1">
                  <User className="w-3 h-3" /> Patient
                </span>
                <p className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5">
                  {fullName} ({age} yrs · {gender})
                </p>
                <p className="text-slate-600 dark:text-slate-300 mt-0.5">
                  {phone} · {email}
                </p>
              </div>
              <div>
                <span className="text-[11px] text-slate-500 dark:text-slate-400 flex items-center gap-1">
                  <Calendar className="w-3 h-3" /> Consultation
                </span>
                <p className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5">
                  {selectedDoctorName}
                </p>
                <p className="text-slate-600 dark:text-slate-300 mt-0.5 font-mono">
                  {appointmentDate} at {appointmentTime}
                </p>
              </div>
              {notes.trim() && (
                <div className="sm:col-span-2 pt-2 border-t border-slate-200 dark:border-aegis-navyBorder">
                  <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                    Notes
                  </span>
                  <p className="text-slate-700 dark:text-slate-200 mt-0.5">{notes}</p>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Stage 6: Backend Confirmed Receipt */}
        {stage === 6 && confirmedAppt && (
          <div className="space-y-4 animate-fadeUp">
            <div className="rounded-xl bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800/70 p-4 flex items-start gap-3">
              <CheckCircle2 className="w-5 h-5 text-emerald-600 dark:text-emerald-400 flex-shrink-0 mt-0.5" />
              <div>
                <h3 className="text-sm font-semibold text-emerald-950 dark:text-emerald-100">
                  Appointment Confirmed &amp; Saved
                </h3>
                <p className="text-xs text-emerald-800 dark:text-emerald-300 mt-0.5">
                  Please arrive 15 minutes early with prior test reports or current prescriptions.
                </p>
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 dark:border-aegis-navyBorder bg-slate-50/70 dark:bg-aegis-navyElevated/60 p-4 grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div>
                <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                  Appointment ID
                </span>
                <span className="font-mono text-sm font-bold text-slate-900 dark:text-slate-50">
                  {confirmedAppt.appointment_id}
                </span>
              </div>
              <div>
                <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                  Status
                </span>
                <span className="inline-block mt-0.5 px-2 py-0.5 rounded bg-emerald-100 dark:bg-emerald-900/50 text-emerald-800 dark:text-emerald-300 font-semibold">
                  {confirmedAppt.status}
                </span>
              </div>
              <div>
                <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                  Patient
                </span>
                <span className="font-semibold text-slate-900 dark:text-slate-100">
                  {confirmedAppt.patient_name}
                </span>
              </div>
              <div>
                <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                  Physician
                </span>
                <span className="font-semibold text-slate-900 dark:text-slate-100">
                  {confirmedAppt.doctor_name}
                </span>
              </div>
              <div>
                <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                  Department / Issue
                </span>
                <span className="font-medium text-slate-800 dark:text-slate-200">
                  {confirmedAppt.speciality_or_issue} ({confirmedAppt.care_type})
                </span>
              </div>
              <div>
                <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                  Date &amp; Time
                </span>
                <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">
                  {confirmedAppt.appointment_date} · {confirmedAppt.appointment_time}
                </span>
              </div>
            </div>
          </div>
        )}

        {/* Footer Controls */}
        <div className="pt-3 border-t border-slate-200 dark:border-aegis-navyBorder flex items-center justify-between gap-2">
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
                  Confirm &amp; Book Appointment
                </Button>
              )}
            </>
          ) : (
            <div className="w-full flex items-center justify-end gap-2">
              <Button variant="secondary" onClick={() => window.print()}>
                <Printer className="w-3.5 h-3.5" />
                Print Receipt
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
