import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type {
  Appointment,
  ChatMessage,
  DoctorRecord,
  GenerationStatus,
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
  const [generationStatus, setGenerationStatus] = useState<GenerationStatus>('IDLE')
  const [stageLabel, setStageLabel] = useState<string | null>(null)

  const [emergencyCategory, setEmergencyCategory] = useState<string | null>(null)
  const [activeDoctors, setActiveDoctors] = useState<DoctorRecord[]>([])
  const [guidanceSteps, setGuidanceSteps] = useState<string[]>([])
  const [specialityOrIssue, setSpecialityOrIssue] = useState<string | null>(null)
  const [careType, setCareType] = useState<'Specialised' | 'General' | null>(null)
  const [mcpServerUsed, setMcpServerUsed] = useState<string | null>(null)
  const [lastSymptoms, setLastSymptoms] = useState<string>('')
  const [latestAppointment, setLatestAppointment] = useState<Appointment | null>(null)

  const abortControllerRef = useRef<AbortController | null>(null)
  const activeGenIdRef = useRef<string | null>(null)
  const inFlightRef = useRef<boolean>(false)

  const refreshSystemStatus = useCallback(async () => {
    try {
      const data = await api.getSystemStatus()
      setStatusInfo(data)
    } catch {
      // Hospital name and phone fall back gracefully
    }
  }, [])

  useEffect(() => {
    void refreshSystemStatus()
    return () => {
      abortControllerRef.current?.abort()
    }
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
              timestamp: 'Earlier today',
              meta: isLastAssistant
                ? {
                    session_id: hist.session_id,
                    reply: m.content,
                    emergency_flag: hist.emergency_flag,
                    emergency_category: hist.emergency_flag ? 'Urgent Care Notice' : null,
                    intent: hist.care_type || 'General',
                    care_type: hist.care_type,
                    speciality_or_issue: hist.speciality_or_issue,
                    mcp_server_used: hist.doctors.length > 0 ? 'recovered_mcp' : null,
                    doctors: hist.response_type === 'doctor_results' ? hist.doctors || [] : [],
                    rejected_doctors: [],
                    guidance_steps: hist.response_type === 'doctor_results' ? hist.guidance_steps || [] : [],
                    selected_doctor: hist.selected_doctor,
                    selected_doctor_id: hist.selected_doctor_id,
                    workflow_stage: hist.workflow_stage,
                    response_type: hist.response_type || 'conversational',
                    pending_field: hist.pending_field,
                    pending_question: hist.pending_question,
                    appointment_draft_status: hist.appointment_draft_status,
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
          if (hist.doctors && hist.doctors.length > 0) {
            setMcpServerUsed('recovered_mcp')
          }
          if (hist.emergency_flag) {
            setEmergencyCategory('Urgent Care Notice')
          }
          const firstUser = hist.messages.find((m) => m.role === 'user')
          if (firstUser) setLastSymptoms(firstUser.content)
        }
      } catch {
        // Fresh session
      } finally {
        if (!cancelled) setRecovering(false)
      }
    }
    void recover()
    return () => {
      cancelled = true
    }
  }, [sessionId])

  const stopGeneration = useCallback(() => {
    if (!inFlightRef.current) return
    setGenerationStatus('CANCELLING')
    const genId = activeGenIdRef.current
    void api.stopGeneration(sessionId, genId).catch(() => {
      // AbortController below still tears down stream cleanly
    })
    abortControllerRef.current?.abort()
  }, [sessionId])

  const sendMessage = useCallback(
    async (textToSend: string) => {
      const trimmed = textToSend.trim()
      if (!trimmed || inFlightRef.current) return

      inFlightRef.current = true
      const controller = new AbortController()
      abortControllerRef.current = controller
      activeGenIdRef.current = null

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
          streaming: true,
        },
      ])
      setSending(true)
      setGenerationStatus('GENERATING')
      setStageLabel('Reviewing your request')
      if (!activeDoctors.length) {
        setLastSymptoms(trimmed)
      }

      try {
        let receivedMetadata = false
        await api.streamChat(sessionId, trimmed, {
          signal: controller.signal,
          onStatus: (_stage, label, generationId) => {
            if (generationId) activeGenIdRef.current = generationId
            setStageLabel(label || 'Preparing care guidance')
          },
          onToken: (chunk) => {
            setStageLabel(null)
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, content: m.content + chunk } : m
              )
            )
          },
          onStopped: (data) => {
            receivedMetadata = true
            setStageLabel(null)
            setGenerationStatus('STOPPED')
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      content: m.content || data.partial_text || '',
                      streaming: false,
                      stopped: true,
                    }
                  : m
              )
            )
          },
          onMetadata: (meta) => {
            receivedMetadata = true
            setStageLabel(null)
            setGenerationStatus('COMPLETED')
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      content: meta.reply || m.content,
                      meta,
                      streaming: false,
                    }
                  : m
              )
            )
            if (meta.emergency_flag) {
              setEmergencyCategory(meta.emergency_category || 'Medical Emergency')
              setActiveDoctors([])
              setGuidanceSteps([])
              return
            }
            if (meta.response_type === 'doctor_results') {
              setActiveDoctors(meta.doctors || [])
              setGuidanceSteps(meta.guidance_steps || [])
            } else if (
              meta.fallback_triggered ||
              meta.response_type === 'domain_restriction' ||
              meta.response_type === 'safety_check' ||
              meta.workflow_stage === 'FOLLOW_UP_REQUIRED' ||
              meta.workflow_stage === 'CARE_PATHWAY_SELECTION' ||
              meta.workflow_stage === 'WAITING_FOR_PATIENT_PREFERENCE'
            ) {
              setActiveDoctors([])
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
        if (!receivedMetadata) {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId ? { ...m, streaming: false } : m
            )
          )
        }
      } catch (err) {
        const isAbort =
          controller.signal.aborted ||
          (err instanceof DOMException && err.name === 'AbortError')
        if (isAbort) {
          setGenerationStatus('STOPPED')
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? { ...m, streaming: false, stopped: true }
                : m
            )
          )
        } else {
          setGenerationStatus('FAILED')
          const errorText =
            err instanceof Error
              ? err.message
              : 'Unable to reach our care reception desk right now. Please try again.'
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? {
                    ...m,
                    streaming: false,
                    error: errorText,
                    failedPrompt: trimmed,
                  }
                : m
            )
          )
        }
      } finally {
        setStageLabel(null)
        setSending(false)
        inFlightRef.current = false
        abortControllerRef.current = null
        activeGenIdRef.current = null
      }
    },
    [sessionId, activeDoctors.length]
  )

  const retryMessage = useCallback(
    (failedMsgId: string, prompt: string) => {
      if (inFlightRef.current) return
      setMessages((prev) => prev.filter((m) => m.id !== failedMsgId))
      void sendMessage(prompt)
    },
    [sendMessage]
  )

  const startNewSession = useCallback(() => {
    if (inFlightRef.current) {
      stopGeneration()
    }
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
    setGenerationStatus('IDLE')
    setRecovering(false)
  }, [stopGeneration])

  const appendConfirmedAppointment = useCallback((appt: Appointment) => {
    setLatestAppointment(appt)
    setMessages((prev) => [
      ...prev,
      {
        id: `conf-${Date.now()}`,
        role: 'assistant',
        timestamp: formatTimeNow(),
        content: `Your appointment with **${appt.doctor_name}** has been confirmed.`,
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
    generationStatus,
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
    stopGeneration,
    retryMessage,
    startNewSession,
    appendConfirmedAppointment,
  }
}
