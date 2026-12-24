/**
 * PracticeChatPage - Real-time practice chat page
 *
 * Features:
 * - WebSocket connection for real-time messaging
 * - Phase progress tracking
 * - AI customer persona display
 * - Message history
 * - Phase summary triggers
 *
 * Story: 1.2 语音对话与实时交互
 */
import { useEffect, useState, useCallback, useRef, useMemo } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import axios from 'axios'
import { usePracticeStore } from '../../stores/practiceStore'
import { useWebSocket, StreamMessage, KnowledgeRef } from '../../hooks/useWebSocket'
import { useAudioStream } from '../../hooks/useAudioStream'
import ChatContainer from '../../components/business/practice/ChatContainer'
import PhaseSummaryModal from '../../components/business/practice/PhaseSummaryModal'
import PracticeSidebar from '../../components/business/practice/PracticeSidebar'
import type { DealProgress } from '../../components/business/practice/DealProgressPanel'
import PracticeMaterialsPanel from '../../components/business/practice/PracticeMaterialsPanel'
import api, { RoleConfig, type PracticeTopic } from '../../api/practice'
import { loadSessionHistory } from '../../utils/sessionHistory'

interface MessageItem {
  id: string
  type: 'user' | 'ai' | 'system'
  content: string
  audioData?: string  // base64 encoded audio for replay
  isSending?: boolean
  timestamp: string
  knowledgeRefs?: KnowledgeRef[]
}

interface PhaseSummaryData {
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

interface SpinGuidanceData {
  reply_id?: string
  reply_content?: string
  phase: string
  focus: string
  parent_facts: string[]
  unknowns: string[]
  next_step: string
  reminder: string
  script: string
  references: Array<{ source: string; text: string }>
  not_found: boolean
  searched?: boolean
  search_error?: boolean
  isInitial?: boolean
  round_number?: number
  last_search_query?: string
  updated_at?: string
}

const INITIAL_SPIN_GUIDANCE: SpinGuidanceData = {
  phase: 'Situation',
  focus: '结合已有资料，确认对方最想解决的学习问题',
  parent_facts: [],
  unknowns: [],
  next_step: '结合已有资料，请对方举一个最近的例子。',
  reminder: '先听清情况和顾虑，再决定是否介绍课程；价格、效果和政策以知识库资料为准。',
  script: '最近哪一次学习经历让您特别想聊一聊？',
  references: [],
  not_found: false,
  searched: false,
  isInitial: true,
}

const INITIAL_PRICE_OBJECTION_GUIDANCE: SpinGuidanceData = {
  phase: 'Situation',
  focus: '先确认客户对价格的具体顾虑和真实差距',
  parent_facts: [],
  unknowns: [
    '客户觉得哪一部分价格高',
    '预算差距和可接受范围',
    '客户拿什么方案作比较',
    '客户最看重的价值或结果',
    '决策人和下一步条件',
  ],
  next_step: '先问清客户觉得哪部分贵、是否超出预算，不要立刻降价。',
  reminder: '不得编造报价、折扣或竞品价格；先确认顾虑再谈方案和价值。',
  script: '您觉得主要贵在哪一部分，是超出预算，还是和别的课程比觉得不值？',
  references: [],
  not_found: false,
  searched: false,
  isInitial: true,
}

function pendingReplyGuidance(replyId: string, replyContent: string): SpinGuidanceData {
  return {
    reply_id: replyId,
    reply_content: replyContent,
    phase: 'Situation',
    focus: '结合客户本轮回应整理下一步',
    parent_facts: [],
    unknowns: [],
    next_step: '正在根据客户刚才的回应生成建议',
    reminder: '',
    script: '',
    references: [],
    not_found: false,
    isInitial: false,
  }
}

async function blobToBase64(blob: Blob): Promise<string> {
  const bytes = new Uint8Array(await blob.arrayBuffer())
  let binary = ''
  for (let offset = 0; offset < bytes.length; offset += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000))
  }
  return btoa(binary)
}

