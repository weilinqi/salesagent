import { useEffect, useMemo, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { useAuth } from '../../contexts/AuthContext'
import { useGuide } from '../../contexts/GuideContext'
import { GUIDE_SECTIONS, isAiConversationPath } from '../../data/guideContent'
import { GUIDE_DEMOS } from '../../data/guideDemos'
import GuideTaskCard, { type GuideTaskCardView } from './GuideTaskCard'

// Keep the navigation deliberately limited to product-level modules. Individual
// buttons and settings appear inside the relevant module instead of the sidebar.
const GUIDE_MODULE_SECTIONS = GUIDE_SECTIONS.filter(section => section.id !== 'navigation')
const PRACTICE_TASK_ORDER = ['select-training-module', 'prepare-practice', 'research-or-kb-search', 'materials-and-talking-points', 'live-coaching-panel', 'milestone-trial', 'practice-timer', 'end-practice']
const moduleTasks = (sectionId: string) => {
  const tasks = GUIDE_DEMOS[sectionId] || []
  return sectionId === 'practice'
    ? [...tasks].sort((a, b) => PRACTICE_TASK_ORDER.indexOf(a.id) - PRACTICE_TASK_ORDER.indexOf(b.id))
    : tasks
}

function QuickControlList({ section, search }: { section: (typeof GUIDE_SECTIONS)[number]; search: string }) {
  const term = search.trim().toLowerCase()
  const controls = term
    ? section.controls.filter(control => `${control.label} ${control.description}`.toLowerCase().includes(term))
    : section.controls

  if (controls.length === 0) return null

  return (
    <details className="rounded-xl border border-slate-200 bg-slate-50 p-4">
      <summary className="cursor-pointer list-none text-sm font-semibold text-slate-800 marker:hidden">
        <span className="mr-2 inline-flex h-5 w-5 items-center justify-center rounded-full bg-slate-200 text-xs text-slate-600">+</span>
        功能速览（{controls.length} 项）
      </summary>
      <p className="mt-2 text-xs leading-5 text-slate-500">简单功能用一句话说明；复杂流程请查看上方的分步操作。</p>
      <div className="mt-3 grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {controls.map(control => (
          <div key={control.label} className="rounded-lg border border-slate-200 bg-white p-3">
            <p className="text-xs font-semibold text-slate-800">{control.label}</p>
            <p className="mt-1 text-xs leading-5 text-slate-600">{control.description}</p>
          </div>
        ))}
      </div>
    </details>
  )
}

