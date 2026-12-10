import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ChevronDown,
  Cpu,
  Menu,
  Moon,
  PanelRight,
  Plus,
  ShieldCheck,
  Sun,
  X,
} from 'lucide-react'
import type { SystemStatus } from '../../types'
import { AegisLogo, Button, StatusDot, useTheme } from '../ui'

interface PatientHeaderProps {
  statusInfo: SystemStatus | null
  sessionId: string
  contextCount: number
  panelOpen: boolean
  onTogglePanel: () => void
  onNewSession: () => void
}

export function PatientHeader({
  statusInfo,
  sessionId,
  contextCount,
  panelOpen,
  onTogglePanel,
  onNewSession,
}: PatientHeaderProps) {
  const { theme, toggleTheme } = useTheme()
  const [infraOpen, setInfraOpen] = useState(false)
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const infraRef = useRef<HTMLDivElement>(null)
  const mobileRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (infraRef.current && !infraRef.current.contains(e.target as Node)) {
        setInfraOpen(false)
      }
      if (mobileRef.current && !mobileRef.current.contains(e.target as Node)) {
        setMobileMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', onDocClick)
    return () => document.removeEventListener('mousedown', onDocClick)
  }, [])

  const mcpOnline =
    Boolean(statusInfo?.mcp_servers.specialist_sql) &&
    Boolean(statusInfo?.mcp_servers.general_excel)

  const llmSummary = statusInfo?.llm?.configured
    ? `${statusInfo.llm.primary_provider === 'gemini' ? 'Gemini' : 'OpenAI'} · ${
        statusInfo.llm.primary_model || ''
      }`
    : 'AI Engine'

  return (
    <header className="h-14 flex-shrink-0 bg-white/95 dark:bg-aegis-navySurface/95 border-b border-slate-200 dark:border-aegis-navyBorder sticky top-0 z-30">
      <div className="max-w-7xl mx-auto h-full px-3 sm:px-5 flex items-center justify-between gap-2">
        {/* Brand Identity */}
        <div className="flex items-center gap-2.5 min-w-0">
          <AegisLogo size={30} className="flex-shrink-0" />
          <div className="min-w-0">
            <h1 className="text-xs sm:text-sm font-semibold tracking-tight text-slate-900 dark:text-slate-100 truncate">
              {statusInfo?.hospital_name || 'Aegis Multi-Specialty Hospital'}
            </h1>
            <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate hidden sm:block">
              Clinical Triage &amp; Care Coordination
            </p>
          </div>
        </div>

        {/* Desktop Controls */}
        <div className="hidden md:flex items-center gap-1.5">
          {/* Compact Infrastructure & Model Indicator Popover */}
          <div className="relative" ref={infraRef}>
            <button
              type="button"
              onClick={() => setInfraOpen((o) => !o)}
              className="h-8 px-2.5 rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-slate-50/70 dark:bg-aegis-navyElevated/60 hover:bg-slate-100 dark:hover:bg-aegis-navyElevated text-[11px] font-medium text-slate-700 dark:text-slate-200 inline-flex items-center gap-2 transition-colors"
              aria-expanded={infraOpen}
              aria-label="Inspect AI engine and MCP infrastructure status"
            >
              <StatusDot
                tone={mcpOnline ? 'emerald' : statusInfo ? 'amber' : 'slate'}
                label={llmSummary}
              />
              <ChevronDown className="w-3 h-3 text-slate-400" />
            </button>

            {infraOpen && (
              <div className="animate-fadeUp absolute right-0 mt-2 w-72 bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl shadow-xl p-3.5 z-40 space-y-2.5 text-xs">
                <div className="flex items-center justify-between pb-2 border-b border-slate-100 dark:border-aegis-navyBorder">
                  <span className="font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-1.5">
                    <Cpu className="w-3.5 h-3.5 text-aegis-teal dark:text-teal-400" />
                    Clinical System Status
                  </span>
                  <span className="font-mono text-[10px] text-slate-400">
                    {sessionId.slice(0, 12)}
                  </span>
                </div>

                <div className="space-y-1.5 text-[11px]">
                  <div className="flex items-center justify-between">
                    <span className="text-slate-500 dark:text-slate-400">Primary LLM</span>
                    <span className="font-medium text-slate-800 dark:text-slate-200">
                      {statusInfo?.llm?.configured
                        ? `${statusInfo.llm.primary_provider} (${statusInfo.llm.primary_model})`
                        : 'Connecting...'}
                    </span>
                  </div>
                  {statusInfo?.llm?.fallback_provider && (
                    <div className="flex items-center justify-between">
                      <span className="text-slate-500 dark:text-slate-400">Failover</span>
                      <span className="font-medium text-slate-800 dark:text-slate-200">
                        {statusInfo.llm.fallback_provider} ({statusInfo.llm.fallback_model})
                      </span>
                    </div>
                  )}
                  <div className="flex items-center justify-between pt-1">
                    <span className="text-slate-500 dark:text-slate-400">Specialist SQL MCP</span>
                    <StatusDot
                      tone={statusInfo?.mcp_servers.specialist_sql ? 'emerald' : 'red'}
                      label={statusInfo?.mcp_servers.specialist_sql ? 'Connected' : 'Offline'}
                    />
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-slate-500 dark:text-slate-400">General Excel MCP</span>
                    <StatusDot
                      tone={statusInfo?.mcp_servers.general_excel ? 'emerald' : 'red'}
                      label={statusInfo?.mcp_servers.general_excel ? 'Connected' : 'Offline'}
                    />
                  </div>
                </div>
              </div>
            )}
          </div>

          <Button
            variant="ghost"
            size="sm"
            onClick={onNewSession}
            title="Start a new patient consultation"
          >
            <Plus className="w-3.5 h-3.5" />
            New Chat
          </Button>

          {contextCount > 0 && (
            <Button
              variant={panelOpen ? 'subtle' : 'secondary'}
              size="sm"
              onClick={onTogglePanel}
            >
              <PanelRight className="w-3.5 h-3.5" />
              Care Panel
              <span className="ml-0.5 px-1.5 py-0.2 rounded-full text-[10px] font-semibold bg-teal-600/15 dark:bg-teal-400/15 text-teal-800 dark:text-teal-300">
                {contextCount}
              </span>
            </Button>
          )}

          <button
            type="button"
            onClick={toggleTheme}
            aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            className="h-8 w-8 rounded-lg border border-slate-200 dark:border-aegis-navyBorder flex items-center justify-center text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-aegis-navyElevated transition-colors"
          >
            {theme === 'dark' ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </button>

          <Link
            to="/admin"
            className="h-8 px-3 rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated hover:border-aegis-teal dark:hover:border-teal-500 text-xs font-medium text-slate-700 dark:text-slate-200 inline-flex items-center gap-1.5 transition-colors"
          >
            <ShieldCheck className="w-3.5 h-3.5 text-aegis-teal dark:text-teal-400" />
            Admin
          </Link>
        </div>

        {/* Mobile Controls */}
        <div className="flex md:hidden items-center gap-1.5 flex-shrink-0" ref={mobileRef}>
          {contextCount > 0 && (
            <Button
              variant={panelOpen ? 'subtle' : 'secondary'}
              size="xs"
              onClick={onTogglePanel}
              className="whitespace-nowrap px-2"
            >
              <PanelRight className="w-3.5 h-3.5 flex-shrink-0" />
              <span>Care ({contextCount})</span>
            </Button>
          )}

          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle color theme"
            className="h-8 w-8 rounded-lg border border-slate-200 dark:border-aegis-navyBorder flex items-center justify-center text-slate-600 dark:text-slate-300"
          >
            {theme === 'dark' ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </button>

          <button
            type="button"
            onClick={() => setMobileMenuOpen((o) => !o)}
            aria-label="Open navigation menu"
            aria-expanded={mobileMenuOpen}
            className="h-8 w-8 rounded-lg border border-slate-200 dark:border-aegis-navyBorder flex items-center justify-center text-slate-700 dark:text-slate-200"
          >
            {mobileMenuOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
          </button>

          {mobileMenuOpen && (
            <div className="animate-fadeUp absolute right-3 top-14 w-64 bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl shadow-xl p-3 z-40 space-y-2.5 text-xs">
              <div className="pb-2 border-b border-slate-100 dark:border-aegis-navyBorder space-y-1.5">
                <p className="text-[11px] font-semibold text-slate-900 dark:text-slate-100">
                  System &amp; Session
                </p>
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-slate-500">AI Engine</span>
                  <span className="font-medium text-slate-700 dark:text-slate-200">
                    {llmSummary}
                  </span>
                </div>
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-slate-500">MCP Mesh</span>
                  <StatusDot
                    tone={mcpOnline ? 'emerald' : 'amber'}
                    label={mcpOnline ? 'Connected' : 'Checking'}
                  />
                </div>
              </div>

              <button
                type="button"
                onClick={() => {
                  setMobileMenuOpen(false)
                  onNewSession()
                }}
                className="w-full px-2.5 py-2 rounded-lg hover:bg-slate-100 dark:hover:bg-aegis-navyElevated flex items-center gap-2 text-slate-700 dark:text-slate-200 font-medium"
              >
                <Plus className="w-4 h-4 text-aegis-teal dark:text-teal-400" />
                Start New Consultation
              </button>

              <Link
                to="/admin"
                onClick={() => setMobileMenuOpen(false)}
                className="w-full px-2.5 py-2 rounded-lg hover:bg-slate-100 dark:hover:bg-aegis-navyElevated flex items-center gap-2 text-slate-700 dark:text-slate-200 font-medium"
              >
                <ShieldCheck className="w-4 h-4 text-aegis-teal dark:text-teal-400" />
                Hospital Admin Portal
              </Link>
            </div>
          )}
        </div>
      </div>
    </header>
  )
}