const PracticeChatPage = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const {
    currentSession,
    selectedScenario,
    selectedRoleConfig,
    updateSessionPhase,
    updatePersona,
    resumeSession
  } = usePracticeStore()

  const [messages_, setMessages_] = useState<MessageItem[]>([])
  const [isSending, setIsSending] = useState(false)
  const [isSummaryModalOpen, setIsSummaryModalOpen] = useState(false)
  const [currentPhaseSummary, setCurrentPhaseSummary] = useState<PhaseSummaryData | null>(null)
  const [isSummaryLoading, setIsSummaryLoading] = useState(false)
  const [spinGuidance, setSpinGuidance] = useState<SpinGuidanceData | null>(null)
  const [spinGuidanceStatus, setSpinGuidanceStatus] = useState<'updating' | 'updated' | 'error' | null>(null)
  const [spinGuidanceError, setSpinGuidanceError] = useState<string | null>(null)
  const [spinGuidanceDurationMs, setSpinGuidanceDurationMs] = useState<number | null>(null)
  const [dealProgress, setDealProgress] = useState<DealProgress | null>(null)
  const [isEndingDeal, setIsEndingDeal] = useState(false)
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false)
  const [topics, setTopics] = useState<PracticeTopic[]>([])
  const [elapsedSeconds, setElapsedSeconds] = useState(0)
  const [timerPaused, setTimerPaused] = useState(false)
  const [pageVisible, setPageVisible] = useState(() => typeof document !== 'undefined' && document.visibilityState === 'visible')
  const elapsedRef = useRef(0)
  const lastReportedRef = useRef(0)
  const targetSessionId = searchParams.get('sessionId') || currentSession?.id || null
  const [loadedSessionId, setLoadedSessionId] = useState<string | null>(null)
  const [timerHydratedSessionId, setTimerHydratedSessionId] = useState<string | null>(null)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [historyRetry, setHistoryRetry] = useState(0)
  const sessionActive = currentSession?.status === 'active' && loadedSessionId === currentSession.id && !isEndingDeal

  useEffect(() => {
    elapsedRef.current = 0
    lastReportedRef.current = 0
    setElapsedSeconds(0)
    setTimerPaused(false)
    setTimerHydratedSessionId(null)
  }, [targetSessionId])

  useEffect(() => {
    elapsedRef.current = elapsedSeconds
  }, [elapsedSeconds])


  // Only count time spent on the active practice page while its tab is visible.
  useEffect(() => {
    if (!sessionActive || !pageVisible || timerPaused) return
    const timer = setInterval(() => setElapsedSeconds((value) => {
      elapsedRef.current = value + 1
      return value + 1
    }), 1000)
    return () => clearInterval(timer)
  }, [sessionActive, pageVisible, timerPaused])

  useEffect(() => {
    const sessionId = loadedSessionId
    if (!sessionId || timerHydratedSessionId !== sessionId) return
    try { sessionStorage.setItem(`practice-timer:${sessionId}`, String(elapsedSeconds)) } catch { /* Storage is optional. */ }
  }, [elapsedSeconds, loadedSessionId, timerHydratedSessionId])

  // 每 30 秒上报一次，避免切换页面或崩溃丢数据
  useEffect(() => {
    const sessionId = currentSession?.id
    if (!sessionId) return
    if (elapsedSeconds < 30 || elapsedSeconds - lastReportedRef.current < 30) return
    lastReportedRef.current = elapsedSeconds
    void api.reportTimer(sessionId, elapsedSeconds).catch(() => {})
  }, [elapsedSeconds, currentSession?.id])

  useEffect(() => {
    const sessionId = currentSession?.id
    if (sessionId && timerPaused && elapsedRef.current > 0) {
      void api.reportTimer(sessionId, elapsedRef.current).catch(() => {})
    }
  }, [timerPaused, currentSession?.id])

  // Switching tabs or leaving the browser pauses and flushes the current total.
  useEffect(() => {
    const sessionId = currentSession?.id
    if (!sessionId || typeof document === 'undefined' || typeof window === 'undefined') return
    const onVisibilityChange = () => {
      const visible = document.visibilityState === 'visible'
      setPageVisible(visible)
      if (!visible && elapsedRef.current > 0) void api.reportTimer(sessionId, elapsedRef.current).catch(() => {})
    }
    const onPageHide = () => {
      if (elapsedRef.current > 0) void api.reportTimer(sessionId, elapsedRef.current).catch(() => {})
    }
    document.addEventListener('visibilitychange', onVisibilityChange)
    window.addEventListener('pagehide', onPageHide)
    return () => {
      document.removeEventListener('visibilitychange', onVisibilityChange)
      window.removeEventListener('pagehide', onPageHide)
    }
  }, [currentSession?.id])

  // 离开页面时兜底上报
  useEffect(() => {
    const sessionId = currentSession?.id
    return () => {
      if (!sessionId) return
      if (elapsedRef.current > 0) void api.reportTimer(sessionId, elapsedRef.current).catch(() => {})
    }
  }, [currentSession?.id])

  const formatClock = (totalSeconds: number) => {
    const value = Math.max(0, Math.floor(totalSeconds))
    const hours = Math.floor(value / 3600)
    const minutes = Math.floor((value % 3600) / 60)
    const seconds = value % 60
    const mm = String(minutes).padStart(2, '0')
    const ss = String(seconds).padStart(2, '0')
    return hours > 0 ? `${hours}:${mm}:${ss}` : `${mm}:${ss}`
  }
  const preparation = currentSession?.customer_context?.preparation
  const role = currentSession?.persona?.title || preparation?.target || ''
  const student = /学生|学员|初中生|高中生|小学生/.test(role) && !/家长|爸|妈|父|母|监护/.test(role)
  const speaker = currentSession?.persona?.name || (student && preparation?.student_name) || preparation?.customer_name || ''
  // 进入会话后先把已累计的时长读回来，避免每次进来都从 00:00 重新开始
  useEffect(() => {
    const sessionId = loadedSessionId && currentSession?.id === loadedSessionId ? loadedSessionId : null
    if (!sessionId) return
    let cancelled = false
    let localSeconds = 0
    try { localSeconds = Number(sessionStorage.getItem(`practice-timer:${sessionId}`) || 0) } catch { /* Storage is optional. */ }
    let startedAt = 0
    try { startedAt = Number(sessionStorage.getItem(`practice-timer-started-at:${sessionId}`) || 0) } catch { /* Storage is optional. */ }
    const restore = (serverSeconds: number) => {
      if (cancelled) return
      const firstEntrySeconds = Number.isFinite(startedAt) && startedAt > 0
        ? Math.max(0, Math.floor((Date.now() - startedAt) / 1000)) : 0
      const restored = Math.max(0, serverSeconds, Number.isFinite(localSeconds) ? localSeconds : 0, firstEntrySeconds)
      setElapsedSeconds((current) => Math.max(current, restored))
      lastReportedRef.current = Math.max(lastReportedRef.current, serverSeconds)
      setTimerHydratedSessionId(sessionId)
      try { sessionStorage.removeItem(`practice-timer-started-at:${sessionId}`) } catch { /* Storage is optional. */ }
    }
    api.getTimer(sessionId)
      .then(restore)
      .catch(() => restore(0))
    return () => { cancelled = true }
  }, [loadedSessionId, currentSession?.id])


  // 话题卡：进入对练后异步加载/生成，不阻塞开练。
  // 必须等历史加载完成（loadedSessionId 对齐），否则会用过期会话发请求。
  useEffect(() => {
    const sessionId = loadedSessionId && currentSession?.id === loadedSessionId ? loadedSessionId : null
    if (!sessionId) return
    let cancelled = false
    const loader = currentSession?.status === 'completed'
      ? api.getTopics(sessionId)
      : api.loadTopics(sessionId)
    loader
      .then((list) => { if (!cancelled) setTopics(list) })
      .catch(() => { /* 生成失败不影响对练 */ })
    return () => { cancelled = true }
  }, [loadedSessionId, currentSession?.id, currentSession?.status])

  const handleToggleTopic = useCallback(async (topicId: string, answered: boolean) => {
    setTopics((prev) => prev.map((item) => (item.id === topicId ? { ...item, answered } : item)))
    try {
      await api.setTopicAnswered(topicId, answered)
    } catch {
      setTopics((prev) => prev.map((item) => (item.id === topicId ? { ...item, answered: !answered } : item)))
    }
  }, [])

  // Track current AI message ID for audio chunk accumulation
  const currentAIMessageIdRef = useRef<string | null>(null)
  const latestReplyIdRef = useRef<string | null>(null)

  // Audio streaming for TTS playback
  const audioStream = useAudioStream()

  const playMessageAudio = useCallback(async (audioData: string, messageId?: string) => {
    if (!audioData.startsWith('/api/v1/')) {
      audioStream.playStoredAudio(audioData, messageId)
      return
    }
    try {
      const { data } = await axios.get<Blob>(audioData, { responseType: 'blob' })
      audioStream.playStoredAudio(await blobToBase64(data), messageId)
    } catch (error) {
      console.error('Failed to load saved practice audio', error)
    }
  }, [audioStream.playStoredAudio])

  // First message comes from WebSocket (ai_message with empty audio_data,
