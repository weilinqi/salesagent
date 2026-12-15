import { useEffect, useState } from 'react'
import type { GuideDemoTask } from '../../data/guideDemos'

export type GuideTaskCardView = 'static' | 'dynamic'

const STEP_DURATION = 2500

export default function GuideTaskCard({ task, view = 'static' }: { task: GuideDemoTask; view?: GuideTaskCardView }) {
  const [stepIndex, setStepIndex] = useState(0)
  const [playing, setPlaying] = useState(false)
  const lastIndex = Math.max(0, task.steps.length - 1)
  const frame = task.visual?.frames[stepIndex]
  const screenshot = frame?.src

  useEffect(() => { setPlaying(false) }, [view])

  useEffect(() => {
    if (!playing) return
    if (stepIndex >= lastIndex) { setPlaying(false); return }
    const timer = window.setTimeout(() => setStepIndex(current => Math.min(current + 1, lastIndex)), STEP_DURATION)
    return () => window.clearTimeout(timer)
  }, [lastIndex, playing, stepIndex])

  const togglePlayback = () => {
    if (playing) { setPlaying(false); return }
    if (stepIndex >= lastIndex) setStepIndex(0)
    setPlaying(true)
  }

  return (
    <article className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="border-b border-slate-100 p-4">
        <h4 className="text-base font-bold text-slate-900">{task.title}</h4>
        <p className="mt-1 text-xs leading-5 text-slate-600">{task.useCase}</p>
        {task.prerequisite && <p className="mt-2 rounded-md bg-amber-50 px-2 py-1 text-xs text-amber-900">操作前提：{task.prerequisite}</p>}
      </div>

      <div className="space-y-4 p-4">
        <div aria-live="polite" className="rounded-lg border border-blue-100 bg-blue-50 p-3">
          <p className="text-xs font-semibold text-blue-700">第 {stepIndex + 1} / {task.steps.length} 步</p>
          <p className="mt-1 text-sm leading-6 text-slate-900">{task.steps[stepIndex]}</p>
        </div>

        {screenshot ? (
          <div>
            <div className="relative overflow-hidden rounded-xl border border-slate-200 bg-white">
              <img src={screenshot} alt={`${task.title}：第 ${stepIndex + 1} 步的界面截图`} className="mx-auto block max-h-[36rem] max-w-full object-contain" />
              {view === 'dynamic' && frame?.cursor && <span aria-hidden="true" className="pointer-events-none absolute z-10 text-3xl drop-shadow-md transition-all duration-700" style={{ left: frame.cursor.left, top: frame.cursor.top }}>↖</span>}
            </div>
            <div className="mt-2 flex items-center justify-between gap-2 text-xs text-slate-500"><span>当前界面截图</span><a href={screenshot} target="_blank" rel="noreferrer" className="font-medium text-blue-700 hover:underline">查看原尺寸 ↗</a></div>
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-5 text-sm text-slate-600">
            本步骤暂缺经核对的界面截图，请按上面的操作文字在当前页面查看。
          </div>
        )}

        <div className="flex flex-wrap gap-2" aria-label="切换说明步骤">
          {task.steps.map((step, index) => <button key={`${task.id}-${index}`} type="button" onClick={() => { setPlaying(false); setStepIndex(index) }} aria-current={stepIndex === index ? 'step' : undefined} className={`rounded-lg border px-3 py-2 text-left text-xs ${stepIndex === index ? 'border-blue-300 bg-blue-50 font-semibold text-blue-800' : 'border-slate-200 text-slate-600 hover:border-blue-200'}`}>{index + 1}. {step}</button>)}
        </div>

        <div className="flex items-center gap-2">
          {view === 'static' ? <>
            <button type="button" disabled={stepIndex === 0} onClick={() => setStepIndex(index => index - 1)} className="rounded-lg border border-slate-300 px-3 py-2 text-xs disabled:opacity-40">上一步</button>
            <button type="button" disabled={stepIndex >= lastIndex} onClick={() => setStepIndex(index => index + 1)} className="rounded-lg border border-slate-300 px-3 py-2 text-xs disabled:opacity-40">下一步</button>
          </> : <button type="button" onClick={togglePlayback} className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700">{playing ? '暂停' : stepIndex >= lastIndex ? '重新播放' : stepIndex > 0 ? '继续播放' : '播放动效'}</button>}
          <span className="ml-auto text-xs text-slate-500">{view === 'dynamic' ? '按步骤自动切换与标注操作位置' : '逐步阅读'}</span>
        </div>

        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800"><span className="font-semibold">完成结果：</span>{task.result}</div>
      </div>
    </article>
  )
}
