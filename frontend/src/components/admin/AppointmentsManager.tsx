import { useCallback, useEffect, useState } from 'react'
import { CalendarDays, CalendarPlus, Edit3, Search, Trash2 } from 'lucide-react'
import { api } from '../../api/client'
import type { Appointment } from '../../types'
import {
  Button,
  EmptyState,
  ErrorState,
  Modal,
  TableSkeleton,
  useToast,
} from '../ui'

const STATUS_BADGES: Record<string, string> = {
  Scheduled:
    'bg-teal-50 dark:bg-teal-950/60 text-teal-800 dark:text-teal-300 border-teal-200 dark:border-teal-800/60',
  Completed:
    'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-800 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800/60',
  Cancelled:
    'bg-red-50 dark:bg-red-950/60 text-red-800 dark:text-red-300 border-red-200 dark:border-red-800/60',
  Rescheduled:
    'bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border-amber-200 dark:border-amber-800/60',
}

const CLINIC_SLOTS = [
  '09:00', '09:30', '10:00', '10:30', '11:00', '11:30', '12:00', '12:30',
  '14:00', '14:30', '15:00', '15:30', '16:00', '16:30',
]

export function AppointmentsManager({ onMutate }: { onMutate: () => void }) {
  const { pushToast } = useToast()
  const [items, setItems] = useState<Appointment[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [dateFilter, setDateFilter] = useState('')
  const [error, setError] = useState<string | null>(null)

  const [createOpen, setCreateOpen] = useState(false)
  const [editing, setEditing] = useState<Appointment | null>(null)
  const [confirmDelete, setConfirmDelete] = useState<Appointment | null>(null)
  const [saving, setSaving] = useState(false)

  const [newForm, setNewForm] = useState({
    full_name: '',
    age: '30',
    gender: 'Female',
    phone: '',
    email: '',
    doctor_name: '',
    speciality_or_issue: 'Cardiology',
    care_type: 'Specialised',
    appointment_date: new Date().toISOString().slice(0, 10),
    appointment_time: '10:00',
    symptoms_summary: '',
  })

  const [editForm, setEditForm] = useState({
    doctor_name: '',
    appointment_date: '',
    appointment_time: '',
    status: 'Scheduled',
    symptoms_summary: '',
  })

  const fetchData = useCallback(async () => {
    setError(null)
    setLoading(true)
    try {
      const res = await api.admin.listAppointments({
        search: search || undefined,
        status: statusFilter || undefined,
        date: dateFilter || undefined,
        page,
        page_size: 15,
      })
      setItems(res.items)
      setTotal(res.total)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load appointments.')
    } finally {
      setLoading(false)
    }
  }, [search, statusFilter, dateFilter, page])

  useEffect(() => {
    void fetchData()
  }, [fetchData])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSaving(true)
    try {
      await api.admin.createAppointment({
        ...newForm,
        age: Number(newForm.age),
      })
      setCreateOpen(false)
      pushToast({ variant: 'success', title: 'Appointment created' })
      await fetchData()
      onMutate()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create appointment.')
    } finally {
      setSaving(false)
    }
  }

  const handleUpdate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!editing) return
    setError(null)
    setSaving(true)
    try {
      await api.admin.updateAppointment(editing.appointment_id, editForm)
      setEditing(null)
      pushToast({ variant: 'success', title: 'Appointment updated' })
      await fetchData()
      onMutate()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update appointment.')
    } finally {
      setSaving(false)
    }
  }

  const handleQuickStatus = async (appt: Appointment, nextStatus: string) => {
    try {
      await api.admin.updateAppointment(appt.appointment_id, { status: nextStatus })
      pushToast({
        variant: 'info',
        title: `Marked ${nextStatus}`,
        description: appt.appointment_id,
      })
      await fetchData()
      onMutate()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Status update failed.')
    }
  }

  const handleDelete = async () => {
    if (!confirmDelete) return
    setSaving(true)
    try {
      await api.admin.deleteAppointment(confirmDelete.appointment_id)
      pushToast({
        variant: 'warning',
        title: 'Appointment deleted',
        description: confirmDelete.appointment_id,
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
        <div className="flex flex-wrap items-center gap-2 flex-1 min-w-0">
          <div className="relative min-w-[200px] flex-1 max-w-xs">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
                setPage(1)
              }}
              placeholder="Search ID, patient, doctor..."
              className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-slate-50/50 dark:bg-aegis-navyElevated text-slate-900 dark:text-slate-100"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value)
              setPage(1)
            }}
            className="px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-800 dark:text-slate-200"
          >
            <option value="">All Statuses</option>
            <option value="Scheduled">Scheduled</option>
            <option value="Rescheduled">Rescheduled</option>
            <option value="Completed">Completed</option>
            <option value="Cancelled">Cancelled</option>
          </select>
          <input
            type="date"
            value={dateFilter}
            onChange={(e) => {
              setDateFilter(e.target.value)
              setPage(1)
            }}
            className="px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-aegis-navyBorder bg-white dark:bg-aegis-navyElevated text-slate-800 dark:text-slate-200"
          />
        </div>

        <Button variant="primary" size="sm" onClick={() => setCreateOpen(true)}>
          <CalendarPlus className="w-3.5 h-3.5" />
          New Walk-in Booking
        </Button>
      </div>

      <div className="bg-white dark:bg-aegis-navySurface border border-slate-200 dark:border-aegis-navyBorder rounded-xl overflow-hidden">
        {loading ? (
          <TableSkeleton rows={6} cols={6} />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<CalendarDays className="w-5 h-5" />}
            title="No appointments found"
            description="Adjust your filters or create a walk-in / phone booking."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 dark:bg-aegis-navyElevated border-b border-slate-200 dark:border-aegis-navyBorder text-slate-500 dark:text-slate-400">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Reference</th>
                  <th className="px-4 py-2.5 font-medium">Patient</th>
                  <th className="px-4 py-2.5 font-medium">Physician</th>
                  <th className="px-4 py-2.5 font-medium">Department</th>
                  <th className="px-4 py-2.5 font-medium">Schedule</th>
                  <th className="px-4 py-2.5 font-medium">Status</th>
                  <th className="px-4 py-2.5 font-medium text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-aegis-navyBorder">
                {items.map((a) => (
                  <tr
                    key={a.appointment_id}
                    className="hover:bg-slate-50/70 dark:hover:bg-aegis-navyElevated/50 transition-colors"
                  >
                    <td className="px-4 py-2.5 font-mono font-medium text-slate-900 dark:text-slate-100 whitespace-nowrap">
                      {a.appointment_id}
                    </td>
                    <td className="px-4 py-2.5 font-medium text-slate-800 dark:text-slate-200">
                      {a.patient_name}
                    </td>
                    <td className="px-4 py-2.5 text-slate-600 dark:text-slate-300">
                      {a.doctor_name}
                    </td>
                    <td className="px-4 py-2.5 text-slate-600 dark:text-slate-300">
                      {a.speciality_or_issue}{' '}
                      <span className="text-[10px] text-slate-400">({a.care_type})</span>
                    </td>
                    <td className="px-4 py-2.5 font-mono text-slate-700 dark:text-slate-200 whitespace-nowrap">
                      {a.appointment_date} · {a.appointment_time}
                    </td>
                    <td className="px-4 py-2.5">
                      <select
                        value={a.status}
                        onChange={(e) => void handleQuickStatus(a, e.target.value)}
                        aria-label={`Status for ${a.appointment_id}`}
                        className={`px-2 py-0.5 rounded-md text-[11px] font-medium border ${
                          STATUS_BADGES[a.status] || 'bg-slate-100 text-slate-800'
                        }`}
                      >
                        <option value="Scheduled">Scheduled</option>
                        <option value="Rescheduled">Rescheduled</option>
                        <option value="Completed">Completed</option>
                        <option value="Cancelled">Cancelled</option>
                      </select>
                    </td>
                    <td className="px-4 py-2.5 text-right space-x-1 whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => {
                          setEditing(a)
                          setEditForm({
                            doctor_name: a.doctor_name,
                            appointment_date: a.appointment_date,
                            appointment_time: a.appointment_time,
                            status: a.status,
                            symptoms_summary: a.symptoms_summary,
                          })
                        }}
                        className="p-1.5 rounded-md border border-slate-200 dark:border-aegis-navyBorder hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
                        title="Reschedule / Edit"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDelete(a)}
                        className="p-1.5 rounded-md border border-red-200 dark:border-red-900/60 hover:bg-red-50 dark:hover:bg-red-950/40 text-red-600 dark:text-red-400"
                        title="Hard Delete"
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
          {total} appointments · Page {page} of {totalPages}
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
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Create Walk-In / Phone Appointment"
        maxWidth="lg"
      >
        <form onSubmit={handleCreate} className="p-5 space-y-3 text-xs">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <input
              required
              placeholder="Patient Full Name"
              value={newForm.full_name}
              onChange={(e) => setNewForm({ ...newForm, full_name: e.target.value })}
              className={inputCls}
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                required
                type="number"
                min={0}
                max={120}
                placeholder="Age"
                value={newForm.age}
                onChange={(e) => setNewForm({ ...newForm, age: e.target.value })}
                className={inputCls}
              />
              <select
                value={newForm.gender}
                onChange={(e) => setNewForm({ ...newForm, gender: e.target.value })}
                className={inputCls}
              >
                <option value="Female">Female</option>
                <option value="Male">Male</option>
                <option value="Other">Other</option>
              </select>
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <input
              required
              placeholder="Phone"
              value={newForm.phone}
              onChange={(e) => setNewForm({ ...newForm, phone: e.target.value })}
              className={inputCls}
            />
            <input
              required
              type="email"
              placeholder="Email"
              value={newForm.email}
              onChange={(e) => setNewForm({ ...newForm, email: e.target.value })}
              className={inputCls}
            />
          </div>
          <input
            required
            placeholder="Doctor Name (e.g. Dr. Aarav Deshmukh, MD, DM (Cardiology))"
            value={newForm.doctor_name}
            onChange={(e) => setNewForm({ ...newForm, doctor_name: e.target.value })}
            className={inputCls}
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <input
              required
              placeholder="Speciality or Issue"
              value={newForm.speciality_or_issue}
              onChange={(e) =>
                setNewForm({ ...newForm, speciality_or_issue: e.target.value })
              }
              className={inputCls}
            />
            <select
              value={newForm.care_type}
              onChange={(e) => setNewForm({ ...newForm, care_type: e.target.value })}
              className={inputCls}
            >
              <option value="Specialised">Specialised</option>
              <option value="General">General</option>
            </select>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <input
              required
              type="date"
              value={newForm.appointment_date}
              onChange={(e) =>
                setNewForm({ ...newForm, appointment_date: e.target.value })
              }
              className={inputCls}
            />
            <select
              value={newForm.appointment_time}
              onChange={(e) =>
                setNewForm({ ...newForm, appointment_time: e.target.value })
              }
              className={inputCls}
            >
              {CLINIC_SLOTS.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>
          <textarea
            rows={2}
            placeholder="Symptoms / intake summary"
            value={newForm.symptoms_summary}
            onChange={(e) =>
              setNewForm({ ...newForm, symptoms_summary: e.target.value })
            }
            className={inputCls}
          />
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={saving}>
              Create Appointment
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={Boolean(editing)}
        onClose={() => setEditing(null)}
        title={`Reschedule ${editing?.appointment_id || ''}`}
        maxWidth="md"
      >
        <form onSubmit={handleUpdate} className="p-5 space-y-3 text-xs">
          <input
            required
            value={editForm.doctor_name}
            onChange={(e) =>
              setEditForm({ ...editForm, doctor_name: e.target.value })
            }
            className={inputCls}
          />
          <div className="grid grid-cols-2 gap-3">
            <input
              required
              type="date"
              value={editForm.appointment_date}
              onChange={(e) =>
                setEditForm({ ...editForm, appointment_date: e.target.value })
              }
              className={inputCls}
            />
            <select
              value={editForm.appointment_time}
              onChange={(e) =>
                setEditForm({ ...editForm, appointment_time: e.target.value })
              }
              className={inputCls}
            >
              {CLINIC_SLOTS.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>
          <select
            value={editForm.status}
            onChange={(e) => setEditForm({ ...editForm, status: e.target.value })}
            className={inputCls}
          >
            <option value="Scheduled">Scheduled</option>
            <option value="Rescheduled">Rescheduled</option>
            <option value="Completed">Completed</option>
            <option value="Cancelled">Cancelled</option>
          </select>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setEditing(null)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={saving}>
              Save Changes
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={Boolean(confirmDelete)}
        onClose={() => setConfirmDelete(null)}
        title="Confirm Hard Delete"
        maxWidth="sm"
      >
        <div className="p-5 space-y-4 text-xs">
          <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
            Permanently delete appointment{' '}
            <strong className="font-mono text-slate-900 dark:text-slate-100">
              {confirmDelete?.appointment_id}
            </strong>{' '}
            for <strong>{confirmDelete?.patient_name}</strong>? This action cannot be undone.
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
              Delete Permanently
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
