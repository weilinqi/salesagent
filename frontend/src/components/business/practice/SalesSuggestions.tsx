import { useEffect, useRef, useState } from 'react'
import axios from 'axios'
import type { Background, PreparationProfile } from './CustomerPreparation'

type SuggestionItem = { title: string; speech: string }

function localSuggestions(trainingMode: 'full' | 'rejection' | 'price_objection' | 'follow_up', profile: PreparationProfile): SuggestionItem[] {
  if (trainingMode === 'price_objection') {
    const brandA = profile.price_brand_a
    const brandB = profile.price_brand_b
    const aspect = profile.price_comparison_aspect || '价格'
    return [
      { title: '先问清比较对象', speech: brandA && brandB
        ? `您说${brandA}比${brandB}贵，主要是${aspect}上的差距，还是课程内容也不一样？`
        : `您提到价格方面有顾虑，方便说说主要在和哪个方案比较、差在哪一项吗？` },
      { title: '确认最在意的结果', speech: '除了费用，这门课达到什么效果会让您觉得值得？' },
      { title: '拆开看费用', speech: `如果把${aspect}和包含的服务分开看，您最想先确认哪一部分？` },
      { title: '了解预算范围', speech: '方便说说您目前大概希望把预算控制在什么范围吗？' },
      { title: '推进下一步', speech: '如果我把价格和包含内容逐项说明，您愿意再比较一次吗？' },
    ]
  }
  if (trainingMode === 'rejection') {
    return [
      { title: '先接住顾虑', speech: '我理解您现在暂时不考虑，您最担心的是哪一方面？' },
      { title: '确认原因', speech: '是预算、效果还是之前的体验让您有顾虑？' },
      { title: '不急着成交', speech: '今天不急着做决定，我只想先确认您真正担心的问题。' },
      { title: '留一个下一步', speech: '如果我补充一份更有针对性的资料，您愿意再看看吗？' },
    ]
  }
  if (trainingMode === 'follow_up') {
    const customer = profile.customer_name || profile.organization || '您'
    const progress = profile.current_progress || profile.needs || '上次沟通后的情况'
    const expectation = profile.follow_up_expectation || profile.goal || '确认下一步安排'
    return [
      { title: '自然接续上次沟通', speech: `${customer}，您好，想跟进一下我们上次沟通的情况，现在方便聊两分钟吗？` },
      { title: '确认最新进度', speech: `上次您提到${progress}，这段时间有没有新的变化？` },
      { title: '核对当前顾虑', speech: '目前还有哪些问题或顾虑，您希望我优先补充说明？' },
      { title: '约定明确下一步', speech: `如果这次先把${expectation}确认下来，您觉得下一步怎样安排最合适？` },
    ]
  }
  const product = profile.product || '这个方案'
  const who = /家长|妈妈|爸爸|父亲|母亲/.test(profile.target) ? '孩子' : '你'
  if (/英语/.test(profile.subject || product)) return [
    { title: '只说英语基础弱时', speech: `最近一次英语作业，${who}在哪道题上花的时间最长？` },
    { title: '提到阅读丢分时', speech: '读那篇文章时，是生词多，还是单词认识却找不到答案的依据？' },
    { title: '担心背了又忘时', speech: `把刚背过的词放进新句子里，${who}还能认出来吗？` },
    { title: '想知道怎么补时', speech: '方便挑一道最近的错题，一起看看从哪一步开始练吗？' },
  ]
  if (profile.grade || profile.subject) return [
    { title: '希望提高成绩时', speech: `最近一次做${profile.subject || product}作业，${who}在哪一步需要帮助？` },
    { title: '提到听懂却不会做时', speech: '换一道类似的题，最难的是想起方法，还是把过程写出来？' },
    { title: '担心时间不够时', speech: `一周里，${who}哪段时间练习最不容易影响休息？` },
    { title: '讨论下一步时', speech: '我们先选一道有代表性的题，把卡住的步骤找出来，可以吗？' },
  ]
  return [
    { title: '了解当前情况', speech: `您现在对${product}最想先了解哪一方面？` },
    { title: '确认目标', speech: `您希望这次使用${product}后，最重要的变化是什么？` },
    { title: '了解顾虑', speech: '目前还有哪些因素会让您犹豫？' },
    { title: '推进下一步', speech: '如果我把关键信息说明清楚，您愿意继续了解吗？' },
  ]
}

export default function SalesSuggestions({ profile, background, onItems, trainingMode = 'full' }: { trainingMode?: 'full' | 'rejection' | 'price_objection' | 'follow_up'; profile: PreparationProfile; background?: Background; onItems?: (scripts: string[]) => void }) {
  const [items, setItems] = useState<SuggestionItem[]>(() => localSuggestions(trainingMode, profile))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(1)
  const reportItems = useRef(onItems)
  reportItems.current = onItems
  useEffect(() => { reportItems.current?.(items.map(item => item.speech)) }, [items])
  const history = useRef<SuggestionItem[]>([])
  // Refresh once when school evidence arrives, without restarting for the later digest.
  const evidenceKey = JSON.stringify(background?.education_sections?.filter(s => s.source) || [])
  const payload = JSON.stringify({ training_mode: trainingMode, profile })
  useEffect(() => {
    const controller = new AbortController()
    setBusy(true); setError('')
    const timer = setTimeout(async () => {
      try {
        const { data } = await axios.post('/api/v1/practice/preparation/suggestions',
          { ...JSON.parse(payload), background: background || {}, previous: history.current },
          { signal: controller.signal, timeout: 9500 })
        if (controller.signal.aborted) return
        if (data.fallback || !Array.isArray(data.items) || !data.items.length ||
          data.items.some((item: SuggestionItem) => !item || typeof item.title !== 'string' || typeof item.speech !== 'string')) {
          setError('暂未生成新话术，可继续使用下方示例。')
          return
        }
        const next = data.items.slice(0, 5)
        setItems(next)
        history.current = [...history.current, ...next].slice(-30)
      } catch (err) {
        if (controller.signal.aborted) return
        setError(axios.isAxiosError(err) && err.response?.status === 401
          ? '登录已过期，请重新登录。' : 'AI 暂时不可用，可继续使用下方示例。')
      } finally {
        if (!controller.signal.aborted) setBusy(false)
      }
    }, attempt === 1 ? 650 : 0)
    return () => { clearTimeout(timer); controller.abort() }
  }, [payload, attempt, evidenceKey])
  return <section aria-label="场景参考话术" className="space-y-3 pt-4">
    <h3 className="font-medium text-gray-900">这个场景，可以怎么聊</h3>
    {busy && <p role="status" className="text-sm text-gray-500">正在准备场景话术…</p>}
    {error && <div role="alert" className="text-sm text-amber-700">{error} <button type="button" onClick={() => setAttempt(n => n + 1)} className="underline">重新生成</button></div>}
    <div className="grid gap-3 sm:grid-cols-2">{items.map((item, i) => <article key={i} className="rounded-3xl rounded-bl-md border border-blue-200/60 bg-blue-50/40 p-4 backdrop-blur-sm">
      <h4 className="text-sm font-semibold text-blue-900">{item.title}</h4>
      <p className="mt-2 text-sm leading-relaxed text-gray-800">{item.speech}</p>
    </article>)}</div>
    <button type="button" disabled={busy} onClick={() => setAttempt(n => n + 1)} className="rounded-full border border-blue-200 px-3 py-1 text-xs text-blue-700 disabled:opacity-50">{busy ? '正在生成…' : '更多角度'}</button>
  </section>
}
