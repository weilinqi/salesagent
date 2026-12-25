import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { useAuth } from '../../contexts/AuthContext'
import { useGuide } from '../../contexts/GuideContext'
import { isAiConversationPath, type GuideSection } from '../../data/guideContent'
import type { GuideDemoTask } from '../../data/guideDemos'
import { adjacentGuideChoices, modules, searchGuide, tasksFor, type GuideChoice } from '../../data/guideSearch'
import GuideTaskCard from './GuideTaskCard'
import GuideWalkthrough from './GuideWalkthrough'

function TaskList({ section, tasks, choose }: {
  section: GuideSection; tasks: GuideDemoTask[]; choose: (choice: GuideChoice) => void
}) {
  return <div className="grid gap-3 sm:grid-cols-2">
    {tasks.map(task => (
      <button key={task.id} onClick={() => choose({ section, task })}
        className="group flex items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-[1rem] text-left transition hover:border-blue-400 hover:shadow-sm focus-visible:ring-2 focus-visible:ring-blue-500">
        <span>
          <strong className="block text-base font-semibold text-slate-900 group-hover:text-blue-700">{task.title}</strong>
          <span className="mt-1 block text-sm leading-6 text-slate-600">{task.useCase}</span>
        </span>
        <span aria-hidden="true" className="text-xl text-blue-600">›</span>
      </button>
    ))}
  </div>
}

function ControlList({ controls }: { controls: GuideSection['controls'] }) {
  return <dl className="divide-y divide-slate-100 rounded-xl bg-white px-[1rem] text-sm">
    {controls.map(item => <div key={item.label} className="grid gap-1 py-3 sm:grid-cols-[9rem_1fr] sm:gap-4">
      <dt className="font-semibold text-slate-900">{item.label}</dt>
      <dd className="leading-6 text-slate-600">{item.description}</dd>
    </div>)}
  </dl>
}

