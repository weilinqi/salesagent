/**
 * PracticePage - 场景选择与配置页面
 *
 * Flow:
 * 1. 场景选择 -> 2. 介绍推销对象 -> 3. 开始对练
 *
 * Story: 1.1 场景选择与配置
 */
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { usePracticeStore } from '../../stores/practiceStore'
import { useAuth } from '../../contexts/AuthContext'
import { RoleConfig, PracticeSessionContext, PreparedTopic } from '../../api/practice'
import customerTableApi, { type RowDetails } from '../../api/customerTables'
import type { CustomerRowRef } from '../../components/business/practice/CustomerPicker'

import VoiceSelector, { VOICE_OPTIONS } from '../../components/business/practice/VoiceSelector'
import { defaultVoiceForProfile } from '../../components/business/practice/defaultVoice'
import CustomerPreparation, { PreparationProfile, Background, restoreProfile } from '../../components/business/practice/CustomerPreparation'

type Step = 'select' | 'configure'
type PracticeProfileHistoryEntry = {
  id: string
  createdAt: string
  trainingMode: 'full' | 'rejection' | 'price_objection' | 'follow_up'
  profile: PreparationProfile
}

const PROFILE_HISTORY_LIMIT = 20

function historyName({ profile }: PracticeProfileHistoryEntry) {
  return profile.customer_name || profile.student_name || profile.organization || profile.target || profile.product || '未命名对象'
}

function limitProfileHistory(entries: PracticeProfileHistoryEntry[]) {
  const counts: Partial<Record<PracticeProfileHistoryEntry['trainingMode'], number>> = {}
  const seen = new Set<string>()
  return entries.filter(entry => {
    const identity = JSON.stringify([entry.trainingMode, restoreProfile(entry.profile)])
    if (seen.has(identity)) return false
    seen.add(identity)
    const count = counts[entry.trainingMode] || 0
    if (count >= PROFILE_HISTORY_LIMIT) return false
    counts[entry.trainingMode] = count + 1
    return true
  })
}

function profileHistoryKey(userId?: string) {
  return `sales-agent-practice-profile-history:${userId || 'anonymous'}`
}

function readProfileHistory(userId?: string): PracticeProfileHistoryEntry[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(profileHistoryKey(userId)) || '[]')
    if (!Array.isArray(value)) return []
    return limitProfileHistory(value.filter((entry): entry is PracticeProfileHistoryEntry =>
      entry && typeof entry === 'object' && !entry.customerRow &&
      typeof entry.id === 'string' && typeof entry.createdAt === 'string' && !Number.isNaN(Date.parse(entry.createdAt)) &&
      (entry.trainingMode === 'full' || entry.trainingMode === 'rejection' || entry.trainingMode === 'price_objection' || entry.trainingMode === 'follow_up') &&
      entry.profile && typeof entry.profile === 'object' &&
      ['industry', 'product', 'target', 'organization', 'needs', 'preferences', 'goal']
        .every(key => typeof entry.profile[key as keyof PreparationProfile] === 'string')
    ))
  } catch {
    return []
  }
}

function saveProfileHistory(userId: string | undefined, profile: PreparationProfile, trainingMode: PracticeProfileHistoryEntry['trainingMode']) {
  const entry: PracticeProfileHistoryEntry = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    createdAt: new Date().toISOString(),
    trainingMode,
    profile,
  }
  const history = limitProfileHistory([entry, ...readProfileHistory(userId)])
  try {
    localStorage.setItem(profileHistoryKey(userId), JSON.stringify(history))
  } catch {
    // Saving history is optional; it must not block a practice session.
  }
  return history
}

