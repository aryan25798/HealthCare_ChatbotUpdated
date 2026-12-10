import { useCallback, useEffect, useState } from 'react'
import {
  BookOpen,
  Edit3,
  FileSpreadsheet,
  Plus,
  Search,
  Stethoscope,
  Trash2,
} from 'lucide-react'
import { api } from '../../api/client'
import type { DoctorRecord, GuidanceItem } from '../../types'
import {
  Button,
  EmptyState,
  ErrorState,
  Modal,
  TableSkeleton,
  useToast,
} from '../ui'

const SPECIALITIES = [
  'Cardiology',
  'Neurology',
  'Orthopedics',
  'Gastroenterology',
]

export function DoctorRosterManager({ onMutate }: { onMutate: () => void }) {
  const { pushToast } = useToast()
  const [subTab, setSubTab] = useState<'specialists' | 'guidance' | 'general'>(
    'specialists'
  )
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)

  // Specialists state
  const [specItems, setSpecItems] = useState<DoctorRecord[]>([])
  const [specTotal, setSpecTotal] = useState(0)
  const [specPage, setSpecPage] = useState(1)
  const [specFilter, setSpecFilter] = useState('')
  const [specSearch, setSpecSearch] = useState('')
  const [specModal, setSpecModal] = useState<{
    mode: 'add' | 'edit'
    id?: number
    speciality_name: string
    doctor_name: string
  } | null>(null)

  // Guidance state
  const [guidanceItems, setGuidanceItems] = useState<GuidanceItem[]>([])
  const [editingGuidance, setEditingGuidance] = useState<{
    speciality_name: string
    description: string
  } | null>(null)

  // General state
  const [genItems, setGenItems] = useState<DoctorRecord[]>([])
  const [genTotal, setGenTotal] = useState(0)
  const [genPage, setGenPage] = useState(1)
  const [genIssues, setGenIssues] = useState<string[]>([])
  const [genFilter, setGenFilter] = useState('')
  const [genSearch, setGenSearch] = useState('')
  const [genModal, setGenModal] = useState<{
    mode: 'add' | 'edit'
    id?: number
    issue_name: string
    doctor_name: string
  } | null>(null)

  const loadSpecialists = useCallback(async () => {
    setError(null)
    setLoading(true)
    try {
      const res = await api.admin.listSpecialists({
        speciality_name: specFilter || undefined,
        search: specSearch || undefined,
        page: specPage,
        page_size: 20,
      })
      setSpecItems(res.items)
      setSpecTotal(res.total)
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Failed to load specialists via MCP 1.'
      )
    } finally {
      setLoading(false)
    }
  }, [specFilter, specSearch, specPage])

  const loadGuidance = useCallback(async () => {
    setError(null)
    setLoading(true)
    try {
      const res = await api.admin.listGuidance()
      setGuidanceItems(res.items)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load guidance via MCP 1.')
    } finally {
      setLoading(false)
    }
  }, [])

  const loadGeneral = useCallback(async () => {
    setError(null)
    setLoading(true)
    try {
      const res = await api.admin.listGeneral({
        issue_name: genFilter || undefined,
        search: genSearch || undefined,
        page: genPage,
        page_size: 20,
      })
      setGenItems(res.items)
      setGenTotal(res.total)
      if (res.issues) setGenIssues(res.issues)
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Failed to load general physicians via MCP 2.'
      )
    } finally {
      setLoading(false)
    }
  }, [genFilter, genSearch, genPage])

  useEffect(() => {
    if (subTab === 'specialists') void loadSpecialists()
    if (subTab === 'guidance') void loadGuidance()
    if (subTab === 'general') void loadGeneral()
  }, [subTab, loadSpecialists, loadGuidance, loadGeneral])

  const saveSpecialist = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!specModal) return
    setError(null)
    setSaving(true)
    try {
      if (specModal.mode === 'add') {
        await api.admin.addSpecialist(specModal.speciality_name, specModal.doctor_name)
        pushToast({
          variant: 'success',
          title: 'Specialist added via MCP 1',
          description: specModal.doctor_name,
        })
      } else if (specModal.id) {
        await api.admin.updateSpecialist(
          specModal.id,
          specModal.speciality_name,
          specModal.doctor_name
        )
        pushToast({ variant: 'success', title: 'Specialist updated via MCP 1' })
      }
      setSpecModal(null)
      await loadSpecialists()
      onMutate()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save specialist.')
    } finally {
      setSaving(false)
    }
  }

  const removeSpecialist = async (id: number) => {
    setError(null)
    try {
      await api.admin.deleteSpecialist(id)
      pushToast({ variant: 'warning', title: 'Specialist removed via MCP 1' })
      await loadSpecialists()
      onMutate()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.')
    }
  }

  const saveGuidance = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!editingGuidance) return
    setError(null)
    setSaving(true)
    try {
      await api.admin.updateGuidance(
        editingGuidance.speciality_name,
        editingGuidance.description
      )
      pushToast({
        variant: 'success',
        title: `Updated ${editingGuidance.speciality_name} steps`,
      })
      setEditingGuidance(null)
      await loadGuidance()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update guidance.')
    } finally {
      setSaving(false)
    }
  }

  const saveGeneral = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!genModal) return
    setError(null)
    setSaving(true)
    try {
      if (genModal.mode === 'add') {
        await api.admin.addGeneral(genModal.issue_name, genModal.doctor_name)
        pushToast({
          variant: 'success',
          title: 'General physician added & hot-reloaded via MCP 2',
        })
      } else if (genModal.id) {
        await api.admin.updateGeneral(
          genModal.id,
          genModal.issue_name,
          genModal.doctor_name
        )
        pushToast({
          variant: 'success',
          title: 'General physician updated & hot-reloaded via MCP 2',
        })
      }
      setGenModal(null)
      await loadGeneral()
      onMutate()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save general physician.')
    } finally {
      setSaving(false)
    }
  }

  const removeGeneral = async (id: number) => {
    setError(null)
    try {
      await api.admin.deleteGeneral(id)
      pushToast({ variant: 'warning', title: 'Physician removed from Excel via MCP 2' })
      await loadGeneral()
      onMutate()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.')
    }
  }

  const inputCls =
    'w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-teal-500/40'

  return (
    <div className="space-y-4 animate-fadeUp">
      {/* Segmented MCP Sub-Navigation */}
      <div className="inline-flex flex-wrap gap-1 p-1 rounded-xl bg-slate-200/70 dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder">
        <button
          type="button"
          onClick={() => setSubTab('specialists')}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            subTab === 'specialists'
              ? 'bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100 shadow-xs'
              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
          }`}
        >
          <Stethoscope className="w-3.5 h-3.5 text-aegis-teal dark:text-teal-400" />
          Specialists (MCP 1 SQL)
        </button>
        <button
          type="button"
          onClick={() => setSubTab('guidance')}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            subTab === 'guidance'
              ? 'bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100 shadow-xs'
              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
          }`}
        >
          <BookOpen className="w-3.5 h-3.5 text-aegis-teal dark:text-teal-400" />
          Consultation Steps
        </button>
        <button
          type="button"
          onClick={() => setSubTab('general')}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            subTab === 'general'
              ? 'bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100 shadow-xs'
              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
          }`}
        >
          <FileSpreadsheet className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
          General Physicians (MCP 2 Excel)
        </button>
      </div>

      {error && <ErrorState message={error} />}

      {/* Specialists Tab */}
      {subTab === 'specialists' && (
        <div className="space-y-4">
          <div className="bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl p-3 flex flex-wrap items-center justify-between gap-2.5">
            <div className="flex flex-wrap gap-2 flex-1 min-w-0">
              <div className="relative min-w-[200px] flex-1 max-w-xs">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
                <input
                  type="text"
                  value={specSearch}
                  onChange={(e) => {
                    setSpecSearch(e.target.value)
                    setSpecPage(1)
                  }}
                  placeholder="Search specialist name..."
                  className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-slate-50/50 dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100"
                />
              </div>
              <select
                value={specFilter}
                onChange={(e) => {
                  setSpecFilter(e.target.value)
                  setSpecPage(1)
                }}
                className="px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-800 dark:text-slate-200"
              >
                <option value="">All Specialities</option>
                {SPECIALITIES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>
            <Button
              variant="primary"
              size="sm"
              onClick={() =>
                setSpecModal({
                  mode: 'add',
                  speciality_name: 'Cardiology',
                  doctor_name: '',
                })
              }
            >
              <Plus className="w-3.5 h-3.5" />
              Add Specialist
            </Button>
          </div>

          <div className="bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl overflow-hidden">
            {loading ? (
              <TableSkeleton rows={6} cols={4} />
            ) : specItems.length === 0 ? (
              <EmptyState
                icon={<Stethoscope className="w-5 h-5" />}
                title="No specialists match"
                description="Try clearing the search query or speciality filter."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 dark:bg-aegis-navyElevated border-b border-slate-200 dark:border-aegis-navyBorder text-slate-500 dark:text-slate-400">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">ID</th>
                      <th className="px-4 py-2.5 font-medium">Speciality</th>
                      <th className="px-4 py-2.5 font-medium">Doctor Name</th>
                      <th className="px-4 py-2.5 font-medium text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-aegis-navyBorder">
                    {specItems.map((doc) => (
                      <tr
                        key={doc.id}
                        className="hover:bg-slate-50/70 dark:hover:bg-aegis-navyElevated/50"
                      >
                        <td className="px-4 py-2.5 font-mono text-slate-500">{doc.id}</td>
                        <td className="px-4 py-2.5 font-medium text-aegis-teal dark:text-teal-400">
                          {doc.speciality_name}
                        </td>
                        <td className="px-4 py-2.5 text-slate-800 dark:text-slate-200">
                          {doc.doctor_name}
                        </td>
                        <td className="px-4 py-2.5 text-right space-x-1 whitespace-nowrap">
                          <button
                            type="button"
                            onClick={() =>
                              setSpecModal({
                                mode: 'edit',
                                id: doc.id,
                                speciality_name: doc.speciality_name || 'Cardiology',
                                doctor_name: doc.doctor_name,
                              })
                            }
                            className="p-1.5 rounded-md border border-slate-200 dark:border-aegis-navyBorder hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
                          >
                            <Edit3 className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => doc.id && void removeSpecialist(doc.id)}
                            className="p-1.5 rounded-md border border-red-200 dark:border-red-900/60 hover:bg-red-50 dark:hover:bg-red-950/40 text-red-600 dark:text-red-400"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Total: {specTotal} specialists</span>
            <div className="flex gap-1.5">
              <Button
                size="xs"
                variant="secondary"
                disabled={specPage <= 1}
                onClick={() => setSpecPage((p) => p - 1)}
              >
                Previous
              </Button>
              <Button
                size="xs"
                variant="secondary"
                disabled={specPage * 20 >= specTotal}
                onClick={() => setSpecPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Guidance Tab */}
      {subTab === 'guidance' && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {guidanceItems.map((g) => (
            <div
              key={g.speciality_name}
              className="bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl p-4 space-y-3"
            >
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                  {g.speciality_name}
                </h3>
                <Button
                  size="xs"
                  variant="secondary"
                  onClick={() =>
                    setEditingGuidance({
                      speciality_name: g.speciality_name,
                      description: g.description,
                    })
                  }
                >
                  <Edit3 className="w-3 h-3" />
                  Edit Steps
                </Button>
              </div>
              <ol className="space-y-1.5 text-xs text-slate-600 dark:text-slate-300 list-decimal pl-4">
                {g.steps.map((s, idx) => (
                  <li key={idx}>{s}</li>
                ))}
              </ol>
            </div>
          ))}
        </div>
      )}

      {/* General Physicians Tab */}
      {subTab === 'general' && (
        <div className="space-y-4">
          <div className="bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl p-3 flex flex-wrap items-center justify-between gap-2.5">
            <div className="flex flex-wrap gap-2 flex-1 min-w-0">
              <div className="relative min-w-[200px] flex-1 max-w-xs">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
                <input
                  type="text"
                  value={genSearch}
                  onChange={(e) => {
                    setGenSearch(e.target.value)
                    setGenPage(1)
                  }}
                  placeholder="Search doctor or issue..."
                  className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-slate-50/50 dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100"
                />
              </div>
              <select
                value={genFilter}
                onChange={(e) => {
                  setGenFilter(e.target.value)
                  setGenPage(1)
                }}
                className="px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-800 dark:text-slate-200"
              >
                <option value="">All General Issues</option>
                {genIssues.map((iss) => (
                  <option key={iss} value={iss}>
                    {iss}
                  </option>
                ))}
              </select>
            </div>
            <Button
              variant="primary"
              size="sm"
              onClick={() =>
                setGenModal({
                  mode: 'add',
                  issue_name: genIssues[0] || 'Fever',
                  doctor_name: '',
                })
              }
            >
              <Plus className="w-3.5 h-3.5" />
              Add General Physician
            </Button>
          </div>

          <div className="bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl overflow-hidden">
            {loading ? (
              <TableSkeleton rows={6} cols={4} />
            ) : genItems.length === 0 ? (
              <EmptyState
                icon={<FileSpreadsheet className="w-5 h-5" />}
                title="No general physicians match"
                description="Adjust your search filter or add a new physician to Excel."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 dark:bg-aegis-navyElevated border-b border-slate-200 dark:border-aegis-navyBorder text-slate-500 dark:text-slate-400">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">Row</th>
                      <th className="px-4 py-2.5 font-medium">Issue Name</th>
                      <th className="px-4 py-2.5 font-medium">Doctor Name</th>
                      <th className="px-4 py-2.5 font-medium text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-aegis-navyBorder">
                    {genItems.map((doc) => (
                      <tr
                        key={`${doc.id}-${doc.doctor_name}`}
                        className="hover:bg-slate-50/70 dark:hover:bg-aegis-navyElevated/50"
                      >
                        <td className="px-4 py-2.5 font-mono text-slate-500">{doc.id}</td>
                        <td className="px-4 py-2.5 font-medium text-emerald-700 dark:text-emerald-400">
                          {doc.issue_name}
                        </td>
                        <td className="px-4 py-2.5 text-slate-800 dark:text-slate-200">
                          {doc.doctor_name}
                        </td>
                        <td className="px-4 py-2.5 text-right space-x-1 whitespace-nowrap">
                          <button
                            type="button"
                            onClick={() =>
                              setGenModal({
                                mode: 'edit',
                                id: doc.id,
                                issue_name: doc.issue_name || 'Fever',
                                doctor_name: doc.doctor_name,
                              })
                            }
                            className="p-1.5 rounded-md border border-slate-200 dark:border-aegis-navyBorder hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
                          >
                            <Edit3 className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => doc.id && void removeGeneral(doc.id)}
                            className="p-1.5 rounded-md border border-red-200 dark:border-red-900/60 hover:bg-red-50 dark:hover:bg-red-950/40 text-red-600 dark:text-red-400"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Total: {genTotal} general physicians (live Excel)</span>
            <div className="flex gap-1.5">
              <Button
                size="xs"
                variant="secondary"
                disabled={genPage <= 1}
                onClick={() => setGenPage((p) => p - 1)}
              >
                Previous
              </Button>
              <Button
                size="xs"
                variant="secondary"
                disabled={genPage * 20 >= genTotal}
                onClick={() => setGenPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Specialist Modal */}
      <Modal
        open={Boolean(specModal)}
        onClose={() => setSpecModal(null)}
        title={
          specModal?.mode === 'add'
            ? 'Add Specialist Doctor'
            : 'Update Specialist Doctor'
        }
        maxWidth="md"
      >
        {specModal && (
          <form onSubmit={saveSpecialist} className="p-5 space-y-3 text-xs">
            <select
              value={specModal.speciality_name}
              onChange={(e) =>
                setSpecModal({ ...specModal, speciality_name: e.target.value })
              }
              className={inputCls}
            >
              {SPECIALITIES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            <input
              required
              placeholder="Dr. Full Name, MD, DM"
              value={specModal.doctor_name}
              onChange={(e) =>
                setSpecModal({ ...specModal, doctor_name: e.target.value })
              }
              className={inputCls}
            />
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="secondary" onClick={() => setSpecModal(null)}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" loading={saving}>
                Save via MCP 1
              </Button>
            </div>
          </form>
        )}
      </Modal>

      {/* Guidance Modal */}
      <Modal
        open={Boolean(editingGuidance)}
        onClose={() => setEditingGuidance(null)}
        title={`Edit Steps · ${editingGuidance?.speciality_name || ''}`}
        subtitle="Enter 3 to 4 sequential steps (one step per line)"
        maxWidth="lg"
      >
        {editingGuidance && (
          <form onSubmit={saveGuidance} className="p-5 space-y-3 text-xs">
            <textarea
              required
              rows={6}
              value={editingGuidance.description}
              onChange={(e) =>
                setEditingGuidance({
                  ...editingGuidance,
                  description: e.target.value,
                })
              }
              className={inputCls}
            />
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setEditingGuidance(null)}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" loading={saving}>
                Save Guidance
              </Button>
            </div>
          </form>
        )}
      </Modal>

      {/* General Physician Modal */}
      <Modal
        open={Boolean(genModal)}
        onClose={() => setGenModal(null)}
        title={
          genModal?.mode === 'add'
            ? 'Add General Physician (Excel)'
            : 'Update General Physician (Excel)'
        }
        maxWidth="md"
      >
        {genModal && (
          <form onSubmit={saveGeneral} className="p-5 space-y-3 text-xs">
            <input
              required
              placeholder="Issue Name (e.g. Fever, Cough, Headache)"
              value={genModal.issue_name}
              onChange={(e) =>
                setGenModal({ ...genModal, issue_name: e.target.value })
              }
              className={inputCls}
            />
            <input
              required
              placeholder="Dr. Full Name, MBBS, MD"
              value={genModal.doctor_name}
              onChange={(e) =>
                setGenModal({ ...genModal, doctor_name: e.target.value })
              }
              className={inputCls}
            />
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="secondary" onClick={() => setGenModal(null)}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" loading={saving}>
                Save via MCP 2
              </Button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  )
}