// then ai_message_audio with the audio). No local fallback - backend
// always sends it.

  // 销售员自填的练习档案（从 practiceStore 传过来，banner 展示用）
  const userContext = (currentSession?.user_context || (selectedRoleConfig as any)?.__userContext) as
    | {
        sales_level?: string
        years_experience?: number
        practice_goals?: string[]
        difficulty?: string
        notes?: string
      }
    | undefined
  const practiceGoals = userContext?.practice_goals ?? []

  useEffect(() => {
    if (!targetSessionId) {
      navigate('/practice')
      return
    }
    const controller = new AbortController()
    setLoadedSessionId(null)
    setHistoryError(null)
    setMessages_([])
    setSpinGuidance(null)
    setSpinGuidanceStatus(null)
    setSpinGuidanceError(null)
    setSpinGuidanceDurationMs(null)
    setDealProgress(null)
    setTopics([])
    currentAIMessageIdRef.current = null
    latestReplyIdRef.current = null
    void loadSessionHistory(targetSessionId, controller.signal).then(({ session, messages }) => {
      if (controller.signal.aborted) return
      resumeSession(session)
      setMessages_(messages)
      latestReplyIdRef.current = [...messages].reverse().find(message => message.type === 'ai')?.id || null
      setLoadedSessionId(session.id)
      void api.getDealState(session.id).then((progress) => {
        if (!controller.signal.aborted) setDealProgress(current => current || progress)
      }).catch(() => { /* 历史会话可能还没有推进状态，忽略 */ })
    }).catch((error: unknown) => {
      if (controller.signal.aborted) return
      setHistoryError(axios.isAxiosError(error) && typeof error.response?.data?.detail === 'string'
        ? error.response.data.detail : '历史记录加载失败，请重试；不会创建新会话。')
    })
    return () => controller.abort()
  }, [targetSessionId, historyRetry, resumeSession, navigate])

  // Build WebSocket URL - 走 vite 代理（同页同源，自动跟随 vite.config.ts 的 target）
  // 这样切换后端端口只改一处；硬编码后端地址会绕过 Vite proxy
  const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const wsUrl = loadedSessionId === targetSessionId && currentSession?.status === 'active' && currentSession.id.length > 10
    ? `${wsProtocol}//${window.location.host}/ws/practice/${currentSession.id}`
    : null

  const handleMessage = useCallback((wsMessage: StreamMessage) => {
    if (wsMessage.type === 'spin_guidance_status') {
      const statusReplyId = wsMessage.data?.reply_id as string | undefined
      if (statusReplyId && statusReplyId !== latestReplyIdRef.current) return
      const status = wsMessage.data?.status
      if (status === 'updating' || status === 'updated' || status === 'error') {
        setSpinGuidanceStatus(status)
        if (status === 'updating') setSpinGuidanceDurationMs(null)
        const duration = wsMessage.data?.duration_ms
        if ((status === 'updated' || status === 'error') && typeof duration === 'number') {
          setSpinGuidanceDurationMs(duration)
        }
        const reason = wsMessage.data?.reason
        const httpStatus = wsMessage.data?.http_status
        setSpinGuidanceError(status === 'error'
          ? [typeof reason === 'string' ? reason : null,
            typeof httpStatus === 'number' ? `HTTP ${httpStatus}` : null]
            .filter(Boolean).join(' · ') || null
          : null)
      }
      return
    }
    if (wsMessage.type === 'spin_guidance' && wsMessage.data) {
      const received = wsMessage.data as unknown as SpinGuidanceData
      if (received.reply_id && received.reply_id !== latestReplyIdRef.current) return
      setSpinGuidance({
        ...received,
        reply_id: received.reply_id || latestReplyIdRef.current || undefined,
      })
      setSpinGuidanceError(null)
      return
    }
    if (wsMessage.type === 'deal_progress' && wsMessage.data) {
      setDealProgress(wsMessage.data as unknown as DealProgress)
      return
    }
    if (wsMessage.type === 'milestone_event' && wsMessage.data) {
      const notice = (wsMessage.data as { notice?: string }).notice
      if (notice) {
        setMessages_((previous) => [...previous, {
          id: `milestone-${Date.now()}`,
          type: 'system' as const,
          content: notice,
          timestamp: new Date().toISOString(),
        }])
      }
      return
    }
    // Handle different message types from WebSocket
    if (wsMessage.type === 'user_message') {
      // User's own message - already added locally
      return
    }

    // Backend confirms the user message and includes the ASR transcript
    // (so the local bubble can be updated with the canonical Chinese text).
    if (wsMessage.type === 'user_message_ack') {
      const targetId = wsMessage.id
      const asrText = (wsMessage.data?.asr_text as string)
        || (wsMessage as any).asr_text
        || ''
      console.log('[ACK] msg keys:', Object.keys(wsMessage), 'id:', wsMessage.id, 'data:', wsMessage.data, 'asr_text:', (wsMessage as any).asr_text)
      // Replace the bubble content whenever the backend gives us text.
      // - If ASR succeeds, the bubble gets the real transcript.
      // - If ASR fails, the backend sends a "没听清" notice
      //   so the user knows their message wasn't understood (instead of
      //   staring at "语音消息（4秒）" forever).
      // Don't replace user-typed text — only replace placeholder content.
      // Placeholders: "语音消息（X秒）" / "[语音消息（X秒）]" /
      //               "[系统：没听清...]" / "[系统：语音识别出错...]"
      const isPlaceholder = (content: string) =>
        !content ||
        content.startsWith('[语音消息') ||
        content.startsWith('语音消息（') ||
        content.startsWith('[系统：')
      if (targetId && asrText && asrText !== '[语音消息]') {
        setMessages_(prev => prev.map(m => {
          if (m.id !== targetId) {
            return m
          }
          // Only overwrite if the current content is still a placeholder
          // (don't clobber a transcript the user has since edited).
          if (!isPlaceholder(m.content)) {
            console.log('[ACK] skip msg (not placeholder):', m.content.slice(0, 30))
            return m
          }
          console.log('[ACK] updating bubble', m.id, '→', asrText.slice(0, 30))
          return { ...m, content: asrText }
        }))
      }
      return
    }

    if (wsMessage.type === 'ai_streaming_start') {
      // AI response starting - create new message with empty audioData
      const contentPrefix = wsMessage.content || wsMessage.data?.content_prefix as string || ''
      const newMsgId = wsMessage.id || `msg-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`
      currentAIMessageIdRef.current = newMsgId
      latestReplyIdRef.current = newMsgId
      setSpinGuidance(pendingReplyGuidance(newMsgId, contentPrefix))
      setSpinGuidanceStatus('updating')
      setSpinGuidanceError(null)
      setSpinGuidanceDurationMs(null)
      const newMessage: MessageItem = {
        id: newMsgId,
        type: 'ai',
        content: contentPrefix,
        audioData: '', // Start with empty audio
        timestamp: wsMessage.timestamp || new Date().toISOString()
      }
      setMessages_(prev => prev.some(m => m.id === newMsgId) ? prev : [...prev, newMessage])
      return
    }

    if (wsMessage.type === 'ai_message' || wsMessage.type === 'ai_streaming_end') {
      // Final AI message with audio from backend
      const content = wsMessage.content || wsMessage.data?.content as string || ''
      const audioData = wsMessage.audio_data || ''
      // Backend can attach a freshly-generated persona on the first ai_message
      const persona = (wsMessage as any).persona
      if (persona && persona.name) {
        updatePersona(persona)
      }
      if (content) {
        const newMsgId = wsMessage.id || (wsMessage.type === 'ai_streaming_end' ? currentAIMessageIdRef.current : null) || `msg-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`
        currentAIMessageIdRef.current = newMsgId
        latestReplyIdRef.current = newMsgId
        if (wsMessage.data?.guidance_expected !== false) {
          setSpinGuidance(pendingReplyGuidance(newMsgId, content))
          setSpinGuidanceStatus('updating')
          setSpinGuidanceError(null)
          setSpinGuidanceDurationMs(null)
        } else {
          setSpinGuidance(null)
          setSpinGuidanceStatus(null)
        }
        // Pull knowledge_refs from the message (RAG context) so the chat UI
        // can show "参考资料 (N)" footer under the AI bubble.
        const knowledgeRefs = Array.isArray(wsMessage.knowledge_refs) ? wsMessage.knowledge_refs : []
        // Upsert: if a message with this id already exists (e.g. placeholder → LLM text),
        // update it; otherwise append.
        setMessages_(prev => {
          const existingIdx = prev.findIndex(m => m.id === newMsgId)
          if (existingIdx >= 0) {
            const updated = [...prev]
            updated[existingIdx] = {
              ...updated[existingIdx],
              content,
              audioData: audioData || updated[existingIdx].audioData,
              knowledgeRefs: knowledgeRefs.length > 0 ? knowledgeRefs : updated[existingIdx].knowledgeRefs,
              timestamp: wsMessage.timestamp || updated[existingIdx].timestamp
            }
            return updated
          }
          return [...prev, {
            id: newMsgId,
            type: 'ai' as const,
            content,
            audioData,
            knowledgeRefs: knowledgeRefs.length > 0 ? knowledgeRefs : undefined,
            timestamp: wsMessage.timestamp || new Date().toISOString()
          }]
        })

        // Play audio if available (only on first appearance, not on upsert)
        if (audioData && audioData.length > 0) {
          audioStream.autoPlayStoredAudio(audioData, newMsgId)
        }
      }
      return
    }

    // Audio update for an existing message (e.g. first message after TTS finishes)
    if (wsMessage.type === 'ai_message_audio') {
      const targetId = wsMessage.id
      const audioData = wsMessage.audio_data || ''
      if (targetId && audioData) {
        setMessages_(prev => prev.map(m =>
          m.id === targetId ? { ...m, audioData } : m
        ))
        // Play it once
        audioStream.autoPlayStoredAudio(audioData, targetId)
      }
      return
    } else if (wsMessage.type === 'ai_streaming_update') {
      const contentPrefix = wsMessage.content || wsMessage.data?.content_prefix as string || ''
      if (contentPrefix) {
        const targetId = wsMessage.id || currentAIMessageIdRef.current || `msg-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`
        currentAIMessageIdRef.current = targetId
        latestReplyIdRef.current = targetId
        setSpinGuidance(previous => previous?.reply_id === targetId
          ? { ...previous, reply_content: contentPrefix }
          : pendingReplyGuidance(targetId, contentPrefix))
        setSpinGuidanceStatus('updating')
        setMessages_(prev => {
          if (prev.some(m => m.id === targetId)) {
            return prev.map(m => m.id === targetId ? { ...m, content: contentPrefix } : m)
          }
          return [...prev, {
            id: targetId,
            type: 'ai' as const,
            content: contentPrefix,
            timestamp: wsMessage.timestamp || new Date().toISOString()
          }]
        })
      }
    }

    // phase_complete 消息不再处理：硬性阶段切换已废弃
    // （A1 改动：让对话按真实节奏走，AI 客户按自己判断回应）

    // Handle backchannel (listening acknowledgment)
    if (wsMessage.type === 'backchannel') {
      console.log('[Backchannel]', wsMessage.content)
    }
  }, [updateSessionPhase, updatePersona])

  const handleConnected = useCallback(() => {
    console.log('WebSocket connected')
  }, [])

  const handleDisconnected = useCallback(() => {
    console.log('WebSocket disconnected')
  }, [])

  const { isConnected, isConnecting, connectionError, reconnect, sendMessage: wsSendMessage, sendStopPlayback } = useWebSocket({
    url: wsUrl,
    onMessage: handleMessage,
    onConnected: handleConnected,
    onDisconnected: handleDisconnected
  })

  const handleEndDeal = useCallback(async () => {
    const sessionId = currentSession?.id
    if (!sessionId || isEndingDeal || currentSession?.status === 'completed') return
    if (!window.confirm('结束本场对练并查看复盘？')) return
    setIsEndingDeal(true)
    try {
      await api.reportTimer(sessionId, elapsedRef.current).catch(() => {})
      await api.endSession(sessionId, dealProgress?.closing?.result || undefined)
      navigate(`/practice/review?sessionId=${sessionId}`)
    } catch (error) {
      console.error('结束对练失败', error)
      window.alert('结束对练失败，请稍后重试。')
      setIsEndingDeal(false)
    }
  }, [currentSession?.id, currentSession?.status, dealProgress?.closing?.result, isEndingDeal, navigate])

  const handleSendMessage = useCallback((content: string, audioData?: string) => {
    // Add user message to local state
    const userMsg: MessageItem = {
      id: `msg-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`,
      type: 'user',
      content,
      audioData: audioData || undefined,
      isSending: true,
      timestamp: new Date().toISOString()
    }
    setMessages_(prev => [...prev, userMsg])

    setIsSending(true)

    // Send via WebSocket (include id so the ASR ack can be matched back)
    wsSendMessage(content, audioData, userMsg.id, 'audio/webm')

    // Update message status to show sending
    setMessages_(prev => prev.map(m =>
      m.id === userMsg.id ? { ...m, isSending: false } : m
    ))
    setIsSending(false)
  }, [wsSendMessage])

  // OR-1: Handle stop playback (interrupt AI speech and notify server)
  const handleStopPlayback = useCallback(() => {
    audioStream.stop()
    sendStopPlayback()  // Notify server to stop TTS
  }, [audioStream, sendStopPlayback])

  // Get role configuration labels
  const getRoleLabel = (config: RoleConfig | null, key: keyof RoleConfig) => {
    if (!config?.[key]) return ''
    const labels: Record<string, Record<string, string>> = {
      position_level: { junior: '初级客户经理', middle: '中级采购经理', senior: '高级总监' },
      personality: { rational: '理性型', emotional: '感性型', hesitant: '犹豫型', decisive: '果断型' },
      decision_style: { price_oriented: '价格导向', value_oriented: '价值导向', relationship_oriented: '关系导向', risk_averse: '风险规避' }
    }
    return labels[key]?.[config[key] as string] || config[key] as string
  }

  // Handle phase summary request
  const handleGetPhaseSummary = useCallback(async () => {
    if (!currentSession?.id || !currentSession?.current_phase) return

    setIsSummaryModalOpen(true)
    setIsSummaryLoading(true)
    setCurrentPhaseSummary(null)

    try {
      // Call the actual API
      const response = await api.getPhaseSummary(currentSession.id, currentSession.current_phase)
      setCurrentPhaseSummary(response)
      const summaryIssue = response.suggestions?.[0] || response.improvements?.[0]
      if (summaryIssue) {
        setSpinGuidance(previous => previous
          ? { ...previous, reminder: `本阶段提醒：${summaryIssue.slice(0, 96)}` }
          : previous)
      }
    } catch (error) {
      console.error('Failed to get phase summary:', error)
      // Fallback to minimal demo data on error
      setCurrentPhaseSummary({
        phase: currentSession.current_phase,
        phase_label: ['开场破冰', '需求挖掘', '方案呈现', '促成成交', '复盘总结'][
          ['opening', 'discovery', 'needs', 'proposal', 'closing'].indexOf(currentSession.current_phase)
        ] || currentSession.current_phase,
        overall_score: 0,
        situation_score: 0,
        problem_score: 0,
        implication_score: 0,
        need_payoff_score: 0,
        good_points: ['数据加载失败，请重试'],
        improvements: ['后端API调用失败'],
        suggestions: ['请检查后端服务是否正常运行']
      })
    } finally {
      setIsSummaryLoading(false)
    }
  }, [currentSession])

  const handleCompleteMilestone = useCallback(async (milestoneId: string, outcome: string) => {
    const sessionId = currentSession?.id
    if (!sessionId) return
    try {
      setDealProgress(await api.completeMilestone(sessionId, milestoneId, outcome))
    } catch (error) {
      console.error('里程碑提交失败', error)
    }
  }, [currentSession?.id])

  const handleReopenMilestone = useCallback(async (milestoneId: string) => {
    const sessionId = currentSession?.id
    if (!sessionId) return
    try {
      setDealProgress(await api.reopenMilestone(sessionId, milestoneId))
    } catch (error) {
      console.error('撤销里程碑失败', error)
    }
  }, [currentSession?.id])

  // 待办事件卡：家长已答应试听/测评，等学员确认结果
  const pendingMilestoneEvent = useMemo(() => {
    const event = dealProgress?.pending_event
    if (!event) return null
    return {
      title: event.title,
      description: event.description,
      actions: event.outcomes.map((outcome) => ({
        label: outcome.label,
        onClick: () => void handleCompleteMilestone(event.id, outcome.value),
      })),
    }
  }, [dealProgress?.pending_event, handleCompleteMilestone])

  // 改期：已完成的里程碑可以撤销，回到"未完成"
  const milestoneUndo = useMemo(() => {
    const completed = Object.entries(dealProgress?.milestones || {})
      .find(([, value]) => value.status === 'completed')
    if (!completed) return null
    const labels: Record<string, string> = { trial: '试听', assessment: '班型测评' }
    const [id] = completed
    return {
      label: `撤销「${labels[id] || id}」完成状态`,
      onClick: () => void handleReopenMilestone(id),
    }
  }, [dealProgress?.milestones, handleReopenMilestone])

  if (historyError) return (
    <div role="alert" className="p-8 text-center space-y-4">
      <p>{historyError}</p>
      <button onClick={() => setHistoryRetry(value => value + 1)} className="text-primary underline">重新加载历史记录</button>
      <button onClick={() => navigate('/history')} className="ml-4 text-primary underline">返回历史记录</button>
    </div>
  )
  if (loadedSessionId !== targetSessionId || !targetSessionId) return (
    <div role="status" className="p-8 text-center text-gray-500">正在恢复上次对话和设置…</div>
  )

  return (
    <div className="flex flex-col h-screen bg-gray-50">
      {/* Header */}
      <header className="bg-white shadow-sm px-4 py-3 flex items-center justify-between">
        <div className="flex items-center gap-4">
          <button
            onClick={() => navigate('/practice')}
            className="p-2 hover:bg-gray-100 rounded-lg"
          >
            <svg className="w-5 h-5 text-gray-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
            </svg>
          </button>
          <div>
            <h1 className="font-semibold text-gray-900">{preparation?.product || selectedScenario?.name || '对练中'}</h1>
            <p className="text-xs text-gray-500">
              {currentSession?.status === 'completed' ? '历史对话 · 已结束' : isConnected ? (
                <span className="flex items-center gap-1">
                  <span className="w-2 h-2 bg-success rounded-full" />
                  已连接
                </span>
              ) : (
                <span className="flex items-center gap-1">
                  <span className="w-2 h-2 bg-yellow-500 rounded-full animate-pulse" />
                  {isConnecting ? '连接中…' : '连接未建立'}
                </span>
              )}
            </p>
          </div>
        </div>

        {/* AI Customer Persona - shows concrete character (persona) when available */}
        {currentSession?.persona ? (
          <div className="flex items-center gap-3 px-4 py-2 bg-gray-50 rounded-lg max-w-md">
            <div className="w-10 h-10 bg-secondary/10 rounded-full flex items-center justify-center flex-shrink-0">
              <svg className="w-5 h-5 text-secondary" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
              </svg>
            </div>
            <div className="text-sm min-w-0 flex-1">
              <p className="font-medium text-gray-900 truncate">
                {currentSession.persona.name} · {currentSession.persona.title}
              </p>
              <p className="text-gray-500 truncate">
                {currentSession.persona.company}
                {currentSession.persona.industry && ` · ${currentSession.persona.industry}`}
              </p>
            </div>
          </div>
        ) : selectedRoleConfig ? (
          <div className="flex items-center gap-3 px-4 py-2 bg-gray-50 rounded-lg">
            <div className="w-10 h-10 bg-secondary/10 rounded-full flex items-center justify-center">
              <svg className="w-5 h-5 text-secondary" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
              </svg>
            </div>
            <div className="text-sm">
              <p className="font-medium text-gray-900">
                {speaker || '正在准备模拟角色…'}
              </p>
              <p className="text-gray-500">
                {currentSession?.customer_context?.preparation?.target || getRoleLabel(selectedRoleConfig, 'position_level')} · {getRoleLabel(selectedRoleConfig, 'personality')}
              </p>
            </div>
          </div>
        ) : null}
      </header>

      {/* 自由对话指示条（替代旧的硬性 5 阶段 SPIN 进度条） */}
      <div className="bg-white border-b border-gray-200 px-4 py-2">
        <div className="flex items-center gap-2 text-sm text-gray-600">
          <span className="inline-flex items-center gap-1 px-2 py-0.5 bg-green-50 text-green-700 rounded">
            <span className="w-1.5 h-1.5 bg-green-500 rounded-full animate-pulse"></span>
            {currentSession?.training_mode === 'rejection' ? '拒绝挽回' : currentSession?.training_mode === 'price_objection' ? '价格异议处理' : currentSession?.training_mode === 'follow_up' ? '回访与跟进' : '完整销售对练'}
          </span>
          {currentSession?.persona?.name && (
            <span className="text-gray-500">
              · 正在和【{currentSession.persona.name}】聊天
            </span>
          )}
          {/* 销售员自填的练习档案徽章 */}
          {userContext && (
            <span className="text-gray-500 truncate">
              {practiceGoals.length > 0 &&
                `· 重点练: ${practiceGoals.join('/')}`}
              {userContext.difficulty && ` · 难度: ${userContext.difficulty}`}
            </span>
          )}
        </div>
      </div>

      {/* Chat Area with SPIN Stage Hint */}
      <div className="flex-1 overflow-hidden flex">
        <div className="flex-1">
          <ChatContainer
            messages={messages_}
            customerLabel={[speaker, role].filter(Boolean).join(' · ') || 'AI客户'}
            onSendMessage={handleSendMessage}
            onStopPlayback={handleStopPlayback}
            onPlayAudio={playMessageAudio}
            isDisabled={currentSession?.status === 'completed' || isEndingDeal}
            isSending={isSending}
            isConnected={isConnected}
            connectionError={connectionError}
            onReconnect={reconnect}
            isPlayingAudio={audioStream.isPlaying}
            isPausedAudio={audioStream.isPaused}
            activeAudioMessageId={audioStream.activeMessageId}
            onPauseAudio={audioStream.pause}
            onResumeAudio={audioStream.resume}
          />
        </div>
        {/* 右侧栏：三段式（焦点卡 / 进度行 / 折叠区），可收起 */}
        <PracticeSidebar
          key={currentSession?.id}
          deal={dealProgress}
          mode={currentSession?.training_mode}
          lastSeller={[...messages_].reverse().find(message => message.type === 'user')?.content}
          lastCustomer={[...messages_].reverse().find(message => message.type === 'ai')?.content}
          preparation={currentSession?.customer_context?.preparation}
          guidance={spinGuidance || (currentSession?.training_mode === 'price_objection' ? INITIAL_PRICE_OBJECTION_GUIDANCE : INITIAL_SPIN_GUIDANCE)}
          materials={(
            <PracticeMaterialsPanel
              sessionId={currentSession?.id}
              profile={currentSession?.customer_context?.preparation}
              references={spinGuidance?.references || []}
              searched={spinGuidance?.searched}
              notFound={spinGuidance?.not_found}
              searchError={spinGuidance?.search_error}
              searchQuery={spinGuidance?.last_search_query}
              updatedAt={spinGuidance?.updated_at}
            />
          )}
          status={spinGuidanceStatus}
          statusError={spinGuidanceError}
          statusDurationMs={spinGuidanceDurationMs}
          pendingEvent={pendingMilestoneEvent}
          undoAction={milestoneUndo}
          topics={topics}
          onToggleTopic={sessionActive ? handleToggleTopic : undefined}
          collapsed={isSidebarCollapsed}
          onToggleCollapse={() => setIsSidebarCollapsed((value) => !value)}
        />
      </div>

      {/* 底部工具条：结束类操作都放这里 */}
      <div className="bg-white border-t border-gray-200 px-4 py-3 flex justify-between items-center">
        <div className="flex items-center gap-3 text-sm text-gray-500">
          <span>{sessionActive ? '对练进行中' : '历史对话 · 已结束'}</span>
          {sessionActive && (
            <span className="flex items-center gap-2">
              <span className="font-mono tabular-nums text-gray-700">{formatClock(elapsedSeconds)}</span>
              <button
                type="button"
                onClick={() => setTimerPaused((value) => !value)}
                title={timerPaused ? '继续计时' : '暂停计时，暂停期间不计入练习时长'}
                className="rounded-md border border-gray-300 px-2 py-0.5 text-xs text-gray-600 transition-colors hover:bg-gray-50"
              >
                {timerPaused ? '▶ 继续' : '⏸ 暂停'}
              </button>
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={handleEndDeal}
            disabled={currentSession?.status === 'completed' || isEndingDeal || isSending}
            className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
          >
            {isEndingDeal ? '正在生成复盘…' : '结束对练并查看复盘'}
          </button>
          <button
            onClick={handleGetPhaseSummary}
            disabled={currentSession?.status === 'completed'}
            className="px-4 py-2 bg-secondary text-white rounded-lg hover:bg-secondary/90 disabled:opacity-50 disabled:cursor-not-allowed text-sm font-medium transition-all"
          >
            生成阶段总结
          </button>
        </div>
      </div>

      {/* Phase Summary Modal */}
      <PhaseSummaryModal
        isOpen={isSummaryModalOpen}
        onClose={() => setIsSummaryModalOpen(false)}
        summary={currentPhaseSummary}
        isLoading={isSummaryLoading}
        sessionId={currentSession?.id}
      />
    </div>
  )
}

export default PracticeChatPage
