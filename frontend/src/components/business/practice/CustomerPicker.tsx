import { useEffect, useState } from 'react'

import customerTableApi, {
  type CustomerTableDetail,
  type CustomerTableSummary,
} from '../../../api/customerTables'

export interface CustomerRowRef {
  tableId: string
  rowId: string
  tableName?: string
}

interface Props {
  open: boolean
  onClose: () => void
  onPick: (picked: CustomerRowRef) => void
}

export default function CustomerPicker({ open, onClose, onPick }: Props) {
  const [tables, setTables] = useState<CustomerTableSummary[]>([])
  const [activeTableId, setActiveTableId] = useState('')
  const [detail, setDetail] = useState<CustomerTableDetail | null>(null)
  const [keyword, setKeyword] = useState('')
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!open) return
    let cancelled = false
    setLoading(true)
    setError('')
    customerTableApi
      .listTables()
      .then((list) => {
        if (cancelled) return
        setTables(list)
        setActiveTableId(prev => list.some(item => item.id === prev) ? prev : list[0]?.id || '')
      })
      .catch(() => {
        if (!cancelled) setError('客户列表加载失败，请稍后重试')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [open])

  useEffect(() => {
    if (!open || !activeTableId) {
      setDetail(null)
      return
    }
    let cancelled = false
    setLoading(true)
    setError('')
    setDetail(null)
    const timer = setTimeout(() => customerTableApi
      .getTable(activeTableId, page, 50, keyword.trim())
      .then((data) => {
        if (!cancelled) setDetail(data)
      })
      .catch(() => {
        if (!cancelled) setError('客户数据加载失败，请稍后重试')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      }), 180)
    return () => {
      clearTimeout(timer)
      cancelled = true
    }
  }, [open, activeTableId, keyword, page])

  const rows = detail?.id === activeTableId ? detail.rows : []

  if (!open) return null

  const columns = detail?.columns || []

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="flex max-h-[80vh] w-full max-w-3xl flex-col rounded-xl bg-white shadow-xl">
        <div className="flex items-center justify-between border-b px-4 py-3">
          <div>
            <h3 className="font-medium text-gray-900">从客户列表选择</h3>
            <p className="text-xs text-gray-500">数据来自「客户管理」上传的表格，不会修改原表</p>
          </div>
          <button type="button" onClick={onClose} className="rounded px-2 py-1 text-gray-500 hover:bg-gray-100">
            关闭
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 border-b px-4 py-2">
          <select
            value={activeTableId}
            onChange={(event) => { setPage(1); setActiveTableId(event.target.value) }}
            className="min-w-40 rounded border px-2 py-1 text-sm"
          >
            {tables.length === 0 && <option value="">暂无客户表格</option>}
            {tables.map((table) => (
              <option key={table.id} value={table.id}>
                {table.name}（{table.row_count} 条）
              </option>
            ))}
          </select>
          <input
            value={keyword}
            onChange={(event) => { setPage(1); setKeyword(event.target.value) }}
            placeholder="搜索姓名 / 学校 / 备注…"
            className="min-w-48 flex-1 rounded border px-2 py-1 text-sm"
          />
          <span className="text-xs text-gray-400">共 {detail?.total || 0} 条</span>
        </div>

        <div className="flex-1 overflow-y-auto px-4 py-2">
          {loading && <p className="py-6 text-center text-sm text-gray-500">加载中…</p>}
          {error && <p className="py-6 text-center text-sm text-amber-700">{error}</p>}
          {!loading && !error && rows.length === 0 && (
            <div className="py-8 text-center text-sm text-gray-500">
              {tables.length === 0 ? (
                <>还没有客户表格。请先到「客户管理」导入或添加客户。</>
              ) : (
                <>没有找到匹配的客户。换个关键词，或到「客户管理」添加。</>
              )}
            </div>
          )}
          {!loading && !error && rows.length > 0 && (
            <ul className="divide-y">
              {rows.map((row) => {
                const nameColumn = columns.find(column => /^(家长联系人|家长姓名|家长信息|客户姓名|联系人)$/.test(column.label)) || columns.find(column => /^(学生姓名|学员姓名|姓名)$/.test(column.label))
                const title = (nameColumn && row.cells[nameColumn.key]) || `第 ${row.position + 1} 行`
                const summary = columns
                  .map((column) => row.cells[column.key])
                  .filter(Boolean)
                  .slice(0, 4)
                  .join(' · ')
                return (
                  <li key={row.id}>
                    <button
                      type="button"
                      onClick={() => {
                        onPick({ tableId: activeTableId, rowId: row.id, tableName: detail?.name })
                        onClose()
                      }}
                      className="w-full px-2 py-2 text-left hover:bg-gray-50"
                    >
                      <p className="text-sm font-medium text-gray-900">{title}</p>
                      <p className="truncate text-xs text-gray-500">{summary}</p>
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </div>
        {detail && detail.total > 50 && <div className="flex justify-end gap-4 border-t p-3 text-sm">
          <button type="button" disabled={page === 1} onClick={() => setPage(page - 1)}>上一页</button>
          <span>{page} / {Math.ceil(detail.total / 50)}</span>
          <button type="button" disabled={page * 50 >= detail.total} onClick={() => setPage(page + 1)}>下一页</button>
        </div>}
      </div>
    </div>
  )
}