export default function GuideCenter() {
  const { isAuthenticated, isLoading } = useAuth()
  const location = useLocation()
  const { isOpen, sectionId, openOverview, openModule, closeGuide } = useGuide()
  const [search, setSearch] = useState('')
  const [choice, setChoice] = useState<GuideChoice | null>(null)
  const [walking, setWalking] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  const content = useRef<HTMLDivElement>(null)
  const section = modules.find(item => item.id === sectionId)
  const query = search.trim()
  const results = query ? searchGuide(query) : []
  const visible = isOpen && !isLoading && isAuthenticated && !isAiConversationPath(location.pathname)
  const reset = () => { setChoice(null); setSearch(''); setWalking(false) }

  useEffect(() => {
    if (!visible) reset()
  }, [visible])
  useEffect(() => {
    content.current?.scrollTo({ top: 0 })
  }, [choice, sectionId, query])
  useEffect(() => {
    if (!visible || walking) return
    const panel = dialog.current
    panel?.showModal()
    panel?.querySelector('h2')?.focus({ preventScroll: true })
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      panel?.close()
      document.body.style.overflow = previous
    }
  }, [visible, walking])
  useEffect(() => {
    if (!walking) return
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') closeGuide() }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [walking, closeGuide])
  useEffect(() => {
    if (walking && location.pathname !== '/customers') closeGuide()
  }, [location.pathname, walking, closeGuide])

  if (!visible) return null
  if (walking && choice) {
    return <GuideWalkthrough task={choice.task} onBack={() => setWalking(false)} onClose={closeGuide} />
  }

  const tasks = section ? tasksFor(section.id) : []
  const selected = choice?.section.id || sectionId
  const { previous, next } = adjacentGuideChoices(choice)
  const menuClass = (active: boolean) => `flex shrink-0 items-center gap-2 rounded-lg px-3 py-2.5 text-left text-sm font-medium whitespace-nowrap md:w-full ${active ? 'bg-blue-100 text-blue-800' : 'text-slate-700 hover:bg-white'}`
  return (
    <dialog ref={dialog} aria-label="使用说明" onCancel={event => { event.preventDefault(); closeGuide() }}
      onClick={event => { if (event.target === event.currentTarget) closeGuide() }}
      className="m-auto h-[90dvh] max-h-[96dvh] w-[96vw] max-w-6xl overflow-hidden rounded-2xl bg-white p-0 text-slate-900 shadow-2xl backdrop:bg-slate-950/45">
      <div className="flex h-full flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-[1rem] py-3 sm:px-6">
          <h2 tabIndex={-1} className="text-lg font-bold outline-none">使用说明</h2>
          <input type="search" aria-label="搜索使用说明" value={search} placeholder="搜索问题或按钮，例如 怎么加人、查重"
            onChange={event => { setSearch(event.target.value); setChoice(null) }}
            className="order-last w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2.5 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-100 sm:order-none sm:max-w-md" />
          <button type="button" onClick={closeGuide} aria-label="关闭使用说明" className="h-9 w-9 rounded-lg text-2xl text-slate-600 hover:bg-slate-100">×</button>
        </header>
        <div className="flex min-h-0 flex-1 flex-col md:flex-row">
          <nav aria-label="帮助主题" className="flex shrink-0 gap-1 overflow-x-auto border-b border-slate-200 bg-slate-50 p-2 md:w-[12rem] md:flex-col md:overflow-y-auto md:border-b-0 md:border-r md:p-3">
            <button onClick={() => { reset(); openOverview() }} className={menuClass(!selected && !query)}>全部主题</button>
            {modules.map(item => <button key={item.id} onClick={() => { reset(); openModule(item) }} className={menuClass(selected === item.id && (!query || !!choice))}>
              <span aria-hidden="true">{item.icon}</span>{item.title}
            </button>)}
          </nav>
          <div ref={content} className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-[1rem] sm:p-6 lg:p-[1.75rem]">
            {choice ? <>
              <button onClick={() => setChoice(null)} className="mb-[1rem] text-sm font-medium text-blue-700 hover:underline">← {query ? '返回搜索结果' : section ? '返回任务列表' : '返回全部主题'}</button>
              <GuideTaskCard key={choice.task.id} task={choice.task}
                previous={previous ? { title: previous.task.title, open: () => setChoice(previous) } : undefined}
                next={next ? { title: next.task.title, open: () => setChoice(next) } : undefined}
                onWalk={choice.task.targets && location.pathname === '/customers' ? () => setWalking(true) : undefined} />
            </> : query ? (
              <div className="space-y-5">
                <h3 className="text-lg font-bold">“{query}”的搜索结果</h3>
                {results.map(group => <section key={group.section.id} className="space-y-3">
                  <h4 className="font-semibold text-blue-700">{group.section.title}</h4>
                  <TaskList section={group.section} tasks={group.tasks} choose={setChoice} />
                  <ControlList controls={group.controls} />
                </section>)}
                {!results.length && <p role="status" className="text-sm text-slate-600">没有找到相关教程。试试按钮名称，或搜索“新增行”“回访”“评分”。</p>}
              </div>
            ) : section ? (
              <div className="space-y-5">
                <div>
                  <p className="text-sm font-semibold text-blue-700">{section.title}</p>
                  <h3 className="mt-1 text-2xl font-bold">你想完成什么操作？</h3>
                </div>
                <TaskList section={section} tasks={tasks} choose={setChoice} />
                {tasks.some(task => task.question) && <section>
                  <h4 className="mb-2 text-lg font-bold">常见问题</h4>
                  {tasks.filter(task => task.question).map(task => <details key={task.id} className="border-b border-slate-200 py-3 text-sm">
                    <summary className="cursor-pointer font-medium">{task.question}</summary>
                    <p className="mt-2 leading-6 text-slate-600">{task.answer}</p>
                    <button className="mt-2 font-semibold text-blue-700" onClick={() => setChoice({ section, task })}>查看图解 →</button>
                  </details>)}
                </section>}
                <details key={section.id} className="rounded-xl border border-slate-200 p-[1rem]">
                  <summary className="cursor-pointer text-sm font-semibold">按钮和功能速查（{section.controls.length}）</summary>
                  <ControlList controls={section.controls} />
                </details>
              </div>
            ) : (
              <div className="space-y-6">
                <h3 className="text-2xl font-bold">从一件事开始</h3>
                {modules.map(item => <section key={item.id}>
                  <button className="mb-2 font-semibold text-blue-700 hover:underline" onClick={() => openModule(item)}>{item.title} · 查看全部 →</button>
                  <TaskList section={item} tasks={tasksFor(item.id).slice(0, 2)} choose={setChoice} />
                </section>)}
              </div>
            )}
          </div>
        </div>
      </div>
    </dialog>
  )
}
