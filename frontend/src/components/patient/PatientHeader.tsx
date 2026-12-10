import { Moon, Plus, Sun } from 'lucide-react'
import { AegisWordmark, Button, useTheme } from '../ui'

interface PatientHeaderProps {
  hospitalName: string
  hasMessages: boolean
  doctorCount: number
  hasCareContext: boolean
  onOpenCareDrawer: () => void
  onNewSession: () => void
}

/**
 * Minimal translucent hospital header.
 * Zero AI model names, MCP status, token metrics, or Admin navigation links.
 */
export function PatientHeader({
  hospitalName,
  hasMessages,
  doctorCount,
  hasCareContext,
  onOpenCareDrawer,
  onNewSession,
}: PatientHeaderProps) {
  const { theme, setTheme } = useTheme()

  return (
    <header className="h-14 flex-shrink-0 bg-white/75 dark:bg-pine-canvas/80 backdrop-blur-md border-b border-stoneBorder/80 dark:border-pine-border/80 sticky top-0 z-30">
      <div className="max-w-7xl mx-auto h-full px-3.5 sm:px-6 flex items-center justify-between gap-2.5">
        <AegisWordmark hospitalName={hospitalName} showTagline />

        <div className="flex items-center gap-1.5 sm:gap-2 flex-shrink-0">
          {hasCareContext && (
            <Button
              variant="subtle"
              size="xs"
              onClick={onOpenCareDrawer}
              className="h-8 px-2.5 sm:px-3 text-xs rounded-full"
            >
              {doctorCount > 0 ? `Physicians (${doctorCount})` : 'Care Summary'}
            </Button>
          )}

          {hasMessages && (
            <Button
              variant="secondary"
              size="xs"
              onClick={onNewSession}
              className="h-8 px-2.5 sm:px-3 text-xs rounded-full bg-white/85 dark:bg-pine-surface/90"
              title="Start a new conversation"
            >
              <Plus className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">New conversation</span>
            </Button>
          )}

          {/* Segmented Light / Dark Switcher */}
          <div
            role="group"
            aria-label="Color theme"
            className="inline-flex items-center p-0.5 rounded-full border border-stoneBorder dark:border-pine-border bg-white/85 dark:bg-pine-surface/90"
          >
            <button
              type="button"
              onClick={() => setTheme('light')}
              aria-label="Switch to light theme"
              aria-pressed={theme === 'light'}
              className={`h-7 w-7 rounded-full flex items-center justify-center transition-colors ${
                theme === 'light'
                  ? 'bg-[#FDF4DC] text-amber-700'
                  : 'text-charcoal-subtle dark:text-[#768C87] hover:text-charcoal dark:hover:text-[#EDF3F1]'
              }`}
            >
              <Sun className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setTheme('dark')}
              aria-label="Switch to dark theme"
              aria-pressed={theme === 'dark'}
              className={`h-7 w-7 rounded-full flex items-center justify-center transition-colors ${
                theme === 'dark'
                  ? 'bg-pine-elevated text-[#EDF3F1]'
                  : 'text-charcoal-subtle hover:text-charcoal'
              }`}
            >
              <Moon className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>
    </header>
  )
}
