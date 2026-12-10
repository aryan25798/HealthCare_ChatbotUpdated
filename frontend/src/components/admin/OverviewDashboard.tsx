import { Cpu, FileSpreadsheet, Stethoscope } from 'lucide-react'
import type { AdminOverview } from '../../types'
import { Skeleton, StatusDot } from '../ui'

interface Props {
  overview: AdminOverview | null
}

export function OverviewDashboard({ overview }: Props) {
  if (!overview) {
    return (
      <div className="space-y-4">
        <div className="grid grid-cols-2 lg:grid-cols-6 gap-px bg-slate-200 dark:bg-aegis-navyBorder border border-slate-200 dark:border-aegis-navyBorder rounded-xl overflow-hidden">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="bg-white dark:bg-aegis-navySurface p-4 space-y-2">
              <Skeleton className="h-3 w-20" />
              <Skeleton className="h-6 w-14" />
              <Skeleton className="h-2.5 w-24" />
            </div>
          ))}
        </div>
      </div>
    )
  }

  const intentEntries = Object.entries(overview.intent_distribution || {})
  const totalIntents = intentEntries.reduce((acc, [, v]) => acc + v, 0) || 1

  const metrics = [
    {
      label: 'Patients',
      value: overview.total_patients.toLocaleString(),
      sub: 'Registered records',
    },
    {
      label: 'Active Bookings',
      value: overview.scheduled_appointments.toLocaleString(),
      sub: `${overview.completed_appointments} done · ${overview.cancelled_appointments} cancelled`,
    },
    {
      label: 'Conversations',
      value: overview.total_ai_conversations.toLocaleString(),
      sub: `${overview.total_ai_interactions} total turns`,
    },
    {
      label: 'Emergency Halts',
      value: overview.emergency_triggers.toLocaleString(),
      sub: 'Pre-LLM safety triggers',
      alert: overview.emergency_triggers > 0,
    },
    {
      label: 'Tokens Used',
      value: overview.total_tokens_consumed.toLocaleString(),
      sub: `Avg ${overview.avg_latency_ms} ms`,
    },
    {
      label: 'Est. LLM Spend',
      value: `$${overview.estimated_spend_usd.toFixed(4)}`,
      sub:
        overview.llm_status.primary_provider === 'gemini'
          ? 'Gemini free tier'
          : 'API meter',
    },
  ]

  return (
    <div className="space-y-5 animate-fadeUp">
      {/* Dense Hairline-Divided Operational KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-px bg-slate-200 dark:bg-aegis-navyBorder border border-slate-200 dark:border-aegis-navyBorder rounded-xl overflow-hidden">
        {metrics.map((m) => (
          <div
            key={m.label}
            className="bg-white dark:bg-aegis-navySurface px-4 py-3.5"
          >
            <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400">
              {m.label}
            </p>
            <p
              className={`text-xl font-semibold tracking-tight mt-1 font-mono ${
                m.alert
                  ? 'text-red-600 dark:text-red-400'
                  : 'text-slate-900 dark:text-slate-50'
              }`}
            >
              {m.value}
            </p>
            <p className="text-[11px] text-slate-400 dark:text-slate-500 mt-0.5 truncate">
              {m.sub}
            </p>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Intent Distribution */}
        <section className="bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
              Clinical Intent Distribution
            </h3>
            <span className="text-[11px] font-mono text-slate-400">
              {overview.total_ai_interactions} turns
            </span>
          </div>

          {intentEntries.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-slate-400 py-4">
              No patient triage turns recorded yet.
            </p>
          ) : (
            <div className="space-y-2.5">
              {intentEntries.map(([intent, count]) => {
                const pct = Math.round((count / totalIntents) * 100)
                return (
                  <div key={intent} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="font-medium text-slate-700 dark:text-slate-200">
                        {intent}
                      </span>
                      <span className="font-mono text-[11px] text-slate-500 dark:text-slate-400">
                        {count} ({pct}%)
                      </span>
                    </div>
                    <div className="h-1.5 bg-slate-100 dark:bg-aegis-navyElevated rounded-full overflow-hidden">
                      <div
                        className="h-full bg-aegis-teal dark:bg-teal-400 rounded-full transition-all duration-300"
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </section>

        {/* Infrastructure & MCP Mesh */}
        <section className="bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl p-4 space-y-3">
          <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
            LLM Engine &amp; MCP Infrastructure
          </h3>

          <div className="divide-y divide-slate-100 dark:divide-aegis-navyBorder border border-slate-200 dark:border-aegis-navyBorder rounded-lg">
            <div className="p-3 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 min-w-0">
                <Cpu className="w-4 h-4 text-aegis-teal dark:text-teal-400 flex-shrink-0" />
                <div className="min-w-0">
                  <p className="text-xs font-medium text-slate-900 dark:text-slate-100 truncate">
                    {overview.llm_status.primary_provider || 'N/A'} ·{' '}
                    <span className="font-mono">{overview.llm_status.primary_model || 'N/A'}</span>
                  </p>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
                    Mode: {overview.llm_status.mode || 'unconfigured'}
                    {overview.llm_status.fallback_provider
                      ? ` · Failover: ${overview.llm_status.fallback_provider}`
                      : ''}
                  </p>
                </div>
              </div>
              <StatusDot
                tone={overview.llm_status.configured ? 'emerald' : 'red'}
                label={overview.llm_status.configured ? 'Configured' : 'Offline'}
              />
            </div>

            <div className="p-3 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 min-w-0">
                <Stethoscope className="w-4 h-4 text-aegis-teal dark:text-teal-400 flex-shrink-0" />
                <div className="min-w-0">
                  <p className="text-xs font-medium text-slate-900 dark:text-slate-100">
                    MCP Server 1 · Specialist SQL
                  </p>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    {overview.mcp_specialist.total_specialists} specialist physicians
                  </p>
                </div>
              </div>
              <StatusDot
                tone={overview.mcp_specialist.status === 'healthy' ? 'emerald' : 'red'}
                label={overview.mcp_specialist.status}
              />
            </div>

            <div className="p-3 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 min-w-0">
                <FileSpreadsheet className="w-4 h-4 text-emerald-600 dark:text-emerald-400 flex-shrink-0" />
                <div className="min-w-0">
                  <p className="text-xs font-medium text-slate-900 dark:text-slate-100">
                    MCP Server 2 · General Excel
                  </p>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    {overview.mcp_general.total_general_physicians} general physicians
                  </p>
                </div>
              </div>
              <StatusDot
                tone={overview.mcp_general.status === 'healthy' ? 'emerald' : 'red'}
                label={overview.mcp_general.status}
              />
            </div>
          </div>
        </section>
      </div>
    </div>
  )
}
