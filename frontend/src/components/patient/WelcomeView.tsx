import { Calendar, CalendarCheck, Search, Stethoscope } from 'lucide-react'
import { AegisLotusMark } from '../ui'

interface WelcomeViewProps {
  disabled?: boolean
  onSend: (message: string) => void
}

const SHORTCUTS = [
  {
    label: 'Explore my symptoms',
    prompt: 'I have been experiencing fever and body ache since yesterday.',
    icon: Stethoscope,
  },
  {
    label: 'Find a specialist',
    prompt: 'I experience intermittent heart palpitations and high blood pressure.',
    icon: Search,
  },
  {
    label: 'Check doctor availability',
    prompt: 'I have persistent knee joint pain and want to check available orthopedic doctors.',
    icon: Calendar,
  },
  {
    label: 'Book an appointment',
    prompt: 'I have frequent migraines and would like to schedule a neurology consultation.',
    icon: CalendarCheck,
  },
]

export function WelcomeView({ disabled = false, onSend }: WelcomeViewProps) {
  return (
    <div className="flex-1 overflow-y-auto px-4 sm:px-6 py-6 sm:py-10 flex flex-col justify-center">
      <div className="w-full max-w-[46rem] mx-auto animate-fadeUp">
        {/* Editorial Coordinator Welcome Card */}
        <div className="rounded-2xl border border-stoneBorder/90 dark:border-pine-border bg-white/84 dark:bg-pine-surface/86 backdrop-blur-md px-5 py-6 sm:px-8 sm:py-7 shadow-[0_8px_36px_rgba(16,44,40,0.06)]">
          <div className="flex items-start gap-3.5">
            <AegisLotusMark size={30} className="mt-0.5 hidden sm:block" />
            <div className="space-y-2.5 min-w-0">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-forest dark:text-forest-bright">
                Aegis Care Coordinator
              </p>
              <h2 className="font-serif text-[26px] sm:text-[32px] font-medium tracking-[-0.02em] leading-[1.2] text-charcoal dark:text-[#EDF3F1]">
                Your health deserves thoughtful care.
              </h2>
              <p className="text-[15px] leading-[1.65] text-charcoal-muted dark:text-[#A7BAB5] max-w-2xl">
                Tell us how you&apos;re feeling. We&apos;re here to help you find the right care and connect with the right specialist at Aegis Hospital.
              </p>
            </div>
          </div>

          {/* Compact Conversational Pill Shortcuts */}
          <div className="mt-5 pt-4 border-t border-stoneBorder/70 dark:border-pine-border flex flex-wrap gap-2">
            {SHORTCUTS.map((item) => {
              const Icon = item.icon
              return (
                <button
                  key={item.label}
                  type="button"
                  disabled={disabled}
                  onClick={() => onSend(item.prompt)}
                  className="inline-flex items-center gap-2 px-3.5 py-2 rounded-full border border-stoneBorder dark:border-pine-border bg-white/95 dark:bg-pine-elevated/90 hover:bg-forest-soft/75 dark:hover:bg-[#1D352F] hover:border-forest/40 dark:hover:border-forest-bright/50 text-xs font-medium text-charcoal dark:text-[#EDF3F1] transition-colors disabled:opacity-50"
                >
                  <Icon className="w-3.5 h-3.5 text-forest dark:text-forest-bright flex-shrink-0" />
                  <span>{item.label}</span>
                </button>
              )
            })}
          </div>
        </div>
      </div>
    </div>
  )
}