export default function GuideCenter() {
  const { isAuthenticated, isLoading } = useAuth()
  const location = useLocation()
  const {
    isOpen, mode, sectionId, openOverview, openModule, closeGuide,
  } = useGuide()
  const [search, setSearch] = useState('')
  const [guideView, setGuideView] = useState<GuideTaskCardView>('static')
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null)
  const contentRef = useRef<HTMLDivElement>(null)
  const currentSection = GUIDE_SECTIONS.find(section => section.id === sectionId) || null

  useEffect(() => {
    if (!isOpen) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') closeGuide()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [isOpen, closeGuide])

  useEffect(() => {
    if (!isOpen) setSearch('')
  }, [isOpen])

  const visibleSections = useMemo(() => {
    const term = search.trim().toLowerCase()
    if (!term) return GUIDE_MODULE_SECTIONS
    return GUIDE_MODULE_SECTIONS.filter(section => {
      const demos = moduleTasks(section.id)
      return section.title.toLowerCase().includes(term) ||
        section.summary.toLowerCase().includes(term) ||
        demos.some(task =>
          task.title.toLowerCase().includes(term) ||
          task.useCase.toLowerCase().includes(term) ||
          task.steps.some(step => step.toLowerCase().includes(term)),
        )
    })
  }, [search])

  const visibleTasks = useMemo(() => {
    if (!currentSection) return []
    const tasks = moduleTasks(currentSection.id)
    const term = search.trim().toLowerCase()
    if (!term) return tasks
    return tasks.filter(task =>
      task.title.toLowerCase().includes(term) ||
      task.useCase.toLowerCase().includes(term) ||
      task.steps.some(step => step.toLowerCase().includes(term)),
    )
  }, [currentSection, search])
  const selectedTask = visibleTasks.find(task => task.id === selectedTaskId) || visibleTasks[0]

  useEffect(() => {
    setSelectedTaskId(null)
    contentRef.current?.scrollTo({ top: 0 })
  }, [sectionId])

  if (isLoading || !isAuthenticated || isAiConversationPath(location.pathname)) return null

  return (
    <>
      {isOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-2 sm:p-5" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) closeGuide() }}>
          <section className="flex h-[94vh] w-full max-w-7xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl" role="dialog" aria-modal="true" aria-label="使用说明">
            <header className="flex flex-col gap-3 border-b border-gray-200 px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-6">
              <div className="flex items-center gap-3">
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-100 text-xl text-blue-700">?</div>
                <div>
                  <h2 className="text-lg font-bold text-gray-900">{mode === 'overview' ? '使用说明' : `${currentSection?.title || ''}详细说明`}</h2>
                  <p className="text-xs text-gray-500">{mode === 'overview' ? '选择板块和任务，再按步骤查看操作说明' : '一次查看一个任务；可逐步阅读，或自动播放步骤'}</p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="search"
                  value={search}
                  onChange={event => setSearch(event.target.value)}
                  placeholder="搜索板块或任务…"
                  className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20 sm:w-64"
                />
                {mode === 'module' && (
                  <button type="button" onClick={openOverview} className="whitespace-nowrap rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-700 hover:bg-gray-50">
                    总体说明
                  </button>
                )}
                <button type="button" onClick={closeGuide} aria-label="关闭使用说明" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-xl text-gray-500 hover:bg-gray-100 hover:text-gray-800">×</button>
              </div>
            </header>

            <div className="flex min-h-0 flex-1 flex-col md:flex-row">
              <aside className="max-h-36 overflow-y-auto border-b border-gray-200 bg-gray-50 p-2 md:max-h-none md:w-72 md:border-b-0 md:border-r md:p-3">
                <p className="mb-2 px-2 text-xs font-semibold uppercase tracking-wide text-gray-400">大板块</p>
                <div className="flex gap-2 overflow-x-auto md:block md:space-y-1 md:overflow-visible">
                  {visibleSections.map(section => {
                    const active = section.id === sectionId
                    return (
                      <div key={section.id} className="min-w-[8rem] md:min-w-0">
                        <button
                          type="button"
                          onClick={() => {
                            openModule(section)
                            setSearch('')
                          }}
                          className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium transition ${active && mode === 'module' ? 'bg-blue-100 text-blue-800' : 'text-gray-700 hover:bg-white hover:text-blue-700'}`}
                        >
                          <span>{section.icon}</span>
                          <span>{section.title}</span>
                        </button>
                      </div>
                    )
                  })}
                </div>
              </aside>

              <div ref={contentRef} className="min-h-0 flex-1 overflow-y-auto scroll-smooth bg-slate-50 p-4 sm:p-6">
                {mode === 'overview' ? (
                  <div className="mx-auto max-w-5xl space-y-4">
                    <section className="rounded-2xl border border-blue-200 bg-gradient-to-br from-blue-50 to-white p-5">
                      <p className="text-xs font-semibold uppercase tracking-wide text-blue-600">欢迎使用销售智能体</p>
                      <h3 className="mt-2 text-2xl font-bold text-gray-900">按任务和步骤学习操作</h3>
                      <p className="mt-2 max-w-3xl text-sm leading-6 text-gray-600">
                        左侧选择板块，再选择任务。已核对的页面提供截图；其余步骤直接说明操作，避免用模拟画面代替真实界面。
                      </p>
                    </section>

                    {visibleSections.map(section => (
                      <article key={section.id} id={`guide-section-${section.id}`} className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
                        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                          <div className="flex items-start gap-3">
                            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-gray-100 text-xl">{section.icon}</span>
                            <div>
                              <h3 className="text-base font-semibold text-gray-900">{section.title}</h3>
                              <p className="mt-1 text-sm text-gray-600">{section.summary}</p>
                            </div>
                          </div>
                          <button
                            type="button"
                            onClick={() => { openModule(section); setSearch('') }}
                            className="shrink-0 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-sm font-medium text-blue-700 hover:bg-blue-100"
                          >
                            查看任务演示
                          </button>
                        </div>
                        <div className="mt-3 flex flex-wrap gap-2">
                          {moduleTasks(section.id).slice(0, 4).map(task => (
                            <span key={task.id} className="rounded-full bg-slate-50 px-3 py-1.5 text-xs text-gray-700">▶ {task.title}</span>
                          ))}
                          <span className="rounded-full bg-blue-50 px-3 py-1.5 text-xs font-medium text-blue-700">逐步阅读 + 自动播放</span>
                        </div>
                      </article>
                    ))}

                    {visibleSections.length === 0 && (
                      <div className="rounded-xl bg-white p-10 text-center text-sm text-gray-500">没有找到相关功能。</div>
                    )}
                  </div>
                ) : currentSection ? (
                  <div className="mx-auto max-w-5xl space-y-5">
                    <div className="sticky top-0 z-20 -mx-4 border-b border-slate-200 bg-slate-50/95 px-4 py-3 backdrop-blur sm:-mx-6 sm:px-6">
                      <div className="mx-auto flex max-w-5xl items-center justify-between gap-3">
                        <div><p className="text-sm font-semibold text-slate-900">查看方式</p><p className="text-xs text-slate-500">两种方式使用同一组步骤，截图只展示已核对的界面。</p></div>
                        <div className="flex rounded-lg bg-slate-200 p-1">
                          <button type="button" onClick={() => setGuideView('static')} aria-pressed={guideView === 'static'} className={`rounded-md px-3 py-2 text-xs font-semibold transition ${guideView === 'static' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}>分步说明</button>
                          <button type="button" onClick={() => setGuideView('dynamic')} aria-pressed={guideView === 'dynamic'} className={`rounded-md px-3 py-2 text-xs font-semibold transition ${guideView === 'dynamic' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}>动效演示</button>
                        </div>
                      </div>
                    </div>
                    <section className="rounded-xl border border-gray-200 bg-white p-5">
                      <div className="flex items-start gap-3">
                        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-blue-100 text-2xl">{currentSection.icon}</span>
                        <div>
                          <h3 className="text-xl font-bold text-gray-900">{currentSection.title}</h3>
                          <p className="mt-1 text-sm text-gray-600">{currentSection.summary}</p>
                        </div>
                      </div>
                      <div className="mt-4 flex flex-wrap gap-2">
                        {currentSection.workflow.map((step, index) => (
                          <span key={step} className="rounded-full bg-blue-50 px-3 py-1.5 text-xs text-blue-800">
                            {index + 1}. {step}
                          </span>
                        ))}
                      </div>
                    </section>

                    <section className="space-y-5">
                      <div><h3 className="text-lg font-bold text-gray-900">选择要完成的任务</h3><p className="mt-1 text-sm text-gray-500">每次只展示一个任务，按步骤查看操作与结果。</p></div>
                      <div className="grid gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
                        <nav aria-label="使用说明任务" className="flex gap-2 overflow-x-auto lg:flex-col lg:overflow-visible">
                          {visibleTasks.map((task, index) => <button key={task.id} type="button" aria-current={selectedTask?.id === task.id ? 'step' : undefined} onClick={() => { setSelectedTaskId(task.id); contentRef.current?.scrollTo({ top: 0, behavior: 'smooth' }) }} className={`min-w-[12rem] rounded-xl border px-3 py-3 text-left text-sm transition lg:min-w-0 ${selectedTask?.id === task.id ? 'border-blue-300 bg-blue-50 font-semibold text-blue-800' : 'border-slate-200 bg-white text-slate-700 hover:border-blue-200'}`}><span className="mr-2 text-xs text-slate-400">{index + 1}.</span>{task.title}</button>)}
                        </nav>
                        {selectedTask && <GuideTaskCard key={selectedTask.id} task={selectedTask} view={guideView} />}
                      </div>
                      {visibleTasks.length === 0 && (
                        <div className="rounded-xl bg-white p-10 text-center text-sm text-gray-500">没有找到相关任务。</div>
                      )}
                      <QuickControlList section={currentSection} search={search} />
                    </section>

                    <button type="button" onClick={openOverview} className="text-sm font-medium text-blue-700 hover:underline">← 返回总体说明</button>
                  </div>
                ) : (
                  <div className="rounded-xl bg-white p-10 text-center text-sm text-gray-500">当前板块说明不存在。</div>
                )}
              </div>
            </div>
          </section>
        </div>
      )}
    </>
  )
}
