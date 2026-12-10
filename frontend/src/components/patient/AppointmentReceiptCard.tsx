import { Check, Printer } from 'lucide-react'
import type { Appointment } from '../../types'
import { Button } from '../ui'

export function AppointmentReceiptCard({
  appointment,
}: {
  appointment: Appointment
}) {
  return (
    <section className="mt-3 rounded-xl border border-[#C6DDD2] dark:border-[#2C4D41] bg-[#F3F8F5] dark:bg-[#162620] p-4 sm:p-5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-[#D5E6DD] dark:border-[#254036]">
        <div className="flex items-center gap-2">
          <span className="w-5 h-5 rounded-full bg-forest dark:bg-[#235E4C] text-white inline-flex items-center justify-center">
            <Check className="w-3 h-3" />
          </span>
          <span className="font-serif text-[16px] font-medium text-charcoal dark:text-[#F3F2EE]">
            Appointment Confirmed
          </span>
        </div>
        <span className="font-mono text-xs font-medium px-2.5 py-0.5 rounded-md bg-white dark:bg-pine-surface border border-stoneBorder dark:border-pine-border text-charcoal dark:text-[#F3F2EE]">
          {appointment.appointment_id}
        </span>
      </div>

      <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
        <div>
          <dt className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9]">
            Physician
          </dt>
          <dd className="font-medium text-charcoal dark:text-[#F3F2EE] mt-0.5">
            {appointment.doctor_name}
          </dd>
        </div>
        <div>
          <dt className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9]">
            Date &amp; Time
          </dt>
          <dd className="font-medium text-charcoal dark:text-[#F3F2EE] mt-0.5">
            {appointment.appointment_date} at {appointment.appointment_time}
          </dd>
        </div>
        <div>
          <dt className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9]">
            Patient
          </dt>
          <dd className="font-medium text-charcoal dark:text-[#F3F2EE] mt-0.5">
            {appointment.patient_name}
          </dd>
        </div>
        <div>
          <dt className="text-[11px] text-charcoal-subtle dark:text-[#A8AEA9]">
            Department / Focus
          </dt>
          <dd className="font-medium text-charcoal dark:text-[#F3F2EE] mt-0.5">
            {appointment.speciality_or_issue}
          </dd>
        </div>
      </dl>

      <div className="flex items-center justify-between pt-2.5 border-t border-[#D5E6DD] dark:border-[#254036] text-[11px] text-charcoal-muted dark:text-[#A8AEA9]">
        <span>Please arrive 15 minutes early with prior reports.</span>
        <Button size="xs" variant="secondary" onClick={() => window.print()}>
          <Printer className="w-3 h-3" />
          Print receipt
        </Button>
      </div>
    </section>
  )
}
