import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft, KeyRound, Moon, Sun } from 'lucide-react'
import { api } from '../../api/client'
import { AegisLogo, Button, ErrorState, useTheme } from '../ui'

interface Props {
  onAuthenticated: (key: string) => void
}

export function AdminLoginGate({ onAuthenticated }: Props) {
  const { theme, toggleTheme } = useTheme()
  const [key, setKey] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!key.trim()) return
    setLoading(true)
    setError(null)
    try {
      await api.admin.overview(key.trim())
      onAuthenticated(key.trim())
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Invalid Hospital Admin Access Key.'
      )
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-[100dvh] bg-aegis-canvas dark:bg-aegis-navy flex flex-col justify-center items-center p-4">
      <div className="absolute top-4 right-4">
        <button
          type="button"
          onClick={toggleTheme}
          aria-label="Toggle color theme"
          className="h-9 w-9 rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navySurface flex items-center justify-center text-slate-600 dark:text-slate-300"
        >
          {theme === 'dark' ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
        </button>
      </div>

      <div className="w-full max-w-sm bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl shadow-lg p-6 space-y-5 animate-scaleIn">
        <div className="flex items-center gap-3">
          <AegisLogo size={34} />
          <div>
            <h1 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Aegis Operations Console
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Protected Super-Admin Command Center
            </p>
          </div>
        </div>

        {error && <ErrorState message={error} />}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1.5">
              Admin Access Key
            </label>
            <div className="relative">
              <KeyRound className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="password"
                required
                value={key}
                onChange={(e) => setKey(e.target.value)}
                placeholder="Enter ADMIN_SECRET_KEY..."
                className="w-full pl-9 pr-3 py-2 text-xs sm:text-sm border border-slate-300 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-500/40"
              />
            </div>
          </div>

          <Button
            type="submit"
            variant="primary"
            size="md"
            loading={loading}
            disabled={!key.trim()}
            className="w-full"
          >
            Unlock Admin Console
          </Button>
        </form>

        <div className="pt-3 border-t border-slate-100 dark:border-aegis-navyBorder flex items-center justify-between text-xs">
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 text-slate-500 dark:text-slate-400 hover:text-aegis-teal dark:hover:text-teal-400 font-medium"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Patient Portal
          </Link>
          <span className="text-[11px] text-slate-400">Session-scoped auth</span>
        </div>
      </div>
    </div>
  )
}
