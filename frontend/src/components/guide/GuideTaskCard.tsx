import { useEffect, useState } from 'react'
import type { GuideDemoTask, GuideDemoVisualFrame } from '../../data/guideDemos'

function GuideScreenshot({ frame, alt, onError }: {
  frame: GuideDemoVisualFrame; alt: string; onError: () => void
}) {
  const [size, setSize] = useState<{ width: number; height: number }>()
  const [x, y, width, height] = frame.region || [0, 0, size?.width || 1, size?.height || 1]
  const target = frame.highlight
  const fraction = (value: number, total: number) => `${100 * value / total}%`
  // Both the preview and its outline use the same source-pixel rectangle.
  // Opening the link always shows the unmodified original file.
  const fits = size && x + width <= size.width && y + height <= size.height
  return (
    <span className="relative block max-w-full overflow-hidden rounded-lg ring-1 ring-slate-200"
      style={fits ? {
        width: `min(${width}px, ${45 * width / height}vh)`, aspectRatio: `${width} / ${height}`,
      } : undefined}>
      <img src={frame.src} alt={alt} onError={onError}
        onLoad={({ currentTarget }) => setSize({ width: currentTarget.naturalWidth, height: currentTarget.naturalHeight })}
        className={fits ? 'absolute block h-auto max-w-none' : 'block max-h-[45vh] max-w-full'}
        style={fits ? {
          width: fraction(size.width, width), left: fraction(-x, width), top: fraction(-y, height),
        } : undefined} />
      {fits && target && (
        <span aria-hidden="true" className="pointer-events-none absolute rounded-md outline outline-2 outline-offset-1 outline-orange-600"
          style={{
            left: fraction(target[0] - x, width), top: fraction(target[1] - y, height),
            width: fraction(target[2], width), height: fraction(target[3], height),
          }} />
      )}
    </span>
  )
}

type GuideLink = { title: string; open: () => void }

export default function GuideTaskCard({ task, onWalk, previous, next }: {
  task: GuideDemoTask
  onWalk?: () => void
  previous?: GuideLink
  next?: GuideLink
}) {
  const [step, setStep] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [broken, setBroken] = useState(false)
  const frame = task.visual?.frames[step]
  const last = task.steps.length - 1
  const marked = frame?.highlight || frame?.src.startsWith('/guide/customers/')
  const go = (index: number) => { setStep(index); setPlaying(false) }

  useEffect(() => { setBroken(false) }, [step])
  useEffect(() => {
    if (!playing) return
    if (step === last) { setPlaying(false); return }
    const timer = window.setTimeout(() => setStep(step + 1), Math.max(5000, task.steps[step].length * 200))
    return () => window.clearTimeout(timer)
  }, [playing, step, task, last])

  return (
    <article>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex-1 basis-64">
          <h3 className="text-xl font-bold text-slate-950">{task.title}</h3>
          <p className="mt-1 text-sm leading-6 text-slate-600">{task.useCase}</p>
        </div>
        {onWalk && <button type="button" className="rounded-lg bg-blue-600 px-[1rem] py-2.5 text-sm font-semibold text-white hover:bg-blue-700" onClick={onWalk}>带我操作 →</button>}
      </div>
      {task.prerequisite && <p className="mt-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{task.prerequisite}</p>}
      <section className="mt-5 overflow-hidden rounded-2xl border border-slate-200 bg-white">
        <div className="flex items-center gap-2 border-b border-slate-100 px-[1rem] py-3 sm:px-6">
          <span className="mr-1 whitespace-nowrap text-sm font-semibold text-blue-700">第 {step + 1} / {task.steps.length} 步</span>
          {task.steps.map((_, i) => <button key={i} aria-label={`第 ${i + 1} 步`} aria-current={step === i ? 'step' : undefined}
            onClick={() => go(i)} className="min-w-2 flex-1 py-3">
            <span className={`block h-1.5 rounded-full ${i <= step ? 'bg-blue-600' : 'bg-slate-200'}`} />
          </button>)}
          {last > 0 && <button className="ml-1 whitespace-nowrap text-sm text-blue-700 hover:underline" onClick={() => {
            if (step === last) setStep(0)
            setPlaying(!playing)
          }}>{playing ? '暂停' : step === last ? '重新播放' : '自动播放'}</button>}
        </div>
        <div className="px-[1rem] py-[1rem] sm:px-6">
          <p aria-live="polite" className="text-base font-semibold leading-7 text-slate-900">{task.steps[step]}</p>
          {frame && !broken && (
            <div className="mt-[1rem] rounded-xl bg-slate-50 px-2 py-[1rem] sm:px-5">
              <a href={frame.src} target="_blank" rel="noreferrer" onClick={() => setPlaying(false)} aria-label="在新标签页查看大图"
                className="group flex flex-col items-center gap-3">
                <GuideScreenshot key={frame.src} frame={frame} alt={`${task.title}，第 ${step + 1} 步的操作位置`} onError={() => setBroken(true)} />
                <span className="text-xs text-slate-600">{marked && '橙框标出操作位置 · '}<span className="text-blue-700 group-hover:underline">查看大图 ↗</span></span>
              </a>
            </div>
          )}
          <div className="mt-[1rem] flex flex-wrap items-center gap-2 text-sm">
            {step === 0 && previous && <button type="button" onClick={previous.open} title={previous.title}
              className="rounded-lg border border-blue-200 px-2 py-2 font-semibold text-blue-700 hover:bg-blue-50 sm:px-[1rem]">
              <span aria-hidden="true">← </span>上一条说明
            </button>}
            {step > 0 && <button type="button" onClick={() => go(step - 1)}
              className="rounded-lg border border-slate-300 px-2 py-2 sm:px-[1rem]">← 上一步</button>}
            <div className="ml-auto flex flex-wrap justify-end gap-2">
              {last > 0 && <button type="button" onClick={() => go(step === last ? 0 : step + 1)}
                className={`rounded-lg px-2 py-2 font-semibold sm:px-[1rem] ${step === last && next
                  ? 'border border-blue-200 text-blue-700 hover:bg-blue-50'
                  : 'bg-blue-600 text-white hover:bg-blue-700'}`}>
                {step === last ? '再看一遍' : '下一步 →'}
              </button>}
              {step === last && next && <button type="button" onClick={next.open} title={next.title}
                className="rounded-lg bg-blue-600 px-2 py-2 font-semibold text-white hover:bg-blue-700 sm:px-[1rem]">
                下一条说明<span aria-hidden="true"> →</span>
              </button>}
            </div>
          </div>
        </div>
      </section>
      <div className="mt-[1rem] rounded-xl bg-emerald-50 px-[1rem] py-3 text-sm leading-6 text-emerald-900"><strong className="mr-3">操作结果</strong>{task.result}</div>
      {task.question && <details className="mt-3 rounded-xl border border-slate-200 bg-white px-[1rem] py-3 text-sm">
        <summary className="cursor-pointer font-semibold text-slate-800">{task.question}</summary>
        <p className="mt-2 leading-6 text-slate-600">{task.answer}</p>
      </details>}
      <details className="mt-3 rounded-xl border border-slate-200 bg-white px-[1rem] py-3 text-sm">
        <summary className="cursor-pointer font-semibold text-slate-800">查看全部步骤</summary>
        <ol>{task.steps.map((text, index) => <li key={index}>
          <button className="mt-3 text-left leading-6 text-blue-700 hover:underline" onClick={e => { go(index); e.currentTarget.closest('article')?.scrollIntoView({ block: 'start' }) }}>{index + 1}. {text}</button>
        </li>)}</ol>
      </details>
    </article>
  )
}
