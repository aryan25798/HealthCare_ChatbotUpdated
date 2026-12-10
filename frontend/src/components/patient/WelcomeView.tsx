import {
  Activity,
  ArrowUpRight,
  CalendarCheck,
  Clock,
  Stethoscope,
} from 'lucide-react'
import { AegisLogo } from '../ui'

interface WelcomeViewProps {
  hospitalName: string
  onSelectPrompt: (prompt: string) => void
  disabled?: boolean
}

const SUGGESTED_ACTIONS = [
  {
    title: 'Explore symptoms',
    subtitle: 'Common primary-care fever, cough, or fatigue guidance',
    prompt: 'I have been having a fever and body ache since yesterday',
    icon: Activity,
  },
  {
    title: 'Find a specialist',
    subtitle: 'Cardiology, Neurology, Orthopedics, or Gastroenterology',
    prompt: 'I experience intermittent heart palpitations and high blood pressure',
    icon: Stethoscope,
  },
  {
    title: 'Check doctor availability',
    subtitle: 'Compare verified physicians and open clinic time slots',
    prompt: 'Persistent knee joint pain and lower back stiffness for 2 weeks',
    icon: Clock,
  },
  {
    title: 'Book an appointment',
    subtitle: 'Guided intake, pre-visit steps, and instant confirmation',
    prompt: 'Frequent migraines and tingling numbness in my fingers',
    icon: CalendarCheck,
  },
]

function getGreeting(): string {
  const hr = new Date().getHours()
  if (hr < 12) return 'Good morning'
  if (hr < 17) return 'Good afternoon'
  return 'Good evening'
}

export function WelcomeView({
  hospitalName,
  onSelectPrompt,
  disabled = false,
}: WelcomeViewProps) {
  return (
    <div className="flex-1 flex flex-col items-center justify-center px-4 py-8 sm:py-12">
      <div className="w-full max-w-2xl mx-auto animate-fadeUp">
        <div className="flex flex-col items-start sm:items-center sm:text-center mb-7">
          <div className="mb-4">
            <AegisLogo size={40} />
          </div>
          <h2 className="text-xl sm:text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
            {getGreeting()}. How can we care for you today?
          </h2>
          <p className="mt-2 text-sm text-slate-600 dark:text-slate-400 max-w-lg leading-relaxed">
            Describe your symptoms to get pre-consultation preparation steps and book directly with verified physicians at {hospitalName}.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          {SUGGESTED_ACTIONS.map((item) => {
            const Icon = item.icon
            return (
              <button
                key={item.title}
                type="button"
                disabled={disabled}
                onClick={() => onSelectPrompt(item.prompt)}
                className="group text-left p-3.5 rounded-xl border border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navySurface hover:border-aegis-teal/60 dark:hover:border-teal-500/60 hover:bg-slate-50/70 dark:hover:bg-aegis-navyElevated/80 transition-all duration-150 active:scale-[0.99] disabled:opacity-50"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="p-1.5 rounded-lg bg-teal-50 dark:bg-teal-950/60 text-aegis-teal dark:text-teal-400">
                      <Icon className="w-3.5 h-3.5" />
                    </span>
                    <span className="text-xs sm:text-sm font-semibold text-slate-900 dark:text-slate-100">
                      {item.title}
                    </span>
                  </div>
                  <ArrowUpRight className="w-3.5 h-3.5 text-slate-400 group-hover:text-aegis-teal dark:group-hover:text-teal-400 transition-colors flex-shrink-0 mt-0.5" />
                </div>
                <p className="mt-1.5 text-xs text-slate-500 dark:text-slate-400 leading-snug pl-8">
                  {item.subtitle}
                </p>
              </button>
            )
          })}
        </div>
      </div>
    </div>
  )
}
