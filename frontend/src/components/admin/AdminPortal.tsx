import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowLeft,
  CalendarDays,
  FileSearch,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  RefreshCw,
  Stethoscope,
  Sun,
  Users,
  X,
} from 'lucide-react'
import { api, getStoredAdminKey, setStoredAdminKey } from '../../api/client'
import type { AdminOverview } from '../../types'
import { AegisLogo, Button, StatusDot, useTheme } from '../ui'
import { AdminLoginGate } from './AdminLoginGate'
import { AppointmentsManager } from './AppointmentsManager'
import { AuditLogsInspector } from './AuditLogsInspector'
import { DoctorRosterManager } from './DoctorRosterManager'
import { OverviewDashboard } from './OverviewDashboard'
import { PatientsManager } from './PatientsManager'

type AdminTab = 'overview' | 'appointments' | 'patients' | 'doctors' | 'logs'

const NAV_ITEMS: { id: AdminTab; label: string; icon: typeof LayoutDashboard }[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'appointments', label: 'Appointments', icon: CalendarDays },
  { id: 'patients', label: 'Patients', icon: Users },
  { id: 'doctors', label: 'Doctor Roster', icon: Stethoscope },
  { id: 'logs', label: 'AI & Audit Logs', icon: FileSearch },
]

export function AdminPortal() {
  const { theme, toggleTheme } = useTheme()
  const [adminKey, setAdminKey] = useState<string>(getStoredAdminKey)
  const [tab, setTab] = useState<AdminTab>('overview')
  const [overview, setOverview] = useState<AdminOverview | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)

  const loadOverview = useCallback(async () => {
    if (!adminKey) return
    setRefreshing(true)
    try {
      const data = await api.admin.overview(adminKey)
      setOverview(data)
    } catch {
      setStoredAdminKey('')
      setAdminKey('')
    } finally {
      setRefreshing(false)
    }
  }, [adminKey])

  useEffect(() => {
    if (adminKey) {
      void loadOverview()
    }
  }, [adminKey, loadOverview])

  if (!adminKey) {
    return (
      <AdminLoginGate
        onAuthenticated={(key) => {
          setStoredAdminKey(key)
          setAdminKey(key)
        }}
      />
    )
  }

  const activeNav = NAV_ITEMS.find((n) => n.id === tab)

  const sidebarContent = (
    <div className="h-full flex flex-col justify-between p-3.5">
      <div>
        <div className="flex items-center justify-between gap-2 px-2 py-2.5 border-b border-slate-200 dark:border-aegis-navyBorder mb-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <AegisLogo size={28} />
            <div className="min-w-0">
              <p className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
                Aegis Admin
              </p>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
                Hospital Operations
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setMobileNavOpen(false)}
            aria-label="Close navigation"
            className="lg:hidden p-1 rounded-md text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <nav className="space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const active = tab === item.id
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  setTab(item.id)
                  setMobileNavOpen(false)
                }}
                className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition-colors ${
                  active
                    ? 'bg-teal-50 dark:bg-teal-950/60 text-aegis-teal dark:text-teal-300 border border-teal-200/70 dark:border-teal-800/60'
                    : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-aegis-navyElevated border border-transparent'
                }`}
              >
                <Icon className="w-4 h-4 flex-shrink-0" />
                {item.label}
              </button>
            )
          })}
        </nav>
      </div>

      <div className="pt-3 mt-3 border-t border-slate-200 dark:border-aegis-navyBorder space-y-1">
        <Link
          to="/"
          className="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-xs font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-aegis-navyElevated"
        >
          <ArrowLeft className="w-4 h-4" />
          Patient Portal
        </Link>
        <button
          type="button"
          onClick={() => {
            setStoredAdminKey('')
            setAdminKey('')
          }}
          className="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-xs font-medium text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-950/30"
        >
          <LogOut className="w-4 h-4" />
          Lock Console
        </button>
      </div>
    </div>
  )

  return (
    <div className="min-h-[100dvh] bg-aegis-canvas dark:bg-aegis-navy text-slate-900 dark:text-slate-100 flex">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:block w-56 flex-shrink-0 bg-white dark:bg-aegis-navySurface border-r border-slate-200 dark:border-aegis-navyBorder">
        {sidebarContent}
      </aside>

      {/* Mobile Sidebar Overlay */}
      {mobileNavOpen && (
        <div
          className="fixed inset-0 z-50 lg:hidden flex bg-slate-950/50 backdrop-blur-[2px]"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setMobileNavOpen(false)
          }}
        >
          <aside className="w-64 max-w-[80vw] h-full bg-white dark:bg-aegis-navySurface border-r border-slate-200 dark:border-aegis-navyBorder">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 bg-white dark:bg-aegis-navySurface border-b border-slate-200 dark:border-aegis-navyBorder px-4 sm:px-6 flex items-center justify-between gap-3 sticky top-0 z-20">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open admin navigation"
              className="lg:hidden p-1.5 rounded-lg border border-slate-200 dark:border-aegis-navyBorder text-slate-700 dark:text-slate-200"
            >
              <Menu className="w-4 h-4" />
            </button>
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100 truncate">
              {activeNav?.label}
            </h2>
          </div>

          <div className="flex items-center gap-2">
            {overview && (
              <div className="hidden sm:flex items-center gap-2 px-2.5 py-1 rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-slate-50/70 dark:bg-aegis-navyElevated/50">
                <StatusDot
                  tone={
                    overview.mcp_specialist.status === 'healthy' &&
                    overview.mcp_general.status === 'healthy'
                      ? 'emerald'
                      : 'amber'
                  }
                  label="MCP Mesh"
                />
              </div>
            )}

            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle color theme"
              className="h-8 w-8 rounded-lg border border-slate-200 dark:border-aegis-navyBorder flex items-center justify-center text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-aegis-navyElevated"
            >
              {theme === 'dark' ? (
                <Sun className="w-4 h-4" />
              ) : (
                <Moon className="w-4 h-4" />
              )}
            </button>

            <Button
              size="sm"
              variant="secondary"
              onClick={() => void loadOverview()}
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`}
              />
              <span className="hidden sm:inline">Refresh</span>
            </Button>
          </div>
        </header>

        <main className="p-4 sm:p-6 flex-1 overflow-y-auto max-w-7xl w-full mx-auto">
          {tab === 'overview' && <OverviewDashboard overview={overview} />}
          {tab === 'appointments' && (
            <AppointmentsManager onMutate={() => void loadOverview()} />
          )}
          {tab === 'patients' && (
            <PatientsManager onMutate={() => void loadOverview()} />
          )}
          {tab === 'doctors' && (
            <DoctorRosterManager onMutate={() => void loadOverview()} />
          )}
          {tab === 'logs' && <AuditLogsInspector />}
        </main>
      </div>
    </div>
  )
}
