import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client'
import type {
  Appointment,
  ChatMessage,
  DoctorRecord,
  SystemStatus,
} from '../../types'

const SESSION_STORAGE_KEY = 'aegis_patient_session_id'

function generateSessionId(): string {
  return `sess-${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36)}`
}

function getOrCreateSessionId(): string {
  try {
    const saved = localStorage.getItem(SESSION_STORAGE_KEY)
    if (saved && saved.trim()) return saved.trim()
    const fresh = generateSessionId()
    localStorage.setItem(SESSION_STORAGE_KEY, fresh)
    return fresh
  } catch {
    return generateSessionId()
  }
}

function formatTimeNow(): string {
  return new Date().toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function usePatientSession() {
  const [sessionId, setSessionId] = useState<string>(getOrCreateSessionId)
  const [statusInfo, setStatusInfo] = useState<SystemStatus | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [recovering, setRecovering] = useState<boolean>(true)
  const [sending, setSending] = useState<boolean>(false)
  const [stageLabel, setStageLabel] = useState<string | null>(null)

  const [emergencyCategory, setEmergencyCategory] = useState<string | null>(null)
  const [activeDoctors, setActiveDoctors] = useState<DoctorRecord[]>([])
  const [guidanceSteps, setGuidanceSteps] = useState<string[]>([])
  const [specialityOrIssue, setSpecialityOrIssue] = useState<string | null>(null)
  const [careType, setCareType] = useState<'Specialised' | 'General' | null>(null)
  const [mcpServerUsed, setMcpServerUsed] = useState<string | null>(null)
  const [lastSymptoms, setLastSymptoms] = useState<string>('')
  const [latestAppointment, setLatestAppointment] = useState<Appointment | null>(null)

  const refreshSystemStatus = useCallback(async () => {
    try {
      const data = await api.getSystemStatus()
      setStatusInfo(data)
    } catch {
      // ignore initial status fetch failure; header handles unconfigured state cleanly
    }
  }, [])

  useEffect(() => {
    void refreshSystemStatus()
  }, [refreshSystemStatus])

  // Recover existing conversation on refresh from /api/chat/history/{session_id}
  useEffect(() => {
    let cancelled = false
    const recover = async () => {
      setRecovering(true)
      try {
        const hist = await api.getChatHistory(sessionId)
        if (cancelled) return
        if (hist.messages && hist.messages.length > 0) {
          const recovered: ChatMessage[] = hist.messages.map((m, idx) => {
            const isLastAssistant =
              m.role === 'assistant' && idx === hist.messages.length - 1
            return {
              id: `rec-${idx}-${Date.now()}`,
              role: m.role,
              content: m.content,
              timestamp: 'Recovered',
              meta: isLastAssistant
                ? {
                    session_id: hist.session_id,
                    reply: m.content,
                    emergency_flag: hist.emergency_flag,
                    emergency_category: hist.emergency_flag ? 'Clinical Alert' : null,
                    intent: hist.care_type || 'General',
                    care_type: hist.care_type,
                    speciality_or_issue: hist.speciality_or_issue,
                    mcp_server_used: hist.doctors.length > 0 ? 'recovered_mcp' : null,
                    doctors: hist.doctors || [],
                    rejected_doctors: [],
                    guidance_steps: hist.guidance_steps || [],
                    selected_doctor: hist.selected_doctor,
                    booking_confirmed: Boolean(hist.appointment_id),
                    appointment_id: hist.appointment_id,
                    fallback_triggered: false,
                    agent_route: 'recovered',
                    llm_provider: '',
                    llm_model: '',
                    prompt_tokens: 0,
                    completion_tokens: 0,
                    total_tokens: 0,
                    estimated_cost_usd: 0,
                    latency_ms: 0,
                  }
                : undefined,
            }
          })
          setMessages(recovered)
          setActiveDoctors(hist.doctors || [])
          setGuidanceSteps(hist.guidance_steps || [])
          setSpecialityOrIssue(hist.speciality_or_issue)
          setCareType(hist.care_type)
          if (hist.emergency_flag) {
            setEmergencyCategory('Clinical Emergency')
          }
          const firstUser = hist.messages.find((m) => m.role === 'user')
          if (firstUser) setLastSymptoms(firstUser.content)
        }
      } catch {
        // fresh session or offline recovery unavailable — start cleanly
      } finally {
        if (!cancelled) setRecovering(false)
      }
    }
    void recover()
    return () => {
      cancelled = true
    }
  }, [sessionId])

  const sendMessage = useCallback(
    async (textToSend: string) => {
      const trimmed = textToSend.trim()
      if (!trimmed || sending) return

      const now = formatTimeNow()
      const userMsg: ChatMessage = {
        id: `u-${Date.now()}`,
        role: 'user',
        content: trimmed,
        timestamp: now,
      }
      const assistantId = `a-${Date.now()}`

      setMessages((prev) => [
        ...prev,
        userMsg,
        {
          id: assistantId,
          role: 'assistant',
          content: '',
          timestamp: now,
        },
      ])
      setSending(true)
      setStageLabel('Evaluating clinical safety')
      if (!activeDoctors.length) {
        setLastSymptoms(trimmed)
      }

      try {
        await api.streamChat(sessionId, trimmed, {
          onStatus: (stage) => {
            if (stage === 'evaluating_clinical_safety') {
              setStageLabel('Checking clinical safety & routing')
            } else {
              setStageLabel('Preparing response')
            }
          },
          onToken: (chunk) => {
            setStageLabel(null)
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, content: m.content + chunk } : m
              )
            )
          },
          onMetadata: (meta) => {
            setStageLabel(null)
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, content: meta.reply || m.content, meta }
                  : m
              )
            )
            if (meta.emergency_flag) {
              setEmergencyCategory(meta.emergency_category || 'Medical Emergency')
            }
            setActiveDoctors(meta.doctors || [])
            if (meta.guidance_steps?.length) {
              setGuidanceSteps(meta.guidance_steps)
            } else if (meta.emergency_flag || meta.fallback_triggered) {
              setGuidanceSteps([])
            }
            if (meta.speciality_or_issue) {
              setSpecialityOrIssue(meta.speciality_or_issue)
            }
            if (meta.care_type) {
              setCareType(meta.care_type)
            }
            if (meta.mcp_server_used) {
              setMcpServerUsed(meta.mcp_server_used)
            }
          },
        })
      } catch (err) {
        const errorText =
          err instanceof Error
            ? err.message
            : 'Unable to reach clinical triage service. Please retry.'
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? {
                  ...m,
                  content: '',
                  error: errorText,
                  failedPrompt: trimmed,
                }
              : m
          )
        )
      } finally {
        setStageLabel(null)
        setSending(false)
      }
    },
    [sending, sessionId, activeDoctors.length]
  )

  const retryMessage = useCallback(
    (failedMsgId: string, prompt: string) => {
      setMessages((prev) =>
        prev.filter((m) => m.id !== failedMsgId)
      )
      void sendMessage(prompt)
    },
    [sendMessage]
  )

  const startNewSession = useCallback(() => {
    const fresh = generateSessionId()
    try {
      localStorage.setItem(SESSION_STORAGE_KEY, fresh)
    } catch {
      // ignore
    }
    setSessionId(fresh)
    setMessages([])
    setEmergencyCategory(null)
    setActiveDoctors([])
    setGuidanceSteps([])
    setSpecialityOrIssue(null)
    setCareType(null)
    setMcpServerUsed(null)
    setLastSymptoms('')
    setLatestAppointment(null)
    setRecovering(false)
  }, [])

  const appendConfirmedAppointment = useCallback((appt: Appointment) => {
    setLatestAppointment(appt)
    setMessages((prev) => [
      ...prev,
      {
        id: `conf-${Date.now()}`,
        role: 'assistant',
        timestamp: formatTimeNow(),
        content: `Your appointment with **${appt.doctor_name}** has been officially confirmed.`,
        confirmedAppointment: appt,
      },
    ])
  }, [])

  return {
    sessionId,
    statusInfo,
    messages,
    recovering,
    sending,
    stageLabel,
    emergencyCategory,
    activeDoctors,
    guidanceSteps,
    specialityOrIssue,
    careType,
    mcpServerUsed,
    lastSymptoms,
    latestAppointment,
    sendMessage,
    retryMessage,
    startNewSession,
    appendConfirmedAppointment,
    refreshSystemStatus,
  }
}
