export interface DoctorRecord {
  id?: number
  doctor_name: string
  speciality_name?: string
  issue_name?: string
}

export type GenerationStatus =
  | 'IDLE'
  | 'GENERATING'
  | 'CANCELLING'
  | 'STOPPED'
  | 'COMPLETED'
  | 'FAILED'

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  timestamp: string
  meta?: ChatResponse
  error?: string
  failedPrompt?: string
  stopped?: boolean
  streaming?: boolean
  confirmedAppointment?: Appointment
}

export interface ChatHistoryResponse {
  session_id: string
  messages: Array<{ role: 'user' | 'assistant'; content: string }>
  doctors: DoctorRecord[]
  guidance_steps: string[]
  speciality_or_issue: string | null
  care_type: 'Specialised' | 'General' | null
  emergency_flag: boolean
  selected_doctor: string | null
  selected_doctor_id?: string | number | null
  workflow_stage?: string
  response_type?: string
  pending_field?: string | null
  pending_question?: string | null
  appointment_draft_status?: string | null
  appointment_id: string | null
}

export interface ChatResponse {
  session_id: string
  reply: string
  emergency_flag: boolean
  emergency_category: string | null
  intent: string
  care_type: 'Specialised' | 'General' | null
  speciality_or_issue: string | null
  mcp_server_used: string | null
  doctors: DoctorRecord[]
  rejected_doctors: string[]
  guidance_steps: string[]
  selected_doctor: string | null
  selected_doctor_id?: string | number | null
  pending_field?: string | null
  pending_question?: string | null
  appointment_draft_status?: string | null
  booking_confirmed: boolean
  appointment_id: string | null
  fallback_triggered: boolean
  workflow_stage?: string
  response_type?: string
  care_pathway?: string | null
  conversational_intent?: string | null
  transition_reason?: string | null
  possible_specialties?: string[]
  unsupported_specialties?: string[]
  classification_confidence?: number | null
  confidence_band?: string | null
  generation_status?: string
  generation_id?: string | null
  agent_route: string
  llm_provider: string
  llm_model: string
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  estimated_cost_usd: number
  latency_ms: number
}

export interface LlmStatusInfo {
  configured: boolean
  mode?: string
  primary_provider?: string
  primary_model?: string
  fallback_provider?: string | null
  fallback_model?: string | null
}

export interface SystemStatus {
  hospital_name: string
  emergency_phone: string
  desk_phone: string
  llm?: LlmStatusInfo
  mcp_servers?: {
    specialist_sql: boolean
    general_excel: boolean
  }
}

export interface TimeSlot {
  time: string
  available: boolean
}

export interface Appointment {
  appointment_id: string
  patient_id: string
  patient_name: string
  doctor_name: string
  speciality_or_issue: string
  care_type: 'Specialised' | 'General'
  appointment_date: string
  appointment_time: string
  symptoms_summary: string
  status: 'Scheduled' | 'Completed' | 'Cancelled' | 'Rescheduled'
  created_at: string
  updated_at: string
}

export interface Patient {
  patient_id: string
  full_name: string
  age: number
  gender: string
  phone: string
  email: string
  blood_group: string | null
  emergency_contact: string | null
  created_at: string
}

export interface GuidanceItem {
  id: number
  speciality_name: string
  description: string
  steps: string[]
}

export interface AIUsageLog {
  log_id: string
  session_id: string
  patient_name: string | null
  llm_provider: string
  llm_model: string
  agent_route: string
  intent_classified: string
  speciality_or_issue: string | null
  mcp_server_used: string | null
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  estimated_cost_usd: number
  latency_ms: number
  emergency_flag: boolean
  created_at: string
}

export interface AdminAuditEntry {
  audit_id: string
  actor: string
  action: string
  entity_type: string
  entity_id: string
  details_json: string
  created_at: string
}

export interface AdminOverview {
  total_patients: number
  total_appointments: number
  scheduled_appointments: number
  completed_appointments: number
  cancelled_appointments: number
  total_ai_interactions: number
  total_ai_conversations: number
  total_prompt_tokens?: number
  total_completion_tokens?: number
  total_tokens_consumed: number
  estimated_spend_usd: number
  avg_tokens_per_conversation?: number
  avg_calls_per_conversation?: number
  cost_per_conversation_usd?: number
  cost_per_appointment_usd?: number
  avg_latency_ms: number
  emergency_triggers: number
  intent_distribution: Record<string, number>
  provider_distribution: Record<string, number>
  model_distribution?: Record<string, number>
  mcp_invocation_counts?: Record<string, number>
  llm_status: LlmStatusInfo
  mcp_specialist: {
    status: string
    total_specialists: number
    total_guidance?: number
  }
  mcp_general: {
    status: string
    total_general_physicians: number
    total_issues?: number
  }
}

export interface Paginated<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  breakdown?: Record<string, number>
  issues?: string[]
}
