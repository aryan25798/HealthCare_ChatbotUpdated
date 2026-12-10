import { useCallback, useEffect, useState } from 'react'
import { Edit3, History, Search, Trash2, UserPlus, Users } from 'lucide-react'
import { api } from '../../api/client'
import type { Appointment, Patient } from '../../types'
import {
  Button,
  Drawer,
  EmptyState,
  ErrorState,
  Modal,
  TableSkeleton,
  useToast,
} from '../ui'

export function PatientsManager({ onMutate }: { onMutate: () => void }) {
  const { pushToast } = useToast()
  const [items, setItems] = useState<Patient[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [error, setError] = useState<string | null>(null)

  const [modalMode, setModalMode] = useState<'create' | 'edit' | null>(null)
  const [selectedPatient, setSelectedPatient] = useState<Patient | null>(null)
  const [historyAppts, setHistoryAppts] = useState<Appointment[] | null>(null)
  const [confirmDelete, setConfirmDelete] = useState<Patient | null>(null)
  const [saving, setSaving] = useState(false)

  const [form, setForm] = useState({
    full_name: '',
    age: '30',
    gender: 'Female',
    phone: '',
    email: '',
    blood_group: '',
    emergency_contact: '',
  })

  const fetchData = useCallback(async () => {
    setError(null)
    setLoading(true)
    try {
      const res = await api.admin.listPatients({
        search: search || undefined,
        page,
        page_size: 15,
      })
      setItems(res.items)
      setTotal(res.total)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load patients.')
    } finally {
      setLoading(false)
    }
  }, [search, page])

  useEffect(() => {
    void fetchData()
  }, [fetchData])

  const openCreate = () => {
    setForm({
      full_name: '',
      age: '30',
      gender: 'Female',
      phone: '',
      email: '',
      blood_group: '',
      emergency_contact: '',
    })
    setSelectedPatient(null)
    setModalMode('create')
  }

  const openEdit = (p: Patient) => {
    setForm({
      full_name: p.full_name,
      age: String(p.age),
      gender: p.gender,
      phone: p.phone,
      email: p.email,
      blood_group: p.blood_group || '',
      emergency_contact: p.emergency_contact || '',
    })
    setSelectedPatient(p)
    setModalMode('edit')
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSaving(true)
    try {
      const payload = {
        ...form,
        age: Number(form.age),
        blood_group: form.blood_group || null,
        emergency_contact: form.emergency_contact || null,
      }
      if (modalMode === 'create') {
        await api.admin.createPatient(payload)
        pushToast({ variant: 'success', title: 'Patient registered' })
      } else if (modalMode === 'edit' && selectedPatient) {
        await api.admin.updatePatient(selectedPatient.patient_id, payload)
        pushToast({ variant: 'success', title: 'Patient updated' })
      }
      setModalMode(null)
      await fetchData()
      onMutate()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save patient.')
    } finally {
      setSaving(false)
    }
  }

  const openHistory = async (p: Patient) => {
    setSelectedPatient(p)
    try {
      const res = await api.admin.getPatientAppointments(p.patient_id)
      setHistoryAppts(res.appointments)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to fetch history.')
    }
  }

  const handleDelete = async () => {
    if (!confirmDelete) return
    setSaving(true)
    try {
      await api.admin.deletePatient(confirmDelete.patient_id)
      pushToast({
        variant: 'warning',
        title: 'Patient deleted',
        description: confirmDelete.full_name,
      })
      setConfirmDelete(null)
      await fetchData()
      onMutate()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.')
    } finally {
      setSaving(false)
    }
  }

  const totalPages = Math.max(1, Math.ceil(total / 15))
  const inputCls =
    'w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-teal-500/40'

  return (
    <div className="space-y-4 animate-fadeUp">
      {error && <ErrorState message={error} onRetry={() => void fetchData()} />}

      <div className="bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl p-3 flex flex-wrap items-center justify-between gap-2.5">
        <div className="relative min-w-[220px] flex-1 max-w-sm">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value)
              setPage(1)
            }}
            placeholder="Search patient ID, name, phone, email..."
            className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-slate-50/50 dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100"
          />
        </div>
        <Button variant="primary" size="sm" onClick={openCreate}>
          <UserPlus className="w-3.5 h-3.5" />
          Add Patient
        </Button>
      </div>

      <div className="bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl overflow-hidden">
        {loading ? (
          <TableSkeleton rows={6} cols={5} />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<Users className="w-5 h-5" />}
            title="No patients registered"
            description="Patients appear here automatically when appointments are booked or added manually."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 dark:bg-aegis-navyElevated border-b border-slate-200 dark:border-aegis-navyBorder text-slate-500 dark:text-slate-400">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Patient ID</th>
                  <th className="px-4 py-2.5 font-medium">Full Name</th>
                  <th className="px-4 py-2.5 font-medium">Demographics</th>
                  <th className="px-4 py-2.5 font-medium">Phone</th>
                  <th className="px-4 py-2.5 font-medium">Email</th>
                  <th className="px-4 py-2.5 font-medium text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-aegis-navyBorder">
                {items.map((p) => (
                  <tr
                    key={p.patient_id}
                    className="hover:bg-slate-50/70 dark:hover:bg-aegis-navyElevated/50 transition-colors"
                  >
                    <td className="px-4 py-2.5 font-mono font-medium text-slate-900 dark:text-slate-100 whitespace-nowrap">
                      {p.patient_id}
                    </td>
                    <td className="px-4 py-2.5 font-medium text-slate-800 dark:text-slate-200">
                      {p.full_name}
                    </td>
                    <td className="px-4 py-2.5 text-slate-600 dark:text-slate-300">
                      {p.age} yrs · {p.gender}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-slate-600 dark:text-slate-300">
                      {p.phone}
                    </td>
                    <td className="px-4 py-2.5 text-slate-600 dark:text-slate-300">
                      {p.email}
                    </td>
                    <td className="px-4 py-2.5 text-right space-x-1 whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => void openHistory(p)}
                        className="p-1.5 rounded-md border border-slate-200 dark:border-aegis-navyBorder hover:bg-slate-100 dark:hover:bg-slate-800 text-aegis-teal dark:text-teal-400"
                        title="Linked Appointments"
                      >
                        <History className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => openEdit(p)}
                        className="p-1.5 rounded-md border border-slate-200 dark:border-aegis-navyBorder hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
                        title="Edit Patient"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDelete(p)}
                        className="p-1.5 rounded-md border border-red-200 dark:border-red-900/60 hover:bg-red-50 dark:hover:bg-red-950/40 text-red-600 dark:text-red-400"
                        title="Delete Patient"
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
        <span>
          {total} patients · Page {page} of {totalPages}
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

      <Modal
        open={Boolean(modalMode)}
        onClose={() => setModalMode(null)}
        title={modalMode === 'create' ? 'Register New Patient' : 'Edit Patient Record'}
        maxWidth="md"
      >
        <form onSubmit={handleSubmit} className="p-5 space-y-3 text-xs">
          <input
            required
            placeholder="Full Name"
            value={form.full_name}
            onChange={(e) => setForm({ ...form, full_name: e.target.value })}
            className={inputCls}
          />
          <div className="grid grid-cols-2 gap-3">
            <input
              required
              type="number"
              min={0}
              max={120}
              placeholder="Age"
              value={form.age}
              onChange={(e) => setForm({ ...form, age: e.target.value })}
              className={inputCls}
            />
            <select
              value={form.gender}
              onChange={(e) => setForm({ ...form, gender: e.target.value })}
              className={inputCls}
            >
              <option value="Female">Female</option>
              <option value="Male">Male</option>
              <option value="Other">Other</option>
            </select>
          </div>
          <input
            required
            placeholder="Phone"
            value={form.phone}
            onChange={(e) => setForm({ ...form, phone: e.target.value })}
            className={inputCls}
          />
          <input
            required
            type="email"
            placeholder="Email"
            value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
            className={inputCls}
          />
          <div className="grid grid-cols-2 gap-3">
            <input
              placeholder="Blood Group"
              value={form.blood_group}
              onChange={(e) => setForm({ ...form, blood_group: e.target.value })}
              className={inputCls}
            />
            <input
              placeholder="Emergency Contact"
              value={form.emergency_contact}
              onChange={(e) =>
                setForm({ ...form, emergency_contact: e.target.value })
              }
              className={inputCls}
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setModalMode(null)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={saving}>
              Save Patient
            </Button>
          </div>
        </form>
      </Modal>

      <Drawer
        open={historyAppts !== null && Boolean(selectedPatient)}
        onClose={() => setHistoryAppts(null)}
        title={`Appointments · ${selectedPatient?.full_name || ''}`}
        subtitle={selectedPatient?.patient_id}
      >
        {historyAppts && historyAppts.length === 0 ? (
          <EmptyState
            icon={<History className="w-5 h-5" />}
            title="No linked appointments"
            description="This patient has no scheduled or past visits yet."
          />
        ) : (
          <div className="space-y-2.5">
            {historyAppts?.map((a) => (
              <div
                key={a.appointment_id}
                className="p-3 rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-slate-50/70 dark:bg-aegis-navyElevated/60 text-xs flex justify-between items-center gap-2"
              >
                <div className="min-w-0">
                  <p className="font-semibold text-slate-900 dark:text-slate-100 truncate">
                    {a.doctor_name}
                  </p>
                  <p className="font-mono text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                    {a.appointment_id} · {a.appointment_date} {a.appointment_time}
                  </p>
                </div>
                <span className="px-2 py-0.5 rounded bg-teal-50 dark:bg-teal-950/60 text-teal-800 dark:text-teal-300 font-medium flex-shrink-0">
                  {a.status}
                </span>
              </div>
            ))}
          </div>
        )}
      </Drawer>

      <Modal
        open={Boolean(confirmDelete)}
        onClose={() => setConfirmDelete(null)}
        title="Delete Patient Record"
        maxWidth="sm"
      >
        <div className="p-5 space-y-4 text-xs">
          <p className="text-slate-600 dark:text-slate-300">
            Permanently delete <strong>{confirmDelete?.full_name}</strong> and all linked
            appointments?
          </p>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setConfirmDelete(null)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={saving}
              onClick={() => void handleDelete()}
            >
              Delete
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
