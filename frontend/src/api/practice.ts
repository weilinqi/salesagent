/**
 * Practice API Client
 */
import axios from 'axios'

import type { DealProgress } from '../components/business/practice/DealProgressPanel'

const API_BASE = '/api/v1'

export interface Scenario {
  id: string
  name: string
  description: string
  type: string
  category: string
  sub_category: string
  default_role_config: object
  is_builtin: boolean
  status: string
  created_at: string
  updated_at: string
}

export interface RoleConfig {
  position_level: string
  personality: string
  decision_style: string
  voice: string  // TTS voice_id for AI customer
}

export interface SessionCreateResponse {
  session_id: string
  websocket_url: string
  first_message: string
}

export interface CustomerContext {
  training_mode?: 'full' | 'rejection' | 'price_objection' | 'follow_up'
  follow_up?: boolean
  preparation_background?: import('../components/business/practice/CustomerPreparation').Background
  preparation?: import('../components/business/practice/CustomerPreparation').PreparationProfile
  preparation_pdf?: { filename: string; created_at: string }
  industry: string
  scale: string
  pain_points: string[]
}

export interface InvestigationContext {
  name?: string
  title?: string
  company?: string
  background?: string
  potential_pains?: string[]
}

export interface PracticeSessionContext {
  preparedTopics?: PreparedTopic[]
  customerContext?: CustomerContext
  investigationResult?: InvestigationContext
  userContext?: Record<string, unknown>
}

export interface PracticeSessionDetail {
  id: string
  scenario_id: string
  scenario?: Scenario | null
  status: 'preparing' | 'active' | 'completed'
  current_phase: 'opening' | 'discovery' | 'needs' | 'proposal' | 'closing' | null
  role_config: RoleConfig
  customer_context?: CustomerContext | null
  investigation_result?: InvestigationContext | null
  user_context?: Record<string, unknown> | null
  persona?: import('../stores/practiceStore').CustomerPersona | null
}

export interface PracticeMessage {
  id: string
  role: 'user' | 'ai' | 'assistant' | 'system'
  content: string
  audio_url?: string | null
  created_at: string
}

// Session list types
export interface SessionListItem {
  id: string
  scenario_id: string
  scenario_name: string | null
  scenario_type: string | null
  user_id: string | null
  role_config: RoleConfig
  status: 'preparing' | 'active' | 'completed'
  current_phase: string | null
  score: number | null
  message_count: number
  duration_minutes: number
  created_at: string
  ended_at: string | null
}

export interface SessionListResponse {
  data: SessionListItem[]
  total: number
  page: number
  page_size: number
}

// Dashboard stats types
export interface DashboardStats {
  total_sessions: number
  total_time_minutes: number
  total_time_seconds: number
  avg_score: number | null
  improvement_rate: number
  this_week_sessions: number
  this_week_time: number
  this_week_time_seconds: number
  this_week_score: number | null
  streak_days: number
}

// History stats types
export interface HistoryStats {
  sessions: number
  completed: number
  duration_minutes: number
  messages: number
  avg_score: number | null
}

export interface HistoryStatsResponse {
  last_30_days: HistoryStats
  last_90_days: HistoryStats
}

// Session summary types
export interface SessionSummary {
  method_turns?: import('./methods').ReviewTurn[]
  recommended_books?: string[]
  session_id: string
  overall_score: number
  situation_score: number
  problem_score: number
  implication_score: number
  need_payoff_score: number
  key_strengths: string[]
  areas_for_improvement: string[]
  next_practice_focus: string
}

// Phase summary types
export interface PhaseSummary {
  method_turns?: import('./methods').ReviewTurn[]
  recommended_books?: string[]
  phase: string
  phase_label: string
  overall_score: number
  situation_score: number
  problem_score: number
  implication_score: number
  need_payoff_score: number
  good_points: string[]
  improvements: string[]
  suggestions: string[]
}

export interface PracticeTopic {
  id: string
  code: string
  label: string
  stage: 'S' | 'P' | 'I' | 'N'
  priority: 'must' | 'should' | 'nice'
  question: string
  why: string
  answered: boolean
}
export type PreparedTopic = Omit<PracticeTopic, 'id' | 'answered'>

