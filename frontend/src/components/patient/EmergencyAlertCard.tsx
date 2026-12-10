import { PhoneCall } from 'lucide-react'

interface EmergencyAlertCardProps {
  category: string | null
  emergencyPhone: string
  hospitalName: string
}

export function EmergencyAlertCard({
  category,
  emergencyPhone,
  hospitalName,
}: EmergencyAlertCardProps) {
  const primaryTel = emergencyPhone.split('/')[0].replace(/[^+\d]/g, '')

  return (
    <div
      role="alert"
      className="mt-3 rounded-lg border border-red-200 dark:border-red-900/70 border-l-4 border-l-red-700 bg-red-50/90 dark:bg-red-950/35 p-4 space-y-2.5"
    >
      <div className="flex flex-wrap items-start justify-between gap-2.5">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-red-800 dark:text-red-300">
            Immediate Emergency Care Recommended
          </p>
          {category && (
            <p className="font-serif text-[17px] font-medium text-red-950 dark:text-red-100 mt-0.5">
              {category}
            </p>
          )}
        </div>
        <a
          href={`tel:${primaryTel}`}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-red-700 hover:bg-red-800 text-white text-xs font-medium transition-colors"
        >
          <PhoneCall className="w-3.5 h-3.5" />
          Call {emergencyPhone}
        </a>
      </div>

      <p className="text-xs text-red-900 dark:text-red-200 leading-relaxed">
        Please do not wait for an appointment booking. Proceed immediately to the nearest Emergency Department ({hospitalName} Emergency Care is open 24/7) and avoid driving yourself.
      </p>
    </div>
  )
}
