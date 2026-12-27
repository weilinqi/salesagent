import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import api, { type TodayBriefs } from '../../api/briefs'

export function deliveryMessage(today: TodayBriefs) {
  const entries = Object.entries(today.delivery || {})
  const messages = []
  const group = (state: string) => entries.filter(([, value]) => value === state).map(([name]) => name).join('、')
  if (group('pending') || group('running')) messages.push('正在更新订阅，完成后会自动显示。')
  if (group('scheduled')) messages.push('北京时间 8:30 开始推送。')
  if (group('disabled')) messages.push('后台自动推送已关闭，可手动刷新。')
  if (group('empty')) messages.push(group('empty') + '近 48 小时没有匹配新闻，可调整关键词。')
  if (group('failed')) messages.push(group('failed') + '暂时无法获取新闻，请稍后重试。')
  return messages.join(' ')
}

export function useTodayBriefs() {
  const [today, setToday] = useState<TodayBriefs>()
  const [error, setError] = useState(false)
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    let active = true
    let timer: ReturnType<typeof setTimeout>
    const update = async () => {
      let delay = 60000
      try {
        const result = await api.getToday()
        if (!active) return
        setToday(result)
        setError(false)
        if (Object.values(result.delivery || {}).some(value => value === 'pending' || value === 'running')) delay = 5000
      } catch {
        if (active) setError(true)
      }
      if (active) timer = setTimeout(update, delay)
    }
    void update()
    const reload = () => { if (!document.hidden) setRevision(value => value + 1) }
    document.addEventListener('visibilitychange', reload)
    window.addEventListener('briefs-read', reload)
    return () => {
      active = false
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', reload)
      window.removeEventListener('briefs-read', reload)
    }
  }, [revision])
  return { today, error, reloadToday: () => setRevision(value => value + 1) }
}

export default function DailyBriefPanel() {
  const { today, error } = useTodayBriefs()
  if (!today && !error) return null
  const list = Object.values(today?.industries || {}).flat()
  const message = error ? '简报暂时无法加载，请稍后刷新。' : today && deliveryMessage(today)
  return <section aria-label="今日行业简报" className="rounded-xl bg-white p-5 shadow-sm">
    <div className="flex flex-wrap items-center gap-3">
      <h2 className="text-lg font-semibold text-gray-900">今日行业简报</h2>
      {!!today?.unread_count && <span className="rounded-full bg-red-50 px-2.5 py-1 text-xs font-medium text-red-700">{today.unread_count} 条未读通知</span>}
      <Link to="/briefs" className="ml-auto text-sm font-medium text-primary">{list.length ? '查看全部 ' + list.length + ' 份 →' : '管理订阅 →'}</Link>
    </div>
    <div className="divide-y divide-gray-100">
      {list.slice(0, 3).map(b => <Link key={b.id} to={'/briefs/' + b.id} className="flex items-center gap-3 py-3 text-sm hover:text-primary">
        <span className="shrink-0 rounded-md bg-blue-50 px-2 py-1 text-xs text-blue-800">{b.industry}</span>
        <span className="min-w-0 flex-1 truncate">{b.headline || b.title}</span>
        <span className="shrink-0 text-xs text-gray-500">{b.item_count} 条</span>
      </Link>)}
    </div>
    {message && <p role="status" className="mt-2 text-sm text-gray-600">{message}</p>}
    {!message && !list.length && <p className="mt-2 text-sm text-gray-500">{today?.subscribed ? '今天还没有可读的简报，可去简报页刷新。' : '订阅关注的行业，每天早上 8:30 在这里查看更新。'}</p>}
  </section>
}