const api = {
  async prepareTopics(
    profile: NonNullable<CustomerContext['preparation']>,
    background: CustomerContext['preparation_background'],
    trainingMode: NonNullable<CustomerContext['training_mode']>,
    signal: AbortSignal,
  ): Promise<PreparedTopic[]> {
    const { data } = await axios.post(`${API_BASE}/practice/preparation/topics`, { profile, background: background || {}, training_mode: trainingMode }, { signal, timeout: 9500 })
    return data.topics
  },

  /**
   * 获取场景列表
   */
  async getScenarios(params?: {
    category?: string
    sub_category?: string
    type?: string
    is_builtin?: boolean
  }): Promise<{ data: Scenario[]; total: number }> {
    const response = await axios.get(`${API_BASE}/practice/scenarios`, { params })
    return response.data
  },

  /**
   * 获取单个场景
   */
  async getScenario(scenarioId: string): Promise<Scenario> {
    const response = await axios.get(`${API_BASE}/practice/scenarios/${scenarioId}`)
    return response.data
  },

  /**
   * 创建对练会话
   */
  async createSession(
    scenarioId: string,
    roleConfig: RoleConfig,
    customerContext?: CustomerContext,
    investigationResult?: InvestigationContext,
    userContext?: Record<string, unknown>,
    preparedTopics?: PreparedTopic[]
  ): Promise<SessionCreateResponse> {
    const response = await axios.post(`${API_BASE}/practice/sessions`, {
      scenario_id: scenarioId,
      role_config: roleConfig,
      customer_context: customerContext,
      prepared_topics: preparedTopics,
      investigation_result: investigationResult,
      user_context: userContext,
    })
    return response.data
  },

  async getSessionPreparationPdf(sessionId: string, signal?: AbortSignal): Promise<{ blob: Blob; filename: string }> {
    const response = await axios.get(`${API_BASE}/practice/sessions/${sessionId}/preparation/material.pdf`, {
      responseType: 'blob', signal,
    })
    return { blob: response.data, filename: '对话前销售资料.pdf' }
  },

  /**
   * 结束对练会话
   *
   * result 可选：won / trial / lost_explicit / lost_soft / incomplete。
   * 不传时由后端按最后的对练推进状态自动推断。
   */
  async endSession(sessionId: string, result?: string): Promise<void> {
    await axios.post(`${API_BASE}/practice/sessions/${sessionId}/end`, result ? { result } : {})
  },

  /**
   * 读取该会话已累计的练习秒数（重新进入时续上计时）
   */
  async getTimer(sessionId: string): Promise<number> {
    const response = await axios.get(`${API_BASE}/practice/sessions/${sessionId}/timer`)
    return Number(response.data?.seconds || 0)
  },

  /**
   * 上报对话页实际停留秒数（暂停不计）。后端取最大值，重复上报不会算重。
   */
  async reportTimer(sessionId: string, seconds: number, pausedSeconds = 0): Promise<void> {
    await axios.post(`${API_BASE}/practice/sessions/${sessionId}/timer`, {
      seconds,
      paused_seconds: pausedSeconds,
    })
  },

  /**
   * 读取对练推进状态（阶段/槽位/覆盖率/结单结果）
   */
  async getDealState(sessionId: string): Promise<DealProgress> {
    const response = await axios.get(`${API_BASE}/practice/sessions/${sessionId}/deal-state`)
    return response.data
  },

  /**
   * 里程碑：确认"试听/测评已完成"并提交结果，时间线随之推进
   */
  async completeMilestone(sessionId: string, milestoneId: string, outcome: string): Promise<DealProgress> {
    const response = await axios.post(
      `${API_BASE}/practice/sessions/${sessionId}/milestones/${milestoneId}/complete`,
      { outcome },
    )
    return response.data
  },

  /**
   * 里程碑：撤销完成状态（点错了改期重来）
   */
  async reopenMilestone(sessionId: string, milestoneId: string): Promise<DealProgress> {
    const response = await axios.post(
      `${API_BASE}/practice/sessions/${sessionId}/milestones/${milestoneId}/reopen`,
    )
    return response.data
  },

  /**
   * 获取会话总结报告
   */
  async getSessionSummary(sessionId: string): Promise<SessionSummary> {
    const response = await axios.get(`${API_BASE}/practice/sessions/${sessionId}/summary`)
    return response.data
  },

  /**
   * 下载会话报告 PDF（触发浏览器下载）
   */
  async downloadReportPdf(sessionId: string): Promise<void> {
    const response = await axios.get(
      `${API_BASE}/practice/sessions/${sessionId}/report/pdf`,
      { responseType: 'blob' }
    )
    const blob = new Blob([response.data], { type: 'application/pdf' })
    const url = window.URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `salesagent-report-${sessionId.slice(0, 8)}.pdf`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    window.URL.revokeObjectURL(url)
  },

  /**
   * 获取会话列表（分页）
   */
  async getSessions(params?: {
    page?: number
    page_size?: number
    status?: string
    scenario_type?: string
  }): Promise<SessionListResponse> {
    const response = await axios.get(`${API_BASE}/practice/sessions-list`, { params })
    return response.data
  },

  /**
   * 获取仪表盘统计
   */
  async getDashboardStats(): Promise<DashboardStats> {
    const response = await axios.get(`${API_BASE}/practice/dashboard/stats`)
    return response.data
  },

  /**
   * 获取历史统计
   */
  async getHistoryStats(): Promise<HistoryStatsResponse> {
    const response = await axios.get(`${API_BASE}/practice/history/stats`)
    return response.data
  },

  /**
   * 获取单个会话详情
   */
  async getSession(sessionId: string, signal?: AbortSignal): Promise<PracticeSessionDetail> {
    const response = await axios.get(`${API_BASE}/practice/sessions/${sessionId}`, { signal })
    return response.data
  },

  async getSessionMessages(sessionId: string, signal?: AbortSignal): Promise<PracticeMessage[]> {
    const response = await axios.get(`${API_BASE}/practice/sessions/${sessionId}/messages`, { signal })
    return response.data
  },

  /**
   * 读取/生成会话的话题卡（已生成则直接返回，不重复生成）
   */
  async loadTopics(sessionId: string): Promise<PracticeTopic[]> {
    const response = await axios.post(`${API_BASE}/practice/sessions/${sessionId}/topics/generate`)
    return response.data.topics || []
  },

  /**
   * 只读取话题卡（不触发生成）
   */
  async getTopics(sessionId: string): Promise<PracticeTopic[]> {
    const response = await axios.get(`${API_BASE}/practice/sessions/${sessionId}/topics`)
    return response.data.topics || []
  },

  /**
   * 手动勾选/取消话题卡
   */
  async setTopicAnswered(topicId: string, answered: boolean): Promise<PracticeTopic> {
    const response = await axios.patch(`${API_BASE}/practice/topics/${topicId}`, { answered })
    return response.data
  },

  /**
   * 获取阶段总结
   */
  async getPhaseSummary(sessionId: string, phase: string): Promise<PhaseSummary> {
    const response = await axios.post(`${API_BASE}/practice/sessions/${sessionId}/phases/${phase}/summary`)
    return response.data
  }
}

export default api
