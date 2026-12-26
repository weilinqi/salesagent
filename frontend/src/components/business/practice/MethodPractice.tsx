import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { Method, ReviewTurn } from '../../../api/methods'

export function DrillLink({ book, goal, scenario = '' }: { book: string; goal: string; scenario?: string }) {
  const mode = book === 'customer_success' ? 'follow_up' : book === 'negotiation' ? 'price_objection' : book === 'emotional' ? 'rejection' : 'full'
  const draft = { customer_name: '模拟家长', target: '学生家长', goal, needs: scenario,
    ...(mode === 'follow_up' ? { history_summary: scenario, follow_up_expectation: goal } : {}),
    ...(mode === 'price_objection' ? { price_concern: scenario, price_comparison_aspect: '课时、班型和服务' } : {}) }
  return <Link className="font-medium text-blue-700 hover:underline" to="/practice"
    state={{ selectionReturn: { trainingMode: mode, draft } }}>进入专项对练 →</Link>
}

export function MethodCard({ method }: { method: Method }) {
  const [status, setStatus] = useState('')
  const contact = method.contact
  return <section className="space-y-2 rounded-xl border border-blue-200 bg-blue-50 p-4 text-sm leading-6 text-slate-800">
    <strong className="text-blue-900">{method.opening ? '建议开场' : '建议回复'} · {method.book_title}</strong>
    <p>{method.opening || method.reply}</p>
    {method.question && <p>下一问 · {method.question}</p>}
    {contact && <p>{contact.is_renewal ? '续费' : '跟进'} · {contact.next_action}{contact.next_contact}</p>}
    <details><summary className="cursor-pointer text-blue-800">为什么这样说</summary>
      <p>{method.why}</p>
      {!!method.alternatives?.length && <p>补充参考 · {method.alternatives.join('、')}</p>}
      <p>价格、优惠、退费、师资和学习成果待核实，以机构确认的资料为准。</p>
    </details>
    {!method.opening && <div className="flex flex-wrap items-center gap-4">
      <button className="rounded-lg bg-blue-700 px-3 py-1 text-white" onClick={async () => {
        try { await navigator.clipboard.writeText(method.reply); setStatus('已复制') }
        catch { setStatus('请手动选择上方回复复制') }
      }}>复制回复</button>
      <DrillLink book={method.book_id} goal={method.why} scenario={method.scenario} />
      <span role="status">{status}</span>
    </div>}
  </section>
}

function Retry({ turn }: { turn: ReviewTurn }) {
  const [answer, setAnswer] = useState('')
  const [compare, setCompare] = useState(false)
  return <article className="mb-4 space-y-2 rounded-xl border bg-white p-4 text-sm leading-6">
    <strong>第 {turn.round} 回合 · {turn.book_title}</strong>
    {turn.goal && <p className="text-slate-500">训练目标 · {turn.goal}</p>}
    {turn.parent && <p>家长 · {turn.parent}</p>}
    <p>原话 · {turn.original}</p>
    <p>{turn.advice}</p>
    <details><summary className="cursor-pointer text-blue-700">查看示例</summary>{turn.replacement}</details>
    <details><summary className="cursor-pointer font-medium text-blue-700">重练这一回合</summary>
      <textarea className="my-2 w-full rounded-lg border p-2" aria-label="重新回复" placeholder="再试一次，你会怎么说？"
        value={answer} onChange={e => { setAnswer(e.target.value); setCompare(false) }} />
      <button disabled={!answer.trim()} className="text-blue-700 disabled:opacity-40" onClick={() => setCompare(true)}>对照示例</button>
      {compare && <p className="mt-2 rounded-lg bg-blue-50 p-3">参考回复 · {turn.replacement}</p>}
    </details>
  </article>
}

export function ReviewTurns({ turns }: { turns?: ReviewTurn[] }) {
  return turns?.length ? <section><h2 className="mb-3 font-semibold">关键回合</h2>
    {turns.map(turn => <Retry key={turn.round} turn={turn} />)}</section> : null
}
