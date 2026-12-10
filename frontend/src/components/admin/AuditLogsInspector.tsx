import { useCallback, useEffect, useState } from 'react'
import { Download, FileSearch, Search, ShieldAlert } from 'lucide-react'
import { api } from '../../api/client'
import type { AdminAuditEntry, AIUsageLog } from '../../types'
import { Button, EmptyState, ErrorState, TableSkeleton } from '../ui'

export function AuditLogsInspector() {
  const [view, setView] = useState<'ai' | 'admin'>('ai')
  const [aiLogs, setAiLogs] = useState<AIUsageLog[]>([])
  const [aiTotal, setAiTotal] = useState(0)
  const [auditEntries, setAuditEntries] = useState<AdminAuditEntry[]>([])
  const [auditTotal, setAuditTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)

  const [intent, setIntent] = useState('')
  const [provider, setProvider] = useState('')
  const [emergencyOnly, setEmergencyOnly] = useState(false)
  const [search, setSearch] = useState('')
  const [error, setError] = useState<string | null>(null)

  const loadData = useCallback(async () => {
    setError(null)
    setLoading(true)
    try {
      if (view === 'ai') {
        const res = await api.admin.listLogs({
          intent: intent || undefined,
          provider: provider || undefined,
          emergency_only: emergencyOnly,
          search: search || undefined,
          page,
          page_size: 25,
        })
        setAiLogs(res.items)
        setAiTotal(res.total)
      } else {
        const res = await api.admin.listAuditTrail(page, 25)
        setAuditEntries(res.items)
        setAuditTotal(res.total)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load logs.')
    } finally {
      setLoading(false)
    }
  }, [view, intent, provider, emergencyOnly, search, page])

  useEffect(() => {
    void loadData()
  }, [loadData])

  const total = view === 'ai' ? aiTotal : auditTotal
  const totalPages = Math.max(1, Math.ceil(total / 25))

  return (
    <div className="space-y-4 animate-fadeUp">
      {error && <ErrorState message={error} onRetry={() => void loadData()} />}

      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="inline-flex gap-1 p-1 rounded-xl bg-slate-200/70 dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder">
          <button
            type="button"
            onClick={() => {
              setView('ai')
              setPage(1)
            }}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              view === 'ai'
                ? 'bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100 shadow-xs'
                : 'text-slate-600 dark:text-slate-400'
            }`}
          >
            AI Usage &amp; Triage Logs
          </button>
          <button
            type="button"
            onClick={() => {
              setView('admin')
              setPage(1)
            }}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              view === 'admin'
                ? 'bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100 shadow-xs'
                : 'text-slate-600 dark:text-slate-400'
            }`}
          >
            Admin Mutation Audit Trail
          </button>
        </div>

        {view === 'ai' && (
          <Button
            size="sm"
            variant="secondary"
            onClick={() => void api.admin.exportLogsCsv()}
          >
            <Download className="w-3.5 h-3.5" />
            Export CSV
          </Button>
        )}
      </div>

      {view === 'ai' && (
        <div className="bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl p-3 flex flex-wrap items-center gap-2">
          <div className="relative min-w-[200px] flex-1 max-w-xs">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
                setPage(1)
              }}
              placeholder="Search session, route, speciality..."
              className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-slate-50/50 dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100"
            />
          </div>
          <select
            value={intent}
            onChange={(e) => {
              setIntent(e.target.value)
              setPage(1)
            }}
            className="px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-800 dark:text-slate-200"
          >
            <option value="">All Intents</option>
            <option value="Specialised">Specialised</option>
            <option value="General">General</option>
            <option value="Non-medical">Non-medical</option>
            <option value="Emergency">Emergency</option>
          </select>
          <select
            value={provider}
            onChange={(e) => {
              setProvider(e.target.value)
              setPage(1)
            }}
            className="px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-800 dark:text-slate-200"
          >
            <option value="">All Providers</option>
            <option value="gemini">Gemini</option>
            <option value="openai">OpenAI</option>
            <option value="deterministic">Deterministic Gate</option>
          </select>
          <label className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 dark:text-slate-300 px-2">
            <input
              type="checkbox"
              checked={emergencyOnly}
              onChange={(e) => {
                setEmergencyOnly(e.target.checked)
                setPage(1)
              }}
              className="rounded border-slate-300 dark:border-slate-600 text-aegis-teal focus:ring-teal-500"
            />
            Emergency Only
          </label>
        </div>
      )}

      <div className="bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl overflow-hidden">
        {loading ? (
          <TableSkeleton rows={6} cols={6} />
        ) : view === 'ai' ? (
          aiLogs.length === 0 ? (
            <EmptyState
              icon={<FileSearch className="w-5 h-5" />}
              title="No AI usage logs recorded"
              description="Patient triage turns will populate telemetry here automatically."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-aegis-navyElevated border-b border-slate-200 dark:border-aegis-navyBorder text-slate-500 dark:text-slate-400">
                  <tr>
                    <th className="px-3 py-2.5 font-medium">Timestamp</th>
                    <th className="px-3 py-2.5 font-medium">Session</th>
                    <th className="px-3 py-2.5 font-medium">Provider / Model</th>
                    <th className="px-3 py-2.5 font-medium">Intent &amp; Route</th>
                    <th className="px-3 py-2.5 font-medium">MCP Server</th>
                    <th className="px-3 py-2.5 font-medium">Tokens / Cost</th>
                    <th className="px-3 py-2.5 font-medium">Latency</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-aegis-navyBorder">
                  {aiLogs.map((log) => (
                    <tr
                      key={log.log_id}
                      className="hover:bg-slate-50/70 dark:hover:bg-aegis-navyElevated/50"
                    >
                      <td className="px-3 py-2.5 text-slate-500 dark:text-slate-400 whitespace-nowrap">
                        {new Date(log.created_at).toLocaleString()}
                      </td>
                      <td className="px-3 py-2.5 font-mono text-slate-700 dark:text-slate-300">
                        {log.session_id.slice(0, 14)}
                      </td>
                      <td className="px-3 py-2.5">
                        <span className="font-medium text-slate-800 dark:text-slate-200">
                          {log.llm_provider}
                        </span>{' '}
                        <span className="text-slate-400 font-mono text-[11px]">
                          ({log.llm_model})
                        </span>
                      </td>
                      <td className="px-3 py-2.5">
                        {log.emergency_flag && (
                          <span className="inline-flex items-center gap-1 mr-1.5 px-1.5 py-0.5 rounded bg-red-100 dark:bg-red-950/60 text-red-700 dark:text-red-300 font-semibold text-[10px]">
                            <ShieldAlert className="w-3 h-3" />
                            EMERGENCY
                          </span>
                        )}
                        <span className="font-medium text-slate-800 dark:text-slate-200">
                          {log.intent_classified}
                        </span>
                        {log.speciality_or_issue && (
                          <span className="text-slate-500 dark:text-slate-400">
                            {' '}
                            · {log.speciality_or_issue}
                          </span>
                        )}
                        <div className="text-[10px] font-mono text-slate-400">
                          {log.agent_route}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[11px] text-slate-600 dark:text-slate-300">
                        {log.mcp_server_used || 'none'}
                      </td>
                      <td className="px-3 py-2.5 font-mono text-slate-700 dark:text-slate-200 whitespace-nowrap">
                        {log.total_tokens} · ${log.estimated_cost_usd.toFixed(5)}
                      </td>
                      <td className="px-3 py-2.5 font-mono text-slate-600 dark:text-slate-300 whitespace-nowrap">
                        {log.latency_ms} ms
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : auditEntries.length === 0 ? (
          <EmptyState
            icon={<FileSearch className="w-5 h-5" />}
            title="No admin mutations recorded"
            description="Administrative create, update, and delete actions appear here automatically."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 dark:bg-aegis-navyElevated border-b border-slate-200 dark:border-aegis-navyBorder text-slate-500 dark:text-slate-400">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Timestamp</th>
                  <th className="px-4 py-2.5 font-medium">Action</th>
                  <th className="px-4 py-2.5 font-medium">Entity</th>
                  <th className="px-4 py-2.5 font-medium">Target ID</th>
                  <th className="px-4 py-2.5 font-medium">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-aegis-navyBorder">
                {auditEntries.map((a) => (
                  <tr
                    key={a.audit_id}
                    className="hover:bg-slate-50/70 dark:hover:bg-aegis-navyElevated/50"
                  >
                    <td className="px-4 py-2.5 text-slate-500 dark:text-slate-400 whitespace-nowrap">
                      {new Date(a.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-2.5 font-semibold text-slate-800 dark:text-slate-200">
                      {a.action}
                    </td>
                    <td className="px-4 py-2.5 text-slate-700 dark:text-slate-300">
                      {a.entity_type}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-slate-600 dark:text-slate-300">
                      {a.entity_id}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500 dark:text-slate-400 max-w-md truncate">
                      {a.details_json}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
        <span>
          Total: {total} entries · Page {page} of {totalPages}
        </span>
        <div className="flex gap-1.5">
          <Button
            size="xs"
            variant="secondary"
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
          >
            Previous
          </Button>
          <Button
            size="xs"
            variant="secondary"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => p + 1)}
          >
            Next
          </Button>
        </div>
      </div>
    </div>
  )
}
