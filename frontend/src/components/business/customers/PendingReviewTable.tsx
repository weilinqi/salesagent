import { useCallback, useEffect, useRef, useState } from 'react'
import customerTableApi from '../../../api/customerTables'
import type { CustomerRow, CustomerTableDetail, UncertainItem } from '../../../api/customerTables'

const PAGE_SIZE = 5

export default function PendingReviewTable({ tableId, onClose, onChanged }: {
  tableId: string
  onClose: () => void
  onChanged: (detail: CustomerTableDetail) => void
}) {
  const [data, setData] = useState<CustomerTableDetail | null>(null)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const generation = useRef(0)
  const mounted = useRef(true)
  const callbacks = useRef({ onClose, onChanged })
  callbacks.current = { onClose, onChanged }

  const load = useCallback(async (target: number, notify = false) => {
    const version = ++generation.current
    setLoading(true)
    setError('')
    try {
      // This filter is independent of the main table's page and search.
      const next = await customerTableApi.getTable(tableId, target, PAGE_SIZE, '', true)
      if (version !== generation.current || !mounted.current) return
      setData(next)
      setPage(next.page)
      if (notify) callbacks.current.onChanged(next)
      if (next.total === 0) callbacks.current.onClose()
    } catch (requestError: any) {
      if (version === generation.current && mounted.current) setError(requestError?.response?.data?.detail || '待确认内容加载失败，请重试。')
    } finally {
      if (version === generation.current && mounted.current) setLoading(false)
    }
  }, [tableId])

  useEffect(() => {
    mounted.current = true
    void load(1)
    return () => { mounted.current = false; generation.current++ }
  }, [load])

  const confirm = async (row?: CustomerRow, item?: UncertainItem) => {
    if (busy || loading) return
    if (!row && !window.confirm(`确定确认这张表全部 ${data?.uncertain_count || 0} 项待确认内容吗？客户记录会保留。`)) return
    setBusy(true)
    setError('')
    const version = generation.current
    try {
      if (row) await customerTableApi.updateRow(tableId, row.id, item ? { confirm_items: [{ column_key: item.column_key, label: item.label, value: item.value }] } : { confirm_all: true })
      else {
        const result = await customerTableApi.confirmAllUncertain(tableId)
        if (version !== generation.current || !mounted.current) return
        if (result.remaining_count === 0 && data) {
          callbacks.current.onChanged({ ...data, rows: [], total: 0, page: 1, uncertain_count: 0 })
          callbacks.current.onClose()
          return
        }
      }
      if (version !== generation.current || !mounted.current) return
      await load(page, true)
    } catch (requestError: any) {
      if (version === generation.current && mounted.current) setError(requestError?.response?.data?.detail || '确认失败，请重试；该记录仍保留在待确认表中。')
    } finally {
      if (mounted.current) setBusy(false)
    }
  }

  const disabled = busy || loading
  const pages = Math.max(1, Math.ceil((data?.total || 0) / PAGE_SIZE))
  const first = data?.total ? (page - 1) * PAGE_SIZE + 1 : 0
  const last = Math.min(page * PAGE_SIZE, data?.total || 0)

  return <section aria-label="待确认客户子表" aria-busy={disabled} className="m-4 overflow-hidden rounded-xl border-2 border-amber-300 bg-white shadow-sm">
    <header className="flex flex-wrap items-start justify-between gap-3 border-b border-amber-200 bg-amber-50 px-4 py-4">
      <div>
        <h3 className="font-semibold text-amber-950">待确认内容定位</h3>
        <p className="mt-1 text-sm text-amber-900">仅显示含待确认内容的客户，沿用原表顺序和序号。确认后记录会从此子表移出，原表信息保留。</p>
        <p role="status" className="mt-1 text-xs text-amber-800">{loading ? '正在定位整张表的待确认内容…' : `共 ${data?.total || 0} 条客户记录，${data?.uncertain_count || 0} 项待确认内容`}</p>
      </div>
      <div className="flex shrink-0 flex-wrap gap-2">
        <button type="button" disabled={disabled || !data?.total} onClick={() => { void confirm() }} className="rounded-lg bg-amber-600 px-3 py-2 text-sm font-semibold text-white hover:bg-amber-700 disabled:opacity-50">{busy ? '正在确认…' : '批量确认全部待确认内容'}</button>
        <button type="button" disabled={busy} data-guide="return" onClick={onClose} className="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm text-gray-700 disabled:opacity-50">返回原表</button>
      </div>
    </header>
    {error && <div role="alert" className="flex items-center justify-between gap-3 border-b border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"><span>{error}</span><button type="button" disabled={disabled} onClick={() => { void load(page, true) }} className="shrink-0 font-semibold underline">重新加载</button></div>}
    <div className="max-h-[65vh] overflow-auto" tabIndex={0} aria-label="待确认客户信息，可上下左右滚动">
      <table className="w-max min-w-full table-fixed border-collapse text-left text-sm">
        <colgroup>
          <col style={{ width: 88 }} />
          {(data?.columns || []).map(column => <col key={column.key} style={{ width: /备注|需求|记录|说明/.test(column.label) ? 320 : 184 }} />)}
          <col style={{ width: 320 }} />
        </colgroup>
        <thead className="sticky top-0 z-20 bg-gray-100"><tr>
          <th className="sticky left-0 z-30 min-w-[88px] whitespace-nowrap border-b border-r border-gray-200 bg-gray-100 px-3 py-3 text-center">原序号</th>
          {(data?.columns || []).map(column => <th key={column.key} className="border-b border-r border-gray-200 px-3 py-3 align-top font-semibold text-gray-800">{column.label}</th>)}
          <th className="sticky right-0 z-30 border-b border-l border-amber-300 bg-amber-100 px-3 py-3 font-semibold text-amber-950">待确认内容</th>
        </tr></thead>
        <tbody className={disabled ? 'opacity-60' : ''}>
          {data?.rows.map(row => <tr key={row.id} className="border-b border-gray-200">
            <th scope="row" className="sticky left-0 z-10 border-r border-gray-200 bg-white px-3 py-3 align-top text-center font-normal text-gray-500">{row.position}</th>
            {data.columns.map(column => {
              const pending = row.uncertain.some(item => !item.reviewed && item.column_key === column.key)
              return <td key={column.key} className={`max-w-[320px] whitespace-pre-wrap break-words border-r border-gray-200 px-3 py-3 align-top leading-6 ${pending ? 'bg-amber-50 text-amber-950' : 'text-gray-800'}`}>{row.cells[column.key] || <span className="text-gray-300">—</span>}</td>
            })}
            <td className="sticky right-0 z-10 border-l border-amber-200 bg-amber-50 p-2 align-top">
              <div className="w-[300px] space-y-2">
                {row.uncertain.filter(item => !item.reviewed).map((item, index) => <div key={`${item.column_key}:${index}`} className="rounded-lg border border-amber-200 bg-white px-3 py-2 text-amber-950">
                  <div className="flex items-start justify-between gap-3"><span className="min-w-0 break-words font-semibold">{item.label}</span><button type="button" disabled={disabled} data-guide="pending" aria-label={`确认原序号${row.position}的${item.label}`} onClick={() => { void confirm(row, item) }} className="shrink-0 rounded border border-amber-300 bg-amber-50 px-2 py-1 text-xs font-medium disabled:opacity-50">确认</button></div>
                  <p className="mt-1 whitespace-pre-wrap break-words leading-6">{item.value}</p>
                  <p className="mt-1 break-words text-xs text-amber-800">{item.reason}</p>
                </div>)}
                {row.uncertain.filter(item => !item.reviewed).length > 1 && <button type="button" disabled={disabled} aria-label={`确认原序号${row.position}的全部内容`} onClick={() => { void confirm(row) }} className="w-full rounded-lg border border-amber-300 bg-white px-3 py-2 text-xs font-semibold text-amber-950 disabled:opacity-50">确认本行全部内容</button>}
              </div>
            </td>
          </tr>)}
          {!data?.rows.length && <tr><td colSpan={(data?.columns.length || 0) + 2} className="px-4 py-12 text-center text-gray-500">{loading ? '正在加载…' : '待确认内容已全部处理。'}</td></tr>}
        </tbody>
      </table>
    </div>
    <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-amber-200 px-4 py-3 text-sm">
      <p className="text-gray-600">第 {first}-{last} 条，共 {data?.total || 0} 条待确认客户 · 每页 5 条</p>
      <div className="flex items-center gap-3"><button type="button" disabled={disabled || page <= 1} onClick={() => { void load(page - 1) }} className="rounded-lg border px-3 py-1.5 disabled:opacity-40">上一页</button><span className="text-gray-600">{page} / {pages}</span><button type="button" disabled={disabled || page >= pages} onClick={() => { void load(page + 1) }} className="rounded-lg border px-3 py-1.5 disabled:opacity-40">下一页</button></div>
    </footer>
  </section>
}
