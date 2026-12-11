import type {
  AdminAuditEntry,
  AdminOverview,
  AIUsageLog,
  Appointment,
  ChatHistoryResponse,
  ChatResponse,
  DoctorRecord,
  GuidanceItem,
  Paginated,
  Patient,
  SystemStatus,
  TimeSlot,
} from '../types'

const ADMIN_KEY_STORAGE = 'hospital_admin_secret_key'

export function getStoredAdminKey(): string {
  return sessionStorage.getItem(ADMIN_KEY_STORAGE) || ''
}

export function setStoredAdminKey(key: string): void {
  if (key) {
    sessionStorage.setItem(ADMIN_KEY_STORAGE, key)
  } else {
    sessionStorage.removeItem(ADMIN_KEY_STORAGE)
  }
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(
  url: string,
  options: RequestInit = {},
  adminKey?: string
): Promise<T> {
  const headers = new Headers(options.headers || {})
  if (!headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json')
  }
  const keyToUse = adminKey ?? getStoredAdminKey()
  if (url.startsWith('/api/admin') && keyToUse) {
    headers.set('X-Admin-Key', keyToUse)
  }

  const res = await fetch(url, { ...options, headers })
  if (!res.ok) {
    let msg = `Request failed (${res.status})`
    try {
      const data = await res.json()
      if (data?.detail) msg = String(data.detail)
    } catch {
      // ignore non-json error body
    }
    throw new ApiError(res.status, msg)
  }
  return (await res.json()) as T
}

export const api = {
  getSystemStatus: () => request<SystemStatus>('/api/system/status'),

  getChatHistory: (session_id: string) =>
    request<ChatHistoryResponse>(
      `/api/chat/history/${encodeURIComponent(session_id)}`
    ),

  sendChat: (session_id: string, message: string) =>
    request<ChatResponse>('/api/chat', {
      method: 'POST',
      body: JSON.stringify({ session_id, message }),
    }),

  stopGeneration: (session_id: string, generation_id?: string | null) =>
    request<{ session_id: string; generation_id: string | null; status: string }>(
      '/api/chat/stop',
      {
        method: 'POST',
        body: JSON.stringify({ session_id, generation_id }),
      }
    ),

  streamChat: async (
    session_id: string,
    message: string,
    handlers: {
      onToken: (text: string) => void
      onMetadata: (meta: ChatResponse) => void
      onStatus?: (stage: string, label?: string, generationId?: string) => void
      onStopped?: (data: { partial_text?: string; generation_id?: string }) => void
      signal?: AbortSignal
    }
  ): Promise<void> => {
    const res = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id, message }),
      signal: handlers.signal,
    })
    if (!res.ok || !res.body) {
      let errMsg = 'Failed to stream clinical response.'
      try {
        const data = await res.json()
        if (data?.detail) errMsg = String(data.detail)
      } catch {
        // ignore non-json error body
      }
      throw new ApiError(res.status, errMsg)
    }
    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const blocks = buffer.split('\n\n')
        buffer = blocks.pop() || ''

        for (const block of blocks) {
          const lines = block.split('\n')
          let eventName = 'message'
          let dataLine = ''
          for (const line of lines) {
            if (line.startsWith('event:')) eventName = line.slice(6).trim()
            if (line.startsWith('data:')) dataLine += line.slice(5).trim()
          }
          if (!dataLine) continue
          const parsed = JSON.parse(dataLine)
          if (eventName === 'status' && handlers.onStatus) {
            handlers.onStatus(parsed.stage, parsed.label, parsed.generation_id)
          } else if (eventName === 'token') {
            handlers.onToken(parsed.text || '')
          } else if (eventName === 'metadata') {
            handlers.onMetadata(parsed as ChatResponse)
          } else if (eventName === 'stopped') {
            handlers.onStopped?.(parsed)
            return
          } else if (eventName === 'error') {
            throw new ApiError(500, parsed.detail || 'Streaming error')
          }
        }
      }
    } finally {
      try {
        await reader.cancel()
      } catch {
        // ignore already closed reader
      }
    }
  },

  getSlots: (doctorName: string, appointmentDate: string) =>
    request<{ doctor_name: string; appointment_date: string; slots: TimeSlot[] }>(
      `/api/appointments/slots?doctor_name=${encodeURIComponent(
        doctorName
      )}&appointment_date=${encodeURIComponent(appointmentDate)}`
    ),

  bookAppointment: (payload: {
    full_name: string
    age: number
    gender: string
    phone: string
    email: string
    doctor_name: string
    speciality_or_issue?: string | null
    care_type?: 'Specialised' | 'General' | null
    appointment_date: string
    appointment_time: string
    symptoms_summary: string
    blood_group?: string
    emergency_contact?: string
  }) =>
    request<{ message: string; appointment: Appointment; patient_id: string }>(
      '/api/appointments/book',
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  admin: {
    overview: (key?: string) =>
      request<AdminOverview>('/api/admin/overview', {}, key),

    listAppointments: (params: Record<string, string | number | undefined>) => {
      const qs = new URLSearchParams()
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== '') qs.set(k, String(v))
      })
      return request<Paginated<Appointment>>(`/api/admin/appointments?${qs.toString()}`)
    },
    createAppointment: (payload: Record<string, unknown>) =>
      request<{ appointment: Appointment; patient_id: string }>(
        '/api/admin/appointments',
        { method: 'POST', body: JSON.stringify(payload) }
      ),
    updateAppointment: (id: string, payload: Record<string, unknown>) =>
      request<{ appointment: Appointment }>(`/api/admin/appointments/${id}`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      }),
    deleteAppointment: (id: string) =>
      request<{ deleted: boolean }>(`/api/admin/appointments/${id}`, {
        method: 'DELETE',
      }),

    listPatients: (params: { search?: string; page?: number; page_size?: number }) => {
      const qs = new URLSearchParams()
      if (params.search) qs.set('search', params.search)
      if (params.page) qs.set('page', String(params.page))
      if (params.page_size) qs.set('page_size', String(params.page_size))
      return request<Paginated<Patient>>(`/api/admin/patients?${qs.toString()}`)
    },
    createPatient: (payload: Record<string, unknown>) =>
      request<{ patient: Patient }>('/api/admin/patients', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    updatePatient: (id: string, payload: Record<string, unknown>) =>
      request<{ patient: Patient }>(`/api/admin/patients/${id}`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      }),
    deletePatient: (id: string) =>
      request<{ deleted: boolean }>(`/api/admin/patients/${id}`, {
        method: 'DELETE',
      }),
    getPatientAppointments: (id: string) =>
      request<{ patient_id: string; appointments: Appointment[] }>(
        `/api/admin/patients/${id}/appointments`
      ),

    listSpecialists: (params: {
      speciality_name?: string
      search?: string
      page?: number
      page_size?: number
    }) => {
      const qs = new URLSearchParams()
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== '') qs.set(k, String(v))
      })
      return request<Paginated<DoctorRecord>>(
        `/api/admin/doctors/specialists?${qs.toString()}`
      )
    },
    addSpecialist: (speciality_name: string, doctor_name: string) =>
      request<{ success: boolean; doctor: DoctorRecord }>(
        '/api/admin/doctors/specialists',
        {
          method: 'POST',
          body: JSON.stringify({ speciality_name, doctor_name }),
        }
      ),
    updateSpecialist: (id: number, speciality_name: string, doctor_name: string) =>
      request<{ success: boolean; doctor: DoctorRecord }>(
        `/api/admin/doctors/specialists/${id}`,
        {
          method: 'PUT',
          body: JSON.stringify({ speciality_name, doctor_name }),
        }
      ),
    deleteSpecialist: (id: number) =>
      request<{ success: boolean }>(`/api/admin/doctors/specialists/${id}`, {
        method: 'DELETE',
      }),

    listGuidance: () =>
      request<{ items: GuidanceItem[] }>('/api/admin/doctors/guidance'),
    updateGuidance: (speciality_name: string, description: string) =>
      request<{ success: boolean; guidance: GuidanceItem }>(
        `/api/admin/doctors/guidance/${encodeURIComponent(speciality_name)}`,
        {
          method: 'PUT',
          body: JSON.stringify({ description }),
        }
      ),

    listGeneral: (params: {
      issue_name?: string
      search?: string
      page?: number
      page_size?: number
    }) => {
      const qs = new URLSearchParams()
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== '') qs.set(k, String(v))
      })
      return request<Paginated<DoctorRecord>>(
        `/api/admin/doctors/general?${qs.toString()}`
      )
    },
    addGeneral: (issue_name: string, doctor_name: string) =>
      request<{ success: boolean; doctor: DoctorRecord }>(
        '/api/admin/doctors/general',
        {
          method: 'POST',
          body: JSON.stringify({ issue_name, doctor_name }),
        }
      ),
    updateGeneral: (id: number, issue_name: string, doctor_name: string) =>
      request<{ success: boolean; doctor: DoctorRecord }>(
        `/api/admin/doctors/general/${id}`,
        {
          method: 'PUT',
          body: JSON.stringify({ issue_name, doctor_name }),
        }
      ),
    deleteGeneral: (id: number) =>
      request<{ success: boolean }>(`/api/admin/doctors/general/${id}`, {
        method: 'DELETE',
      }),

    listLogs: (params: {
      intent?: string
      provider?: string
      emergency_only?: boolean
      search?: string
      page?: number
      page_size?: number
    }) => {
      const qs = new URLSearchParams()
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== '' && v !== false) qs.set(k, String(v))
      })
      return request<Paginated<AIUsageLog>>(`/api/admin/logs?${qs.toString()}`)
    },

    exportLogsCsv: async () => {
      const res = await fetch('/api/admin/logs/export.csv', {
        headers: { 'X-Admin-Key': getStoredAdminKey() },
      })
      if (!res.ok) throw new ApiError(res.status, 'Failed to export CSV logs')
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = 'hospital_ai_usage_logs.csv'
      a.click()
      URL.revokeObjectURL(url)
    },

    listAuditTrail: (page = 1, page_size = 50) =>
      request<Paginated<AdminAuditEntry>>(
        `/api/admin/audit-trail?page=${page}&page_size=${page_size}`
      ),
  },
}
