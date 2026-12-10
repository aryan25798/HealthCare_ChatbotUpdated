import { Calendar, CheckCircle2, Printer, Stethoscope } from 'lucide-react'
import type { Appointment } from '../../types'
import { Button } from '../ui'

export function AppointmentReceiptCard({
  appointment,
}: {
  appointment: Appointment
}) {
  return (
    <div className="mt-3 rounded-xl border border-emerald-200 dark:border-emerald-800/70 bg-emerald-50/60 dark:bg-emerald-950/25 p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
          <span className="text-xs font-semibold text-emerald-950 dark:text-emerald-100">
            Appointment Confirmed
          </span>
        </div>
        <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded-md bg-white dark:bg-aegis-navySurface border border-emerald-200 dark:border-emerald-800/60 text-emerald-800 dark:text-emerald-300">
          {appointment.appointment_id}
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
        <div className="flex items-start gap-2">
          <Stethoscope className="w-3.5 h-3.5 text-slate-400 mt-0.5 flex-shrink-0" />
          <div className="min-w-0">
            <p className="text-[11px] text-slate-500 dark:text-slate-400">Physician</p>
            <p className="font-medium text-slate-900 dark:text-slate-100 truncate">
              {appointment.doctor_name}
            </p>
          </div>
        </div>
        <div className="flex items-start gap-2">
          <Calendar className="w-3.5 h-3.5 text-slate-400 mt-0.5 flex-shrink-0" />
          <div>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">Date &amp; Time</p>
            <p className="font-medium text-slate-900 dark:text-slate-100">
              {appointment.appointment_date} at {appointment.appointment_time}
            </p>
          </div>
        </div>
      </div>

      <div className="flex items-center justify-between pt-2 border-t border-emerald-200/70 dark:border-emerald-800/40 text-[11px] text-slate-600 dark:text-slate-400">
        <span>
          Patient: <strong className="text-slate-800 dark:text-slate-200">{appointment.patient_name}</strong> · {appointment.speciality_or_issue}
        </span>
        <Button size="xs" variant="secondary" onClick={() => window.print()}>
          <Printer className="w-3 h-3" />
          Print
        </Button>
      </div>
    </div>
  )
}
