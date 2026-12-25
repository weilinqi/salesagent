import { useEffect, useState } from 'react'
import type { GuideDemoTask } from '../../data/guideDemos'

const hints: Record<string, string> = {
  organized: '归列完成后，请向右滚动核对目标列。',
  tables: '请先上传表格，等工作表名称出现后再选择。',
  locate: '“定位”只在表中有黄色待确认项时出现。如果没有，可以结束引导。',
  duplicates: '先展开“整理重复字段”。若未列出重复值，这张表暂时无需查重。',
  pick: '请先展开“整理重复字段”。只有尚可提取的字段才会出现。',
  apply: '请先勾选要整理的字段，再查看归列按钮。',
  pending: '请先点“定位”。如果已全部核对，可以结束引导。',
  return: '如果已自动回到原表，可以直接结束引导。',
  clear: '先执行搜索或筛选，才会显示“清除”。',
  'new-cell': '新增后会自动定位到第一格。若已添加，请勿重复点击。',
  'archive-pdf': '请先打开回访档案，并检查筛选条件是否有匹配结果。',
}
const selectors: Record<string, string> = {
  'new-cell': '[data-guide="new-row"] textarea',
  grid: '[data-guide="grid"] tbody textarea',
  headers: '[data-guide="headers"] button[title="点击修改列名"]',
  filters: '[data-guide="filters"] select',
  pick: '[data-guide="pick"] label',
}

export default function GuideWalkthrough({ task, onBack, onClose }: {
  task: GuideDemoTask; onBack: () => void; onClose: () => void
}) {
  const [index, setIndex] = useState(() => {
    const first = task.targets?.[0]
    if (first === 'organizer' && document.querySelector('[data-guide="organizer"][aria-expanded="true"]')) return 1
    if (first === 'archive' && document.querySelector('[data-guide="source"]')) return 1
    if (first === 'locate' && document.querySelector('[data-guide="pending"]')) return 1
    return 0
  })
  const [found, setFound] = useState(false)
  const [top, setTop] = useState(false)
  const key = task.targets?.[index] || ''
  const last = index === task.steps.length - 1

  useEffect(() => {
    let current: HTMLElement | null = null
    const position = () => {
      if (!current) return
      const rect = current.getBoundingClientRect()
      setTop(rect.bottom > window.innerHeight - 225 && rect.top > window.innerHeight / 2)
    }
    const locate = () => {
      const next = document.querySelector<HTMLElement>(selectors[key] || `[data-guide="${key}"]`)
      if (next === current && current) return
      current?.removeAttribute('data-guide-active')
      current = next
      setFound(!!current)
      if (!current) return
      current.setAttribute('data-guide-active', '')
      current.scrollIntoView({ block: 'center', inline: 'nearest' })
      position()
    }
    // Wait for asynchronously loaded rows and optional panels. The guide
    // never submits a form, edits a cell or confirms an operation itself.
    locate()
    const observer = new MutationObserver(locate)
    observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['data-guide'] })
    const advance = (event: MouseEvent) => {
      if (!current || last || !(event.target instanceof Element) || !current.contains(event.target) || !event.target.closest('button')) return
      if (['row', 'column', 'organizer', 'locate', 'archive', 'submit', 'duplicates', 'apply'].includes(key)) {
        setIndex(index + 1)
      }
    }
    document.addEventListener('click', advance, true)
    window.addEventListener('scroll', position, true)
    window.addEventListener('resize', position)
    return () => {
      current?.removeAttribute('data-guide-active')
      observer.disconnect()
      document.removeEventListener('click', advance, true)
      window.removeEventListener('scroll', position, true)
      window.removeEventListener('resize', position)
    }
  }, [key, last, index])

  return (
    <aside aria-label="操作引导" className={`fixed inset-x-3 z-50 mx-auto max-h-[46vh] max-w-lg overflow-y-auto rounded-2xl border border-blue-200 bg-white p-[1rem] text-sm shadow-2xl ${top ? 'top-3' : 'bottom-3'}`}>
      <div className="flex items-center justify-between gap-3">
        <strong className="text-blue-700">{task.title} · {index + 1} / {task.steps.length}</strong>
        <button className="shrink-0 text-gray-600 hover:underline" onClick={onClose}>退出引导</button>
      </div>
      <div aria-live="polite">
        <p className="my-2 leading-6 text-gray-900">{task.steps[index]}</p>
        {!found && <p className="mb-2 text-amber-800">{hints[key] || '请先打开相应的客户表格或面板。'}</p>}
      </div>
      <div className="flex items-center gap-3">
        <button className="mr-auto text-blue-700" onClick={onBack}>返回图解</button>
        <button className="disabled:opacity-40" disabled={!index} onClick={() => setIndex(index - 1)}>上一步</button>
        <button className="rounded-lg bg-blue-600 px-[1rem] py-2 font-medium text-white" onClick={() => last ? onClose() : setIndex(index + 1)}>{last ? '结束引导' : '下一步'}</button>
      </div>
    </aside>
  )
}
