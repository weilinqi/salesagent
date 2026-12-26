import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import customerTableApi from '../../../api/customerTables'
import type { CustomerTableSummary, FollowUpArchiveItem, FollowUpArchiveResponse } from '../../../api/customerTables'

function dateLabel(value?: string | null) {
  if (!value) return '暂无回访记录'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  })
}

type ArchiveStatus = 'all' | 'practiced' | 'unpracticed'

function formatChineseDate(value: string) {
  if (!value) return ''
  const [year, month, day] = value.split('-')
  return year && month && day ? `${year}年/${month}月/${day}日` : value
}

function normalizeDateInput(value: string) {
  const match = value.trim().match(/^(\d{4})\D+(\d{1,2})\D+(\d{1,2})(?:\D*)$/)
  if (!match) return ''
  const [, year, rawMonth, rawDay] = match
  const month = Number(rawMonth)
  const day = Number(rawDay)
  const candidate = `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`
  const parsed = new Date(`${candidate}T00:00:00`)
  return Number.isNaN(parsed.getTime()) || parsed.getFullYear() !== Number(year) || parsed.getMonth() + 1 !== month || parsed.getDate() !== day ? '' : candidate
}

function ArchiveDateInput({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  const nativeDateRef = useRef<HTMLInputElement>(null)
  const [text, setText] = useState(() => formatChineseDate(value))
  useEffect(() => { setText(formatChineseDate(value)) }, [value])

  const commit = () => {
    if (!text.trim()) { onChange(''); return }
    const normalized = normalizeDateInput(text)
    if (normalized) onChange(normalized)
    else setText(formatChineseDate(value))
  }
  const openPicker = () => {
    const input = nativeDateRef.current as (HTMLInputElement & { showPicker?: () => void }) | null
    if (!input) return
    if (input.showPicker) input.showPicker()
    else { input.focus(); input.click() }
  }

  return <label className="flex items-center gap-2 rounded-lg border border-gray-300 bg-white px-3">
    <span className="shrink-0 text-xs text-gray-500">{label}</span>
    <input aria-label={`${label}日期`} value={text} onChange={event => setText(event.target.value)} onBlur={commit} onKeyDown={event => { if (event.key === 'Enter') event.currentTarget.blur() }} placeholder="年/月/日" inputMode="numeric" className="min-w-0 flex-1 bg-transparent py-2.5 text-sm outline-none placeholder:text-gray-400" />
    <button type="button" onClick={openPicker} className="shrink-0 rounded p-1 text-gray-700 hover:bg-gray-100" aria-label={`选择${label}日期`} title={`选择${label}日期`}><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" className="h-4 w-4" strokeWidth={2}><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M16 3v4M8 3v4M3 10h18M8 14h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01" strokeLinecap="round" /></svg></button>
    <input ref={nativeDateRef} aria-hidden="true" tabIndex={-1} type="date" value={value} onChange={event => onChange(event.target.value)} className="sr-only" />
  </label>
}

export default function FollowUpArchive({ onBack, initialTableId = '' }: { onBack: () => void; initialTableId?: string }) {
  const [tableId, setTableId] = useState(initialTableId)
  const [keyword, setKeyword] = useState('')
  const [submittedKeyword, setSubmittedKeyword] = useState('')
  const [grade, setGrade] = useState('')
  const [archiveStatus, setArchiveStatus] = useState<ArchiveStatus>('all')
  const [followUpFrom, setFollowUpFrom] = useState('')
  const [followUpTo, setFollowUpTo] = useState('')
  const [data, setData] = useState<FollowUpArchiveResponse | null>(null)
  const [tableOptions, setTableOptions] = useState<CustomerTableSummary[]>([])
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [opening, setOpening] = useState<string | null>(null)
  const [pdfUrl, setPdfUrl] = useState('')
  const [pdfTitle, setPdfTitle] = useState('')
  const loadGeneration = useRef(0)

  const load = useCallback(async (targetPage: number) => {
    const generation = ++loadGeneration.current
    setLoading(true)
    setError('')
    try {
      const next = await customerTableApi.getFollowUpArchives({
        tableId,
        keyword: submittedKeyword,
        grade,
        archiveStatus,
        followUpFrom,
        followUpTo,
        page: targetPage,
        pageSize: 15,
      })
      if (generation !== loadGeneration.current) return
      setData(next)
      setTableOptions(next.available_tables || [])
      setPage(targetPage)
    } catch (requestError: any) {
      if (generation === loadGeneration.current) setError(requestError?.response?.data?.detail || '回访档案暂时无法加载，请稍后重试。')
    } finally {
      if (generation === loadGeneration.current) setLoading(false)
    }
  }, [tableId, archiveStatus, followUpFrom, followUpTo, grade, submittedKeyword])

  useEffect(() => { void load(1); return () => { loadGeneration.current++ } }, [load])
  useEffect(() => () => { if (pdfUrl) URL.revokeObjectURL(pdfUrl) }, [pdfUrl])

  const openPdf = async (item: FollowUpArchiveItem) => {
    const key = `${item.table_id}:${item.row_id}`
    setOpening(key)
    setError('')
    try {
      const blob = await customerTableApi.getFollowUpArchivePdf(item.table_id, item.row_id)
      const nextUrl = URL.createObjectURL(new Blob([blob], { type: 'application/pdf' }))
      setPdfUrl(current => {
        if (current) URL.revokeObjectURL(current)
        return nextUrl
      })
      setPdfTitle(item.archive_type === 'memo' ? `${item.customer_name} · 回访纪要` : `${item.customer_name} · 回访建议`)
    } catch (requestError: any) {
      setError(requestError?.response?.data?.detail || 'PDF 暂时无法生成，请稍后重试。')
    } finally {
      setOpening(null)
    }
  }

  const closePdf = () => {
    setPdfUrl(current => {
      if (current) URL.revokeObjectURL(current)
      return ''
    })
    setPdfTitle('')
  }

  const submitSearch = (event: FormEvent) => {
    event.preventDefault()
    setSubmittedKeyword(keyword.trim())
  }

  const pageCount = Math.max(1, Math.ceil((data?.total || 0) / (data?.page_size || 15)))
  const start = data?.total ? (page - 1) * (data?.page_size || 15) + 1 : 0
  const end = Math.min(data?.total || 0, page * (data?.page_size || 15))

  return <section className="space-y-5">
    <div className="rounded-2xl border border-blue-100 bg-gradient-to-br from-blue-50 to-white p-5 shadow-sm">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-sm font-medium text-primary">客户经营 / 回访资料中心</p>
          <h2 className="mt-1 text-2xl font-bold text-gray-900">回访档案</h2>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-gray-600">汇总全部表格客户的回访对练纪要。已完成对练的客户可查看完整纪要；未开始的客户可先打开回访建议 PDF。</p>
        </div>
        <button type="button" onClick={onBack} className="shrink-0 rounded-lg border border-gray-300 bg-white px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50">← 返回客户表</button>
      </div>
      <form onSubmit={submitSearch} className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
        <label className="flex min-w-0 items-center gap-2 rounded-lg border border-indigo-200 bg-white px-3 sm:col-span-2 xl:col-span-2">
          <span className="shrink-0 text-xs font-medium text-indigo-700">来源表格</span>
          <select data-guide="source" aria-label="按来源表格筛选客户" value={tableId} onChange={event => { setTableId(event.target.value); setGrade(''); setPage(1); setData(null) }} className="min-w-0 flex-1 bg-transparent py-2.5 text-sm text-gray-900 outline-none">
            <option value="">全部表格</option>
            {tableOptions.map(table => <option key={table.id} value={table.id}>{table.name}{table.source_sheet && table.source_sheet !== table.name ? ` · ${table.source_sheet}` : ''}（{table.row_count} 条）</option>)}
          </select>
        </label>
        <label className="sr-only" htmlFor="follow-up-archive-search">搜索客户</label>
        <input data-guide="archive-search" id="follow-up-archive-search" value={keyword} onChange={event => setKeyword(event.target.value)} placeholder="在所选表格内搜索姓名、电话、等级或学科" className="min-w-0 rounded-lg border border-gray-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/20 sm:col-span-2 xl:col-span-2" />
        <select value={grade} onChange={event => setGrade(event.target.value)} className="rounded-lg border border-gray-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-primary">
          <option value="">全部等级</option>
          {(data?.available_grades || []).map(value => <option key={value} value={value}>{value} 级</option>)}
        </select>
        <select value={archiveStatus} onChange={event => setArchiveStatus(event.target.value as ArchiveStatus)} className="rounded-lg border border-gray-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-primary">
          <option value="all">全部客户</option>
          <option value="practiced">已回访对练</option>
          <option value="unpracticed">尚未回访</option>
        </select>
        <div className="xl:col-span-2"><ArchiveDateInput label="回访从" value={followUpFrom} onChange={setFollowUpFrom} /></div>
        <div className="xl:col-span-2"><ArchiveDateInput label="回访至" value={followUpTo} onChange={setFollowUpTo} /></div>
        <button type="submit" className="rounded-lg bg-primary px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-700 sm:col-span-2 xl:col-span-2">搜索</button>
      </form>
    </div>

    {error && <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}

    <div className="overflow-hidden rounded-2xl border border-gray-200 bg-white shadow-sm">
      <div className="flex items-center justify-between gap-4 border-b border-gray-100 px-5 py-3">
        <p className="text-sm text-gray-600">{loading ? '正在检索档案…' : `显示 ${start}-${end} 条，共 ${data?.total || 0} 位客户`}</p>
        <p className="text-xs text-gray-400">PDF 仅汇总已保存的客户信息、资料搜索与对练结果</p>
      </div>
      <div className="overflow-x-auto">
        <table className="min-w-[780px] w-full text-left text-sm">
          <thead className="bg-gray-50 text-xs text-gray-500"><tr>
            <th className="px-5 py-3 font-medium">客户</th><th className="px-4 py-3 font-medium">等级／学科</th><th className="px-4 py-3 font-medium">来源表格</th><th className="px-4 py-3 font-medium">回访情况</th><th className="px-5 py-3 text-right font-medium">资料</th>
          </tr></thead>
          <tbody className="divide-y divide-gray-100">
            {!loading && !data?.items.length && <tr><td colSpan={5} className="px-5 py-16 text-center text-gray-500">没有符合条件的客户档案。</td></tr>}
            {data?.items.map(item => {
              const key = `${item.table_id}:${item.row_id}`
              const memo = item.archive_type === 'memo'
              return <tr key={key} className="hover:bg-blue-50/30">
                <td className="px-5 py-4"><p className="font-medium text-gray-900">{item.customer_name}</p><p className="mt-1 text-xs text-gray-500">{item.phone || '未填写联系电话'}</p></td>
                <td className="px-4 py-4 text-gray-700"><p>{item.grade ? `${item.grade} 级` : '等级未填写'}</p><p className="mt-1 text-xs text-gray-500">{item.subject || '学科／需求未填写'}</p></td>
                <td className="px-4 py-4 text-gray-600">{item.source_table}</td>
                <td className="px-4 py-4"><span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-medium ${memo ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-800'}`}>{memo ? `已完成 ${item.follow_up_count} 次回访对练` : '暂无回访记录'}</span><p className="mt-1 text-xs text-gray-500">{dateLabel(item.last_follow_up_at)}</p>
                  {item.advice && <details className="mt-2 text-xs leading-5">
                    <summary className="cursor-pointer text-blue-700">{item.advice.is_renewal ? '续费' : '跟进'}建议 · {item.advice.book_title}</summary>
                    <p>{item.advice.next_action}</p><p>{item.advice.next_contact}</p>
                  </details>}
                </td>
                <td className="px-5 py-4 text-right"><button type="button" data-guide="archive-pdf" onClick={() => void openPdf(item)} disabled={opening === key} className={`rounded-lg px-3 py-2 text-xs font-medium text-white disabled:opacity-60 ${memo ? 'bg-primary hover:bg-blue-700' : 'bg-amber-600 hover:bg-amber-700'}`}>{opening === key ? '正在生成…' : memo ? '查看回访纪要 PDF' : '查看回访建议 PDF'}</button></td>
              </tr>
            })}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-end gap-3 border-t border-gray-100 px-5 py-3 text-sm"><button type="button" onClick={() => void load(page - 1)} disabled={loading || page <= 1} className="rounded-lg border px-3 py-1.5 disabled:cursor-not-allowed disabled:opacity-40">上一页</button><span className="text-gray-500">{page} / {pageCount}</span><button type="button" onClick={() => void load(page + 1)} disabled={loading || page >= pageCount} className="rounded-lg border px-3 py-1.5 disabled:cursor-not-allowed disabled:opacity-40">下一页</button></div>
    </div>

    {pdfUrl && <div role="dialog" aria-modal="true" aria-label={pdfTitle} className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 p-3 sm:p-6">
      <section className="flex h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
        <header className="flex items-center justify-between gap-4 border-b px-5 py-3"><div><h3 className="font-semibold text-gray-900">{pdfTitle}</h3><p className="mt-0.5 text-xs text-gray-500">当前客户的一份汇总 PDF</p></div><div className="flex items-center gap-2"><a href={pdfUrl} download={`${pdfTitle}.pdf`} className="rounded-lg border px-3 py-2 text-sm text-gray-700 hover:bg-gray-50">下载</a><button type="button" onClick={closePdf} className="rounded-lg bg-gray-900 px-3 py-2 text-sm text-white hover:bg-gray-700">关闭</button></div></header>
        <iframe title={pdfTitle} src={pdfUrl} className="min-h-0 flex-1 bg-gray-100" />
      </section>
    </div>}
  </section>
}
