/**
 * 客户选择器：从「客户管理」导入的表格里选一位客户。
 *
 * - 只读调用现有接口，不改客户管理的任何逻辑
 * - 选完后把表格的列映射成准备档案的字段，映射不上的放进"其他信息"
 * - 来源统一标记为「客户表格 · 内部」
 */

import { useEffect, useMemo, useState } from 'react'

import customerTableApi, {
  type CustomerColumn,
  type CustomerRow,
  type CustomerTableDetail,
  type CustomerTableSummary,
} from '../../../api/customerTables'

export interface PickedCustomer {
  tableName: string
  row: CustomerRow
  columns: CustomerColumn[]
  /** 已映射到准备档案的字段 */
  profile: Record<string, string>
  /** 没有对应字段的列，作为补充信息 */
  extras: Array<{ label: string; value: string }>
}

/** 表格列 → 准备档案字段 的匹配规则（命中即用，按顺序优先） */
const FIELD_RULES: Array<{ field: string; keywords: string[] }> = [
  { field: 'customer_name', keywords: ['姓名', '家长', '联系人', '客户名'] },
  { field: 'organization', keywords: ['学校', '公司', '机构', '单位'] },
  { field: 'target', keywords: ['身份', '职务', '角色'] },
  { field: 'industry', keywords: ['行业', '领域'] },
  { field: 'product', keywords: ['意向', '课程', '产品', '班型'] },
  { field: 'needs', keywords: ['需求', '问题', '情况'] },
  { field: 'preferences', keywords: ['顾虑', '备注', '关注', '喜好'] },
]

function columnText(column: CustomerColumn): string {
  return `${column.label || ''}${column.source_header || ''}${column.key || ''}`
}

export function mapRowToProfile(
  row: CustomerRow,
  columns: CustomerColumn[],
): { profile: Record<string, string>; extras: Array<{ label: string; value: string }> } {
  const profile: Record<string, string> = {}
  const extras: Array<{ label: string; value: string }> = []
  const usedFields = new Set<string>()

  for (const column of columns) {
    const value = (row.cells[column.key] || '').trim()
    if (!value) continue
    const text = columnText(column)
    const matched = FIELD_RULES.find(
      (rule) => !usedFields.has(rule.field) && rule.keywords.some((keyword) => text.includes(keyword)),
    )
    if (matched) {
      profile[matched.field] = value
      usedFields.add(matched.field)
    } else {
      extras.push({ label: column.label || column.key, value })
    }
  }
  return { profile, extras }
}

interface Props {
  open: boolean
  onClose: () => void
  onPick: (picked: PickedCustomer) => void
}

export default function CustomerPicker({ open, onClose, onPick }: Props) {
  const [tables, setTables] = useState<CustomerTableSummary[]>([])
  const [activeTableId, setActiveTableId] = useState('')
  const [detail, setDetail] = useState<CustomerTableDetail | null>(null)
  const [keyword, setKeyword] = useState('')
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
        setActiveTableId((prev) => prev || list[0]?.id || '')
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
    customerTableApi
      .getTable(activeTableId)
      .then((data) => {
        if (!cancelled) setDetail(data)
      })
      .catch(() => {
        if (!cancelled) setError('客户数据加载失败，请稍后重试')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [open, activeTableId])

  const rows = useMemo(() => {
    const list = detail?.rows || []
    const word = keyword.trim()
    if (!word) return list
    return list.filter((row) => Object.values(row.cells || {}).some((value) => String(value).includes(word)))
  }, [detail, keyword])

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
            onChange={(event) => setActiveTableId(event.target.value)}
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
            onChange={(event) => setKeyword(event.target.value)}
            placeholder="搜索姓名 / 学校 / 备注…"
            className="min-w-48 flex-1 rounded border px-2 py-1 text-sm"
          />
          <span className="text-xs text-gray-400">共 {rows.length} 条</span>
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
                const nameColumn = columns.find((column) => /姓名|家长|联系人/.test(columnText(column)))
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
                        const { profile, extras } = mapRowToProfile(row, columns)
                        onPick({ tableName: detail?.name || '', row, columns, profile, extras })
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
      </div>
    </div>
  )
}