const PracticePage = () => {
  const navigate = useNavigate()
  const location = useLocation()
  const routeState = location.state as (PracticeSessionContext & { showModuleSelection?: boolean; selectionReturn?: { trainingMode: 'full' | 'rejection' | 'price_objection' | 'follow_up'; draft?: Partial<PreparationProfile> } }) | null
  const showModuleSelection = routeState?.showModuleSelection === true
  const previous = showModuleSelection ? null : routeState
  const autoSelectedEntry = useRef<string | null>(null)
  const initialProfile: Partial<PreparationProfile> = {
    ...(previous?.customerContext?.preparation || {}),
    scale: previous?.customerContext?.scale || previous?.customerContext?.preparation?.scale || '',
    industry: previous?.customerContext?.industry || previous?.customerContext?.preparation?.industry || '',
    target: previous?.customerContext?.preparation?.target || previous?.investigationResult?.title || '',
    organization: previous?.investigationResult?.company || previous?.customerContext?.preparation?.organization || '',
    needs: previous?.customerContext?.pain_points?.join('；') || previous?.customerContext?.preparation?.needs || '',
    ...(previous?.selectionReturn?.draft || {}),
  }
  const followUpRow = previous?.userContext?.follow_up_source as CustomerRowRef | undefined
  const entryRow = followUpRow || (previous?.userContext?.customer_table_source as CustomerRowRef | undefined)
  const initialRow = previous?.customerContext?.preparation ? entryRow : undefined
  const [rowDetails, setRowDetails] = useState<RowDetails>()
  const [customerRow, setCustomerRow] = useState<CustomerRowRef | undefined>(initialRow)
  const [draftOrigin, setDraftOrigin] = useState<'table' | 'manual' | 'history'>(initialRow ? 'table' : 'manual')
  const draftBeforeTable = useRef<{ profile: Partial<PreparationProfile>; origin: 'manual' | 'history' } | null>(null)

  const loadRequest = useRef<AbortController | null>(null)
  const isFollowUp = previous?.customerContext?.training_mode === 'follow_up' || Boolean(previous?.customerContext?.follow_up || previous?.userContext?.follow_up || followUpRow?.rowId)
  const { user } = useAuth()
  const {
    scenarios,
    selectedRoleConfig,
    isLoadingScenarios,
    scenarioError,
    fetchScenarios,
    selectScenario,
    setRoleConfig,
    startSession,
    resetSession
  } = usePracticeStore()

  const [trainingMode, setTrainingMode] = useState<'full' | 'rejection' | 'price_objection' | 'follow_up'>(isFollowUp ? 'follow_up' : previous?.selectionReturn?.trainingMode || 'full')
  const [draft, setDraft] = useState<Partial<PreparationProfile>>(initialProfile)
  const [profileHistory, setProfileHistory] = useState<PracticeProfileHistoryEntry[]>([])
  const restoredHistory = useRef<PreparationProfile | null>(null)
  const [showProfileHistory, setShowProfileHistory] = useState(false)
  const [showVoiceSelector, setShowVoiceSelector] = useState(false)
  const [preparationRevision, setPreparationRevision] = useState(0)
  const [loadingRow, setLoadingRow] = useState(false)
  const effectiveVoice = selectedRoleConfig?.voice || defaultVoiceForProfile(draft)
  const moduleTitle = trainingMode === 'follow_up' ? '回访与跟进' : trainingMode === 'rejection' ? '拒绝挽回' : trainingMode === 'price_objection' ? '价格异议处理' : '完整销售对练'
  const moduleProfileHistory = profileHistory.filter(entry => entry.trainingMode === trainingMode)
  const [currentStep, setCurrentStep] = useState<Step>('select')
  const [isStarting, setIsStarting] = useState(false)
  const [startError, setStartError] = useState<string | null>(null)

  function deleteHistory(entry: PracticeProfileHistoryEntry) {
    if (!window.confirm(`确定删除「${historyName(entry)}」的这条历史填写吗？`)) return
    try {
      const key = profileHistoryKey(user?.id)
      const stored: unknown = JSON.parse(localStorage.getItem(key) || '[]')
      if (!Array.isArray(stored)) throw new Error('Invalid history')
      const remaining = stored.filter(item => item?.id !== entry.id || item?.trainingMode !== trainingMode)
      localStorage.setItem(key, JSON.stringify(remaining))
      setProfileHistory(readProfileHistory(user?.id))
      setStartError(null)
    } catch {
      setStartError('删除历史填写失败，请重试。')
    }
  }

  useEffect(() => {
    fetchScenarios()
  }, [fetchScenarios])

  useEffect(() => {
    setProfileHistory(readProfileHistory(user?.id))
    setShowProfileHistory(false)
  }, [user?.id])

  const chooseModule = (mode: 'full' | 'rejection' | 'price_objection' | 'follow_up') => {
    const template = scenarios[0]
    if (!template) return
    resetSession()
    if (mode !== trainingMode) changeDraft({}, 'manual')
    setTrainingMode(mode)
    setShowProfileHistory(false)
    selectScenario(template)
    setCurrentStep('configure')
    setStartError(null)
  }

  const [isOpeningFollowUpArchive, setIsOpeningFollowUpArchive] = useState(false)
  const [followUpBackground, setFollowUpBackground] = useState<Background | null>(null)
  const [followUpArchiveUrl, setFollowUpArchiveUrl] = useState('')
  const archiveRequest = useRef<AbortController | null>(null)
  const archiveScripts = useRef<{ key: string; scripts: string[] } | null>(null)
  const lastSavedFollowUpPreparation = useRef('')
  useEffect(() => () => archiveRequest.current?.abort(), [])
  useEffect(() => {
    if (trainingMode !== 'follow_up' || !customerRow || !followUpBackground) return
    const profile = { ...draft, goal: draft.follow_up_expectation || draft.goal }
    const savedScripts = archiveScripts.current
    const preparation = {
      profile,
      background: followUpBackground,
      bubbles: savedScripts?.key === JSON.stringify(profile) ? savedScripts.scripts : [],
    }
    const key = JSON.stringify({ tableId: customerRow.tableId, rowId: customerRow.rowId, preparation })
    if (key === lastSavedFollowUpPreparation.current) return
    const timer = window.setTimeout(() => {
      void customerTableApi.saveFollowUpPreparation(customerRow.tableId, customerRow.rowId, preparation)
        .then(() => { lastSavedFollowUpPreparation.current = key })
        .catch(() => { /* Search-backed preparation is also saved with the archive request. */ })
    }, 350)
    return () => window.clearTimeout(timer)
  }, [customerRow, draft, followUpBackground, trainingMode])
  useEffect(() => () => { if (followUpArchiveUrl) URL.revokeObjectURL(followUpArchiveUrl) }, [followUpArchiveUrl])
  useEffect(() => {
    if (!showModuleSelection && (isFollowUp || previous?.selectionReturn) && currentStep === 'select' && scenarios.length > 0 && autoSelectedEntry.current !== location.key) {
      autoSelectedEntry.current = location.key
      chooseModule(isFollowUp ? 'follow_up' : previous!.selectionReturn!.trainingMode)
    }
  }, [isFollowUp, currentStep, scenarios.length, location.key, showModuleSelection, previous?.selectionReturn])

  function changeDraft(profile: Partial<PreparationProfile>, origin: typeof draftOrigin, row?: CustomerRowRef) {
    if (origin === 'table' && draftOrigin !== 'table') draftBeforeTable.current = { profile: draft, origin: draftOrigin }
    if (origin !== 'table') draftBeforeTable.current = null
    loadRequest.current?.abort()
    archiveRequest.current?.abort()
    setIsOpeningFollowUpArchive(false)
    setFollowUpArchiveUrl('')
    setFollowUpBackground(null)
    archiveScripts.current = null
    setLoadingRow(false)
    setDraft(profile)
    setCustomerRow(row)
    setRowDetails(undefined)
    setDraftOrigin(origin)
    setShowProfileHistory(false)
    setStartError(null)
    setPreparationRevision(value => value + 1)
  }

  async function loadRow(row: CustomerRowRef) {
    loadRequest.current?.abort()
    const controller = new AbortController()
    loadRequest.current = controller
    setLoadingRow(true)
    setFollowUpBackground(null)
    setCustomerRow(undefined)
    setRowDetails(undefined)
    setFollowUpArchiveUrl('')
    archiveRequest.current?.abort()
    setStartError(null)
    try {
      const data = await customerTableApi.getPracticeProfile(row.tableId, row.rowId, controller.signal)
      if (!controller.signal.aborted) {
        const profile = previous?.selectionReturn?.draft
          ? { ...previous.selectionReturn.draft, ...Object.fromEntries(Object.entries(data.profile).filter(([, value]) => value.trim())) }
          : data.profile
        // 回访表中的机构可能是校区或公司，不能作为孩子的就读学校。
        const selected = isFollowUp ? { ...profile, organization: profile.school || '' } : profile
        changeDraft(selected, 'table', { ...row, tableName: data.table_name })
        setRowDetails({ contact_hint: data.contact_hint, full_history: data.full_history, pending_labels: data.pending_labels })
      }
    } catch {
      if (!controller.signal.aborted) {
        changeDraft(previous?.selectionReturn?.draft || {}, 'manual')
        setStartError('客户表格读取失败，请重新选择记录。')
      }
    }
  }

  useEffect(() => {
    if (entryRow?.tableId && entryRow.rowId && !previous?.customerContext?.preparation) {
      void loadRow(entryRow)
    }
    return () => loadRequest.current?.abort()
  }, [entryRow?.tableId, entryRow?.rowId])

  const handleRoleConfigChange = (config: RoleConfig) => {
    setRoleConfig(config)
  }

  const handleVoiceChange = (voice: string) => {
    handleRoleConfigChange({
      position_level: selectedRoleConfig?.position_level || 'middle',
      personality: selectedRoleConfig?.personality || 'rational',
      decision_style: selectedRoleConfig?.decision_style || 'value_oriented',
      voice,
    })
    setShowVoiceSelector(false)
  }

  const startPractice = async (profile: PreparationProfile, background?: Background, preparedTopics?: PreparedTopic[], scripts?: string[]) => {
    const startedAt = Date.now()
    setIsStarting(true)
    setStartError(null)
    try {
      if (!selectedRoleConfig) setRoleConfig({ position_level: 'middle', personality: 'rational', decision_style: 'value_oriented', voice: defaultVoiceForProfile(profile) })
      await startSession({
        preparedTopics,
        customerContext: { training_mode: trainingMode, follow_up: trainingMode === 'follow_up', industry: profile.industry, scale: profile.scale, pain_points: profile.needs.split(/[；;\n]/).map(pain => pain.trim()).filter(Boolean), preparation: profile, preparation_background: background },
        userContext: {
          preparation_origin: draftOrigin,
          ...(customerRow ? { customer_table_source: customerRow } : {}),
          ...(trainingMode === 'follow_up' && customerRow ? { follow_up_source: customerRow } : {}),
          ...(trainingMode === 'follow_up' && scripts?.length ? { follow_up_bubbles: scripts } : {}),
          sales_name: user?.full_name || user?.username || '销售员',
          practice_goals: [profile.goal],
        },
      })
      const editedHistory = draftOrigin === 'history' &&
        JSON.stringify(restoredHistory.current) !== JSON.stringify(restoreProfile(profile))
      if (!customerRow && (draftOrigin === 'manual' || editedHistory)) {
        setProfileHistory(saveProfileHistory(user?.id, profile, trainingMode))
      }
      const sessionId = usePracticeStore.getState().currentSession?.id
      if (sessionId) {
        try { sessionStorage.setItem(`practice-timer-started-at:${sessionId}`, String(startedAt)) } catch { /* Storage is optional. */ }
      }
      navigate('/practice/chat')
    } catch (error) {
      setStartError(error instanceof Error ? error.message : '启动对练失败')
    } finally { setIsStarting(false) }
  }

  const openFollowUpArchive = async () => {
    if (!customerRow || loadingRow) return
    archiveRequest.current?.abort()
    const controller = new AbortController()
    archiveRequest.current = controller
    setIsOpeningFollowUpArchive(true)
    setStartError(null)
    try {
      // Request through axios so the current login token is included. Directly
      // opening the API URL in a new browser tab drops the Authorization header.
      const profile = { ...draft, goal: draft.follow_up_expectation || draft.goal }
      const saved = archiveScripts.current
      const blob = await customerTableApi.getFollowUpArchivePdf(customerRow.tableId, customerRow.rowId, controller.signal, {
        profile, background: followUpBackground || undefined, bubbles: saved?.key === JSON.stringify(profile) ? saved.scripts : [],
      })
      if (controller.signal.aborted) return
      const nextUrl = URL.createObjectURL(new Blob([blob], { type: 'application/pdf' }))
      setFollowUpArchiveUrl(nextUrl)
    } catch (error) {
      if (!controller.signal.aborted) setStartError(error instanceof Error ? `回访纪要暂时无法打开：${error.message}` : '回访纪要暂时无法打开，请稍后重试。')
    } finally {
      if (!controller.signal.aborted) setIsOpeningFollowUpArchive(false)
    }
  }

  const closeFollowUpArchive = () => {
    setFollowUpArchiveUrl('')
  }

  const handleReset = () => {
    autoSelectedEntry.current = location.key
    resetSession()
    setCurrentStep('select')
    changeDraft({}, 'manual')
    setShowVoiceSelector(false)
    setTrainingMode('full')
    navigate('/practice', { replace: true, state: { showModuleSelection: true } })
  }

  return (
    <div className="min-h-screen bg-gray-50">
      {/* Header */}
      <header className="bg-white shadow-sm">
        <div className="max-w-4xl mx-auto px-4 py-4">
          <h1 className="text-2xl font-bold text-gray-900">销售对练</h1>
          <p className="text-sm text-gray-500 mt-1">以招生顾问身份，与 AI 扮演的家长或学生练习沟通</p>
        </div>
      </header>

      {/* Progress Steps */}
      <div className="max-w-4xl mx-auto px-4 py-6">
        <div className="flex items-center justify-center gap-4">
          <StepIndicator number={1} label="选择训练模块" active={currentStep === 'select'} completed={currentStep !== 'select'} />
          <div className={`w-12 h-0.5 ${currentStep !== 'select' ? 'bg-primary' : 'bg-gray-300'}`} />
          <StepIndicator number={2} label="对练准备" active={currentStep === 'configure'} completed={false} />
          <div className="w-12 h-0.5 bg-gray-300" />
          <StepIndicator number={3} label="开始对练" active={false} completed={false} />
        </div>
      </div>

      {/* Main Content */}
      <main className="max-w-4xl mx-auto px-4 pb-8">
        {/* Error Display */}
        {(scenarioError || startError) && (
          <div className="mb-6 p-4 bg-red-50 border border-red-200 rounded-lg">
            <p className="text-red-700">{scenarioError || startError}</p>
          </div>
        )}

        {/* Step 1: Scenario Selection */}
        {currentStep === 'select' && (
          <div>
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-lg font-semibold text-gray-900">选择训练模块</h2>
              <span className="text-sm text-gray-500">4 个训练模块</span>
            </div>

            {isLoadingScenarios ? (
              <div className="grid gap-4 md:grid-cols-2">
                {[1, 2, 3, 4].map(i => (
                  <div key={i} className="animate-pulse p-4 rounded-lg border-2 border-gray-200 bg-gray-100 h-32" />
                ))}
              </div>
            ) : scenarios.length === 0 ? (
              <div className="text-center py-12 bg-white rounded-lg border border-gray-200">
                <p className="text-gray-500">暂无可用场景</p>
              </div>
            ) : (
              <div className="grid gap-4 md:grid-cols-2">
                {([{ mode: 'full', name: '完整销售对练', description: '准备 SPIN 提问清单，从初次接触练到约定下一步。' }, { mode: 'rejection', name: '拒绝挽回', description: '从客户拒绝开始，练习了解顾虑、回应异议和争取后续机会。' }, { mode: 'price_objection', name: '价格异议处理', description: '从客户提出价格顾虑开始，练习问清和什么相比、拆解价值并推进下一步。' }, { mode: 'follow_up', name: '回访与跟进', description: '从既有客户沟通记录出发，练习确认进度、处理顾虑并约定下一步。' }] as const).map(module => (
                  <button type="button" key={module.mode} onClick={() => chooseModule(module.mode)} className="rounded-xl border-2 border-blue-100 bg-white p-6 text-left shadow-sm transition hover:border-blue-600 hover:bg-blue-50 focus-visible:outline-blue-600">
                    <h3 className="text-xl font-semibold text-blue-800">{module.name}</h3>
                    <p className="mt-3 text-sm leading-relaxed text-gray-600">{module.description}</p>
                    <span className="mt-5 block text-sm font-medium text-blue-600">开始准备 →</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Step 2: Role Configuration */}
        {currentStep === 'configure' && (
          <div className="bg-white rounded-xl shadow-sm p-6">
            <div className="mb-6">
              <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
                <div>
                  <h2 className="text-lg font-semibold text-gray-900">准备针对性对练</h2>
                  <p className="text-sm text-gray-500 mt-1">
                    当前模块: <span className="font-medium text-primary">{moduleTitle}</span>
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => trainingMode === 'follow_up'
                      ? navigate('/customers')
                      : navigate(`/customers/select/${trainingMode}`, { state: { selectionDraft: draft } })}
                    className="practice-press-spring rounded-lg border border-[#2E6BF0] bg-[#2E6BF0] px-4 py-2 text-sm font-medium text-white hover:bg-[#245BD2] disabled:opacity-50"
                  >
                    客户列表
                  </button>
                  {trainingMode === 'follow_up' && customerRow && !loadingRow && (
                    <button
                      type="button"
                      onClick={() => void openFollowUpArchive()}
                      disabled={isOpeningFollowUpArchive}
                      className="whitespace-nowrap rounded-lg border border-indigo-600 bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-indigo-700 disabled:cursor-wait disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-700"
                      title="已回访会显示完整纪要；尚未回访会显示回访建议"
                    >
                      {isOpeningFollowUpArchive ? '正在生成 PDF…' : '回访纪要 PDF'}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setShowVoiceSelector(true)}
                    className="practice-press-spring rounded-lg border border-[#C7D9F5] bg-[#EAF2FF] px-4 py-2 text-sm font-medium text-[#23456B] hover:bg-[#DCEAFF] disabled:opacity-50"
                  >
                    AI 声线选择：{VOICE_OPTIONS.find(item => item.id === effectiveVoice)?.name || '默认男声'}
                  </button>
                  <button
                    type="button"
                    disabled={isStarting}
                    aria-expanded={showProfileHistory}
                    aria-controls="practice-profile-history"
                    onClick={() => setShowProfileHistory(value => !value)}
                    className="practice-press-spring rounded-lg border border-[#C7D9F5] bg-[#EAF2FF] px-4 py-2 text-sm font-medium text-[#23456B] hover:bg-[#DCEAFF] disabled:opacity-50"
                  >
                    {showProfileHistory ? '收起历史填写' : '历史填写'}
                  </button>
                  <button type="button" disabled={isStarting} onClick={handleReset}
                    className="text-sm text-gray-500 hover:text-gray-700"
                  >
                    返回选择模块
                  </button>
                </div>
              </div>

              {showProfileHistory && (
                <div id="practice-profile-history" className="mt-4 rounded-lg border border-blue-100 bg-blue-50/50 p-4" aria-label="历史填写记录">
                  <h3 className="mb-3 text-sm font-semibold text-gray-800">{moduleTitle} · 历史填写</h3>
                  {moduleProfileHistory.length === 0 ? (
                    <p className="text-sm text-gray-500">本模块暂无手动填写记录。直接填写资料并开始对练后，会保存在这里。</p>
                  ) : (
                    <ul className="space-y-2">
                      {moduleProfileHistory.map(entry => (
                        <li key={entry.id} className="flex flex-col gap-3 rounded-lg border bg-white p-3 sm:flex-row sm:items-center sm:justify-between">
                          <div className="min-w-0">
                            <p className="truncate text-sm font-medium text-gray-900">
                              {historyName(entry)}
                            </p>
                            <p className="mt-1 truncate text-xs text-gray-600">
                              {entry.profile.target || entry.profile.product}
                            </p>
                            <p className="mt-1 text-xs text-gray-400">{new Date(entry.createdAt).toLocaleString()}</p>
                          </div>
                          <div className="flex shrink-0 items-center gap-2">
                            <button type="button" disabled={isStarting} onClick={() => {
                              const profile = restoreProfile(entry.profile)
                              restoredHistory.current = profile
                              changeDraft(profile, 'history')
                            }} className="rounded-lg bg-blue-600 px-3 py-2 text-sm font-medium text-white hover:bg-blue-700">
                              填入
                            </button>
                            <button type="button" disabled={isStarting} onClick={() => deleteHistory(entry)}
                              aria-label={`删除「${historyName(entry)}」的历史填写`}
                              className="rounded-lg px-3 py-2 text-sm text-red-600 hover:bg-red-50">
                              删除
                            </button>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>

            {trainingMode === 'follow_up' && customerRow && rowDetails && !loadingRow &&
              <section className="mb-4 space-y-2 rounded-lg border border-blue-100 bg-blue-50 px-4 py-3 text-sm text-blue-950">
                <p>已读取「{customerRow.tableName}」所选记录{rowDetails.contact_hint && ' · 联系方式' + rowDetails.contact_hint}</p>
                {draft.student_name && <p>学生 · {draft.student_name}</p>}
                {!!rowDetails.pending_labels?.length && <p className="text-amber-800">
                  待核对字段未自动填写，请在客户表确认 · {rowDetails.pending_labels.join('、')}
                </p>}
                {rowDetails.full_history && <details>
                  <summary className="cursor-pointer">查看完整沟通记录（下方摘要仅带入前 1000 字，可修改）</summary>
                  <p className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words">{rowDetails.full_history}</p>
                </details>}
              </section>}
            {loadingRow ? <p role="status" className="rounded-lg bg-blue-50 p-4 text-sm text-blue-800">正在读取所选客户记录…</p> :
              <CustomerPreparation
                key={preparationRevision}
                trainingMode={trainingMode}
                onProfileChange={setDraft}
                onBackgroundChange={setFollowUpBackground}
                onScriptsChange={(key, scripts) => { archiveScripts.current = { key, scripts } }}
                initialProfile={draft}
                onStart={startPractice}
                starting={isStarting}
              />}
            {showVoiceSelector && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" role="dialog" aria-modal="true" aria-label="AI 声线选择">
              <div className="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-6 shadow-2xl">
                <div className="mb-5 flex items-center justify-between gap-4">
                  <div><h3 className="text-xl font-semibold text-gray-900">AI 声线选择</h3><p className="mt-1 text-sm text-gray-500">仅用于当前这场对练；新对练会根据客户身份选择默认声线。</p></div>
                  <button type="button" onClick={() => setShowVoiceSelector(false)} className="rounded-lg px-3 py-2 text-gray-500 hover:bg-gray-100" aria-label="关闭声线选择">关闭</button>
                </div>
                <VoiceSelector selectedVoice={effectiveVoice} onChange={handleVoiceChange} />
              </div>
            </div>}
            {followUpArchiveUrl && <div role="dialog" aria-modal="true" aria-label="回访纪要 PDF" className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 p-3 sm:p-6">
              <section className="flex h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
                <header className="flex items-center justify-between gap-4 border-b px-5 py-3"><div><h3 className="font-semibold text-gray-900">回访纪要 PDF</h3><p className="mt-0.5 text-xs text-gray-500">已回访显示完整纪要；未完成时显示当前客户的回访建议。</p></div><div className="flex items-center gap-2"><a href={followUpArchiveUrl} download="回访纪要.pdf" className="rounded-lg border px-3 py-2 text-sm text-gray-700 hover:bg-gray-50">下载</a><button type="button" onClick={closeFollowUpArchive} className="rounded-lg bg-gray-900 px-3 py-2 text-sm text-white hover:bg-gray-700">关闭</button></div></header>
                <iframe title="回访纪要 PDF" src={followUpArchiveUrl} className="min-h-0 flex-1 bg-gray-100" />
              </section>
            </div>}
          </div>
        )}

      </main>
    </div>
  )
}

// Step Indicator Component
const StepIndicator = ({ number, label, active, completed }: { number: number; label: string; active: boolean; completed: boolean }) => (
  <div className="flex items-center gap-2">
    <div className={`
      w-8 h-8 rounded-full flex items-center justify-center text-sm font-medium
      ${completed ? 'bg-primary text-white' : active ? 'bg-primary text-white' : 'bg-gray-200 text-gray-500'}
    `}>
      {completed ? (
        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
        </svg>
      ) : number}
    </div>
    <span className={`text-sm ${active ? 'text-primary font-medium' : 'text-gray-500'}`}>{label}</span>
  </div>
)

export default PracticePage
