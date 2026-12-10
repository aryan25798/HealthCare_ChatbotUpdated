import { PhoneCall, ShieldAlert } from 'lucide-react'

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
  const primaryTel = emergencyPhone.split('/')[0].trim()

  return (
    <div
      role="alert"
      className="mt-3 rounded-xl border border-red-300 dark:border-red-800/80 border-l-4 border-l-red-600 bg-red-50/90 dark:bg-red-950/40 p-4 space-y-3"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="p-1.5 rounded-lg bg-red-600 text-white">
            <ShieldAlert className="w-4 h-4" />
          </span>
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-red-700 dark:text-red-300">
              Urgent Emergency Directive
            </p>
            {category && (
              <p className="text-xs font-medium text-red-900 dark:text-red-200">
                {category}
              </p>
            )}
          </div>
        </div>
        <a
          href={`tel:${primaryTel.replace(/[^+\d]/g, '')}`}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-red-600 hover:bg-red-700 text-white text-xs font-semibold transition-colors"
        >
          <PhoneCall className="w-3.5 h-3.5" />
          Call {emergencyPhone}
        </a>
      </div>

      <p className="text-xs text-red-900 dark:text-red-200 leading-relaxed">
        Do not wait for an online consultation. Proceed immediately to the nearest 24/7 Emergency Department ({hospitalName}) and do not drive yourself if symptoms are acute.
      </p>
    </div>
  )
}
