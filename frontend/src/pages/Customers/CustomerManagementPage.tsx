import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent, PointerEvent as ReactPointerEvent } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import customerTableApi from '../../api/customerTables'
import FieldOrganizer from '../../components/business/customers/FieldOrganizer'
import FollowUpArchive from '../../components/business/customers/FollowUpArchive'
import PendingReviewTable from '../../components/business/customers/PendingReviewTable'
import type { PreparationProfile } from '../../components/business/practice/CustomerPreparation'
import type {
  CustomerColumn,
  CustomerMatch,
  FieldPreview,
  CustomerRow,
  CustomerTableDetail,
  CustomerTableSummary,
  UncertainItem,
} from '../../api/customerTables'

const PAGE_SIZE = 5
const MATCH_LABELS: Record<CustomerMatch, string> = {
  contains: '包含', exact: '完全匹配', empty: '为空', nonempty: '不为空', duplicate: '重复值',
}
const emptyFilter = { columnKey: '', match: 'contains' as CustomerMatch, search: '' }


const TYPE_LABELS: Record<string, string> = {
  phone: '电话', email: '邮箱', date: '日期', datetime: '时间',
  amount: '金额', number: '数值', percentage: '百分比', identifier: '编号',
  url: '网址', status: '状态', person: '联系人', company: '公司',
  address: '地址', note: '备注', text: '文本',
}

function formatDate(value: string) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function pendingItems(row: CustomerRow) {
  return (row.uncertain || []).filter(item => !item.reviewed)
}

function visiblePendingItems(row: CustomerRow, columns: CustomerColumn[]) {
  const columnsByKey = new Map(columns.map(column => [column.key, column]))
  return pendingItems(row).filter(item => {
    const column = columnsByKey.get(item.column_key)
    const isDateColumn = column?.semantic_type === 'date' || /日期|时间/.test(item.label)
    // Treat annotated or alternative date formats in customer sheets as valid
    // display values. The date remains in its own column instead of being
    // duplicated in the review sidebar.
    const containsCompactDate = /(?:20\d{2}\s*[./-]\s*)?\d{1,2}\s*[./月]\s*\d{1,2}/.test(item.value)
    return !(isDateColumn && containsCompactDate)
  })
}

function columnWidth(column: CustomerColumn, rows: CustomerRow[]) {
  const values = rows.map(row => row.cells[column.key] || '')
  const typeLabel = `${TYPE_LABELS[column.semantic_type] || column.semantic_type || ''}${column.confidence < 0.65 ? ' · 低置信度' : ''}`
  // Match the header's font sizes and padding, with room for the resize handle.
  const textWidth = (value: string, fontSize: number) => Array.from(value).reduce(
    (width, character) => width + (character.charCodeAt(0) > 0x7f ? fontSize : fontSize * 0.6), 0,
  )
  const headerWidth = Math.ceil(Math.max(textWidth(column.label, 14) + 36, textWidth(typeLabel, 11) + 24))
  if (values.every(value => !value.trim())) return Math.max(80, headerWidth)

  const label = `${column.label} ${typeLabel}`
  const longestLine = Math.max(
    label.length,
    ...values.flatMap(value => value.split(/\r?\n/).map(line => line.length)),
  )
  const isNarrative = column.semantic_type === 'note' || /沟通|记录|备注|说明|需求|描述|跟进/.test(column.label)
  // Only compact short, single-line fields. Narrative columns keep their reading space.
  const contentWidth = Math.max(...values.map(value => textWidth(value.trim(), 14)))
  const hasMultipleLines = values.some(value => /[\r\n]/.test(value.trim()))
  if (!isNarrative && !hasMultipleLines && contentWidth <= 112) {
    return Math.ceil(Math.max(80, headerWidth, contentWidth + 32))
  }
  if (column.semantic_type === 'phone') return 176
  if (column.semantic_type === 'date' || column.semantic_type === 'datetime') return 152
  if (column.semantic_type === 'amount' || column.semantic_type === 'number' || column.semantic_type === 'percentage') return 132
  if (isNarrative) return Math.min(360, Math.max(224, longestLine * 8 + 36))
  return Math.min(280, Math.max(132, longestLine * 14 + 36))
}

interface EditableCellProps {
  value: string
  uncertain?: UncertainItem
  onSave: (value: string, expected: string) => Promise<void>
  rowHeight?: number
}

function EditableCell({ value, uncertain, onSave, rowHeight }: EditableCellProps) {
  const [draft, setDraft] = useState(value)
  const [saving, setSaving] = useState(false)
  const original = useRef(value)
  const discard = useRef(false)

  useEffect(() => {
    if (draft === original.current) {
      setDraft(value)
      original.current = value
    }
  }, [value])

  const commit = async () => {
    if (discard.current) {
      discard.current = false
      return
    }
    if (draft === original.current || saving) return
    setSaving(true)
    try {
      await onSave(draft, original.current)
      original.current = draft
    } catch {
      // Parent shows the error. Keep the draft for retry.
    } finally {
      setSaving(false)
    }
  }

  return (
    <textarea
      readOnly={saving}
      value={draft}
      onChange={event => setDraft(event.target.value)}
      onBlur={() => { void commit() }}
      onKeyDown={event => {
        if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) event.currentTarget.blur()
        if (event.key === 'Escape') {
          discard.current = true
          original.current = value
          setDraft(value)
          event.currentTarget.blur()
        }
      }}
      title={uncertain ? `${uncertain.reason}\n原值：${uncertain.value}` : draft}
      aria-label={uncertain ? `待确认：${uncertain.reason}` : '可编辑单元格'}
      style={rowHeight ? { height: `${Math.max(64, rowHeight - 2)}px` } : undefined}
      className={[
        'block h-16 w-full resize-none overflow-hidden border-0 bg-transparent px-2 py-2 text-sm leading-5 outline-none',
        'whitespace-pre-wrap break-words',
        'focus:bg-white focus:ring-2 focus:ring-inset focus:ring-primary/40',
        uncertain ? 'bg-amber-100 text-amber-950' : '',
        saving ? 'opacity-60' : '',
      ].join(' ')}
    />
  )
}

interface SelectionSquareProps {
  selected: boolean
  partial?: boolean
  label: string
  onClick: () => void
  disabled?: boolean
}

function SelectionSquare({ selected, partial = false, label, onClick, disabled = false }: SelectionSquareProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-label={label}
      aria-pressed={selected}
      title={label}
      className={[
        'flex h-10 w-10 items-center justify-center rounded-md border-2 transition',
        'bg-white/45 shadow-sm backdrop-blur-[1px]',
        selected
          ? 'border-red-600 bg-red-100 text-red-700 shadow-red-200'
          : 'border-red-400 text-transparent hover:border-red-600 hover:bg-red-50',
        disabled ? 'cursor-not-allowed opacity-40' : 'cursor-pointer',
      ].join(' ')}
    >
      {selected ? (
        <svg className="h-6 w-6" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={3} d="M5 13l4 4L19 7" />
        </svg>
      ) : partial ? (
        <span className="h-0.5 w-5 rounded bg-red-500" />
      ) : null}
    </button>
  )
}

export default function CustomerManagementPage({ selectionMode = false }: { selectionMode?: boolean }) {
  const navigate = useNavigate()
  const location = useLocation()
  const { trainingMode } = useParams()
  const selectionTrainingMode = selectionMode && (trainingMode === 'full' || trainingMode === 'rejection' || trainingMode === 'price_objection') ? trainingMode : null
  const selectionDraft = (location.state as { selectionDraft?: Partial<PreparationProfile> } | null)?.selectionDraft
  const returnToPractice = (row?: { tableId: string; rowId: string }) => {
    if (!selectionTrainingMode) return
    navigate('/practice', { state: {
      selectionReturn: { trainingMode: selectionTrainingMode, draft: selectionDraft },
      userContext: row ? { customer_table_source: row } : undefined,
    } })
  }
  const [tables, setTables] = useState<CustomerTableSummary[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detail, setDetail] = useState<CustomerTableDetail | null>(null)
  const [page, setPage] = useState(1)
  const [searchInput, setSearchInput] = useState('')
  const [filter, setFilter] = useState(emptyFilter)
  const { columnKey, match, search } = filter
  const acceptsText = match === 'contains' || match === 'exact'
  const hasFilter = !!search || !acceptsText
  const [addingRow, setAddingRow] = useState(false)
  const [lastAddedRow, setLastAddedRow] = useState('')
  const focusRowId = useRef<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [tableLoading, setTableLoading] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [showFollowUpArchive, setShowFollowUpArchive] = useState(false)
  const [showPendingReview, setShowPendingReview] = useState(false)
  const pendingReviewRef = useRef<HTMLDivElement>(null)
  const tableLoadGeneration = useRef(0)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const utilityRowRefs = useRef<Map<string, HTMLTableRowElement>>(new Map())
  const dataRowRefs = useRef<Map<string, HTMLTableRowElement>>(new Map())
  const utilityTableRef = useRef<HTMLTableElement>(null)
  const dataTableRef = useRef<HTMLTableElement>(null)
  const utilityHeaderRef = useRef<HTMLTableRowElement>(null)
  const dataHeaderRef = useRef<HTMLTableRowElement>(null)
  const [selectedRowIds, setSelectedRowIds] = useState<Set<string>>(new Set())
  const [bulkAction, setBulkAction] = useState<'confirm' | 'delete' | null>(null)
  const [organizedLabel, setOrganizedLabel] = useState('')
  const [showOrganizer, setShowOrganizer] = useState(false)
  const [isSelectionMode, setIsSelectionMode] = useState(false)
  const [customColumnWidths, setCustomColumnWidths] = useState<Record<string, number>>({})
  const [customRowHeights, setCustomRowHeights] = useState<Record<string, number>>({})
  const resizeCleanupRef = useRef<(() => void) | null>(null)
  const rowResizeCleanupRef = useRef<(() => void) | null>(null)

  const loadTableList = useCallback(async () => {
    const items = await customerTableApi.listTables()
    setTables(items)
    setSelectedId(current => {
      if (current && items.some(item => item.id === current)) return current
      return items[0]?.id || null
    })
    return items
  }, [])

  const loadSelectedTable = useCallback(async () => {
    const generation = ++tableLoadGeneration.current
    if (!selectedId) {
      setDetail(null)
      return
    }
    setTableLoading(true)
    setError('')
    try {
      const data = await customerTableApi.getTable(selectedId, page, PAGE_SIZE, filter.search, false, filter.columnKey, filter.match)
      if (generation !== tableLoadGeneration.current) return
      setDetail(data)
      if (data.page !== page) setPage(data.page)
    } catch (requestError: any) {
      if (generation !== tableLoadGeneration.current) return
      const message = requestError?.response?.data?.detail
      setError(typeof message === 'string' ? message : '加载客户表格失败，请重新搜索或切换表格。')
      setDetail(current => current?.id === selectedId ? current : null)
    } finally {
      if (generation === tableLoadGeneration.current) setTableLoading(false)
    }
  }, [selectedId, page, filter])

  useEffect(() => {
    let active = true
    setLoading(true)
    loadTableList()
      .catch((requestError: any) => {
        if (active) setError(requestError?.response?.data?.detail || requestError?.message || '加载表格列表失败')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [loadTableList])

  useEffect(() => {
    void loadSelectedTable()
    return () => { tableLoadGeneration.current++ }
  }, [loadSelectedTable])

  useEffect(() => {
    setShowPendingReview(false)
    setOrganizedLabel('')
    setShowOrganizer(false)
    focusRowId.current = null
  }, [selectedId])

  useLayoutEffect(() => {
    if (tableLoading || !focusRowId.current) return
    const cell = dataRowRefs.current.get(focusRowId.current)?.querySelector('textarea')
    if (!cell) return
    focusRowId.current = null
    cell.scrollIntoView({ block: 'center', inline: 'nearest' })
    cell.focus({ preventScroll: true })
  }, [detail, tableLoading])
  useEffect(() => {
    if (showPendingReview) pendingReviewRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [showPendingReview])

  useEffect(() => {
    setSelectedRowIds(new Set())
  }, [selectedId, page, filter])

  useEffect(() => {
    setSelectedRowIds(new Set())
    setIsSelectionMode(false)
  }, [selectedId, filter])

  useEffect(() => {
    setCustomColumnWidths({})
    setCustomRowHeights({})
  }, [selectedId, page, filter])

  const updateRowInState = (updated: CustomerRow) => {
    const previousRow = detail?.rows.find(row => row.id === updated.id)
    const columns = detail?.columns || []
    const pendingDelta = visiblePendingItems(updated, columns).length - visiblePendingItems(previousRow || updated, columns).length
    const nextUncertainCount = Math.max(0, (detail?.uncertain_count || 0) + pendingDelta)
    setDetail(current => current ? {
      ...current,
      rows: current.rows.map(row => row.id === updated.id ? updated : row),
      uncertain_count: Math.max(0, current.uncertain_count + pendingDelta),
    } : current)
    setTables(current => current.map(table => table.id === selectedId
      ? { ...table, uncertain_count: nextUncertainCount }
      : table))
  }

  const handlePendingReviewChanged = (updated: CustomerTableDetail) => {
    setDetail(current => current?.id === updated.id ? { ...current, uncertain_count: updated.uncertain_count } : current)
    setTables(current => current.map(table => table.id === updated.id ? { ...table, uncertain_count: updated.uncertain_count } : table))
    void loadSelectedTable()
    void loadTableList()
    if (updated.uncertain_count === 0) setNotice('待确认内容已全部处理，原表中的客户信息和顺序均已保留。')
  }
  const handleUpload = async (file?: File) => {
    if (!file || uploading) return
    setUploading(true)
    setError('')
    setNotice('正在逐张读取全部工作表并识别表头；同名文件将补全已有数据，请稍候…')
    try {
      const imported = await customerTableApi.importTable(file)
      await loadTableList()
      setSelectedId(imported.id)
      setDetail(imported)
      setPage(1)
      setFilter({ ...emptyFilter })
      setSearchInput('')
      const derivedLabels = imported.columns.filter(column => column.derived_from).map(column => column.label)
      const importedTables = imported.imported_tables || [imported]
      const total = importedTables.reduce((count, table) => count + table.row_count, 0)
      setNotice(`已完整导入／同步 ${importedTables.length} 张工作表，共 ${total} 条记录。新增 ${imported.added_rows ?? imported.row_count} 条，补全 ${imported.filled_cells || 0} 个空白单元格；已有记录和手动修改已保留。${derivedLabels.length ? `重复字段“${derivedLabels.join('、')}”已整理为独立列。` : ''}`)
    } catch (requestError: any) {
      setNotice('')
      setError(requestError?.response?.data?.detail || requestError?.message || '上传或分析表格失败')
    } finally {
      setUploading(false)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  const handleSaveCell = async (row: CustomerRow, columnKey: string, value: string, expected: string): Promise<void> => {
    if (!selectedId) return
    try {
      const updated = await customerTableApi.updateRow(selectedId, row.id, { cells: { [columnKey]: value }, expected_cells: { [columnKey]: expected } })
      setError('')
      updateRowInState(updated)
      if (showOrganizer) setShowOrganizer(false)
      if (hasFilter) setFilter(current => ({ ...current }))
    } catch (requestError: any) {
      const latest = requestError?.response?.data?.detail?.current
      if (requestError?.response?.status === 409 && typeof latest === 'string') {
        if (window.confirm(`同事已修改此格。\n最新内容：${latest || '（空）'}\n你的修改：${value || '（空）'}\n确定用你的修改覆盖？取消将保留未保存的草稿。`)) {
          return handleSaveCell(row, columnKey, value, latest)
        }
        setError('此格未保存。请核对最新内容后再编辑，或刷新页面放弃草稿。')
      } else {
        setError(requestError?.message || '保存单元格失败')
      }
      throw requestError
    }
  }

  const confirmUncertain = async (row: CustomerRow, keys: string[], confirmAll = false) => {
    if (!selectedId) return
    try {
      const updated = await customerTableApi.updateRow(selectedId, row.id, {
        confirm_keys: keys,
        confirm_all: confirmAll,
      })
      updateRowInState(updated)
    } catch (requestError: any) {
      setError(requestError?.response?.data?.detail || requestError?.message || '确认内容失败')
    }
  }

  const toggleRowSelection = (rowId: string) => {
    setSelectedRowIds(current => {
      const next = new Set(current)
      if (next.has(rowId)) next.delete(rowId)
      else next.add(rowId)
      return next
    })
  }

  const pageRows = detail?.rows || []
  const allPageSelected = pageRows.length > 0 && pageRows.every(row => selectedRowIds.has(row.id))
  const somePageSelected = pageRows.some(row => selectedRowIds.has(row.id)) && !allPageSelected


  const togglePageSelection = () => {
    setSelectedRowIds(current => {
      const next = new Set(current)
      if (allPageSelected) pageRows.forEach(row => next.delete(row.id))
      else pageRows.forEach(row => next.add(row.id))
      return next
    })
  }

  const beginBatchDelete = () => {
    if (!detail || detail.rows.length === 0 || bulkAction) return
    setSelectedRowIds(new Set())
    setIsSelectionMode(true)
    setNotice('请勾选要删除的客户记录，然后点击“删除选中”。')
  }

  const cancelBatchDelete = () => {
    setSelectedRowIds(new Set())
    setIsSelectionMode(false)
    setNotice('')
  }
  const handleConfirmAllUncertain = async () => {
    if (!selectedId || !detail || detail.uncertain_count === 0 || bulkAction) return
    if (!window.confirm(`确定确认整张表全部 ${detail.uncertain_count} 项黄色内容吗？原始数据不会删除。`)) return
    setBulkAction('confirm')
    setError('')
    try {
      const result = await customerTableApi.confirmAllUncertain(selectedId)
      setDetail(current => current ? {
        ...current,
        uncertain_count: result.remaining_count,
        rows: current.rows.map(row => ({
          ...row,
          uncertain: row.uncertain.map(item => ({ ...item, reviewed: true })),
        })),
      } : current)
      setTables(current => current.map(table => table.id === selectedId
        ? { ...table, uncertain_count: result.remaining_count }
        : table))
      setNotice(`已确认 ${result.confirmed_count} 项黄色内容。`)
    } catch (requestError: any) {
      setError(requestError?.response?.data?.detail || requestError?.message || '批量确认失败')
    } finally {
      setBulkAction(null)
    }
  }

  const handleBatchDelete = async () => {
    if (!selectedId || selectedRowIds.size === 0 || bulkAction) return
    const rowIds = Array.from(selectedRowIds)
    if (!window.confirm(`确定删除当前页选中的 ${rowIds.length} 条客户记录吗？此操作不能撤销。`)) return
    setBulkAction('delete')
    setError('')
    try {
      const result = await customerTableApi.deleteRows(selectedId, rowIds)
      setSelectedRowIds(new Set())
      setIsSelectionMode(false)
      const targetPage = Math.min(page, Math.max(1, Math.ceil(result.remaining_rows / PAGE_SIZE)))
      if (targetPage !== page) setPage(targetPage)
      else await loadSelectedTable()
      await loadTableList()
      setNotice(`已删除 ${result.deleted_count} 条客户记录。`)
    } catch (requestError: any) {
      setError(requestError?.response?.data?.detail || requestError?.message || '批量删除失败')
    } finally {
      setBulkAction(null)
    }
  }
  const handleDeleteRow = async (row: CustomerRow) => {
    if (!selectedId || !window.confirm(`确定删除第 ${row.position} 条客户记录吗？`)) return
    try {
      await customerTableApi.deleteRow(selectedId, row.id)
      setSelectedRowIds(current => {
        const next = new Set(current)
        next.delete(row.id)
        return next
      })
      await loadSelectedTable()
      await loadTableList()
    } catch (requestError: any) {
      setError(requestError?.response?.data?.detail || requestError?.message || '删除客户记录失败')
    }
  }

  const handleAddRow = async () => {
    if (!selectedId || !detail || addingRow) return
    setAddingRow(true)
    setError('')
    setShowOrganizer(false)
    try {
      const row = await customerTableApi.addRow(selectedId)
      setLastAddedRow(row.id)
      focusRowId.current = row.id
      setSearchInput('')
      setFilter({ ...emptyFilter })
      setPage(Math.ceil((detail.row_count + 1) / PAGE_SIZE))
      setNotice(`已在表尾新增第 ${row.position} 行，填写后离开单元格即可保存。`)
      setTables(current => current.map(table => table.id === selectedId
        ? { ...table, row_count: table.row_count + 1 } : table))
    } catch (requestError: any) {
      setError(requestError?.response?.data?.detail || requestError?.message || '新增行失败')
    } finally {
      setAddingRow(false)
    }
  }

  const handleAddColumn = async () => {
    if (!selectedId) return
    const label = window.prompt('请输入新列名称')?.trim()
    if (!label) return
    try {
      await customerTableApi.addColumn(selectedId, label)
      setShowOrganizer(false)
      await loadSelectedTable()
      await loadTableList()
    } catch (requestError: any) {
      setError(requestError?.response?.data?.detail || requestError?.message || '新增列失败')
    }
  }

  const handleOrganized = (changes: FieldPreview['changes']) => {
    setOrganizedLabel(changes[0]?.target || '')
    setShowOrganizer(false)
    setFilter({ ...emptyFilter })
    setSearchInput('')
    setPage(1)
    const filled = changes.reduce((sum, item) => sum + item.filled, 0)
    const reviewed = changes.reduce((sum, item) => sum + item.reviewed, 0)
    setNotice(`已整理「${changes.map(item => item.target).join('、')}」，填入 ${filled} 格，确认 ${reviewed} 项。原文已保留。`)
    void loadTableList().catch(() => setError('字段已整理，表格列表刷新失败。'))
  }

  const handleRenameColumn = async (column: CustomerColumn) => {
    if (!selectedId) return
    const label = window.prompt('修改列名', column.label)?.trim()
    if (!label || label === column.label) return
    try {
      await customerTableApi.renameColumn(selectedId, column.key, label)
      await loadSelectedTable()
      await loadTableList()
    } catch (requestError: any) {
      setError(requestError?.response?.data?.detail || requestError?.message || '修改列名失败')
    }
  }

  const handleDeleteTable = async () => {
    if (!selectedId || !detail) return
    if (!window.confirm(`确定删除整张“${detail.name}”表格吗？此操作不能撤销。`)) return
    try {
      await customerTableApi.deleteTable(selectedId)
      setDetail(null)
      setSelectedId(null)
      setPage(1)
      setSearchInput('')
      setFilter({ ...emptyFilter })
      await loadTableList()
      setNotice('客户表格已删除。')
    } catch (requestError: any) {
      setError(requestError?.response?.data?.detail || requestError?.message || '删除表格失败')
    }
  }

  const applyFilter = (key: string, mode: CustomerMatch, value: string) => {
    const nextSearch = mode === 'contains' || mode === 'exact' ? value : ''
    setSearchInput(nextSearch)
    setFilter({ columnKey: key, match: mode, search: nextSearch.trim() })
    setPage(1)
    setNotice('')
  }

  const handleSearch = (event: FormEvent) => {
    event.preventDefault()
    applyFilter(columnKey, match, searchInput)
  }

  const totalPages = useMemo(
    () => Math.max(1, Math.ceil((detail?.total || 0) / PAGE_SIZE)),
    [detail?.total],
  )

  const visibleColumns = useMemo(() => {
    let reserveColumnCount = 0
    return (detail?.columns || []).flatMap(column => {
      const isGenericEmptyColumn = !column.source_header && /^(文本|未命名列)/.test(column.label) &&
        (detail?.rows || []).every(row => !(row.cells[column.key] || '').trim())
      if (!isGenericEmptyColumn) return [column]
      reserveColumnCount += 1
      if (reserveColumnCount > 2) return []
      return [{
        ...column,
        label: reserveColumnCount === 1 ? '备用信息' : `备用信息 ${reserveColumnCount}`,
        confidence: 1,
      }]
    })
  }, [detail?.columns, detail?.rows])

  const visibleColumnWidths = useMemo(() => new Map(
    visibleColumns.map(column => [
      column.key,
      customColumnWidths[column.key] || columnWidth(column, detail?.rows || []),
    ]),
  ), [customColumnWidths, detail?.rows, visibleColumns])

  useLayoutEffect(() => {
    if (!columnKey || tableLoading || !hasFilter) return
    const index = visibleColumns.findIndex(column => column.key === columnKey)
    const header = dataHeaderRef.current?.cells[index]
    const container = dataTableRef.current?.parentElement
    if (header && container) {
      const bounds = header.getBoundingClientRect()
      const viewport = container.getBoundingClientRect()
      if (bounds.left < viewport.left || bounds.right > viewport.right) {
        container.scrollLeft += bounds.left - viewport.left
      }
    }
  }, [columnKey, hasFilter, tableLoading, visibleColumns])

  const pendingColumnWidth = (detail?.rows || []).some(row => visiblePendingItems(row, detail?.columns || []).length > 0)
    ? 192 : detail?.uncertain_count ? 168 : 104

  const dataTableWidth = useMemo(() => (
    visibleColumns.reduce((total, column) => total + (visibleColumnWidths.get(column.key) || 160), 0) + pendingColumnWidth + 96
  ), [pendingColumnWidth, visibleColumnWidths, visibleColumns])

  const startColumnResize = (columnKey: string, event: ReactPointerEvent<HTMLButtonElement>) => {
    event.preventDefault()
    event.stopPropagation()
    resizeCleanupRef.current?.()
    const startX = event.clientX
    const startWidth = visibleColumnWidths.get(columnKey) || 160
    const handleMove = (moveEvent: PointerEvent) => {
      const nextWidth = Math.max(112, Math.min(720, startWidth + moveEvent.clientX - startX))
      setCustomColumnWidths(current => ({ ...current, [columnKey]: nextWidth }))
    }
    const cleanup = () => {
      window.removeEventListener('pointermove', handleMove)
      window.removeEventListener('pointerup', cleanup)
      window.removeEventListener('pointercancel', cleanup)
      resizeCleanupRef.current = null
    }
    resizeCleanupRef.current = cleanup
    window.addEventListener('pointermove', handleMove)
    window.addEventListener('pointerup', cleanup)
    window.addEventListener('pointercancel', cleanup)
  }

  const startRowResize = (rowId: string, event: ReactPointerEvent<HTMLButtonElement>) => {
    event.preventDefault()
    event.stopPropagation()
    rowResizeCleanupRef.current?.()
    const startY = event.clientY
    const startHeight = customRowHeights[rowId] || dataRowRefs.current.get(rowId)?.getBoundingClientRect().height || 64
    const handleMove = (moveEvent: PointerEvent) => {
      const nextHeight = Math.max(64, Math.min(560, startHeight + moveEvent.clientY - startY))
      setCustomRowHeights(current => ({ ...current, [rowId]: nextHeight }))
    }
    const cleanup = () => {
      window.removeEventListener('pointermove', handleMove)
      window.removeEventListener('pointerup', cleanup)
      window.removeEventListener('pointercancel', cleanup)
      rowResizeCleanupRef.current = null
    }
    rowResizeCleanupRef.current = cleanup
    window.addEventListener('pointermove', handleMove)
    window.addEventListener('pointerup', cleanup)
    window.addEventListener('pointercancel', cleanup)
  }

  useEffect(() => () => {
    resizeCleanupRef.current?.()
    rowResizeCleanupRef.current?.()
  }, [])

  useLayoutEffect(() => {
    const rows = detail?.rows || []
    const syncRowHeights = () => {
      rows.forEach(row => {
        const dataRow = dataRowRefs.current.get(row.id)
        const utilityRow = utilityRowRefs.current.get(row.id)
        if (dataRow && utilityRow) {
          utilityRow.style.height = `${dataRow.getBoundingClientRect().height}px`
        }
      })

      if (utilityHeaderRef.current && dataHeaderRef.current) {
        utilityHeaderRef.current.style.height = `${dataHeaderRef.current.getBoundingClientRect().height}px`
      }

      if (utilityTableRef.current && dataTableRef.current) {
        utilityTableRef.current.style.height = 'auto'
        utilityTableRef.current.style.height = `${dataTableRef.current.getBoundingClientRect().height}px`
      }
    }

    syncRowHeights()
    if (typeof ResizeObserver === 'undefined') return

    const observer = new ResizeObserver(syncRowHeights)
    dataRowRefs.current.forEach(node => observer.observe(node))
    if (dataTableRef.current) observer.observe(dataTableRef.current)
    window.addEventListener('resize', syncRowHeights)
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', syncRowHeights)
    }
  }, [customRowHeights, detail?.rows, isSelectionMode, showPendingReview])

  const selectedSummary = tables.find(table => table.id === selectedId)

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="border-b border-gray-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-col gap-4 px-4 py-5 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">客户管理</h1>
            <p className="mt-1 text-sm text-gray-500">上传任意格式的客户表格，AI 自动识别列含义并生成可编辑网页表格。</p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {selectionTrainingMode && <button type="button" onClick={() => returnToPractice()} className="rounded-xl border border-gray-300 bg-white px-5 py-3 text-base font-medium text-gray-700 hover:bg-gray-50">返回对练准备</button>}
            <button
              type="button"
              data-guide="archive" onClick={() => setShowFollowUpArchive(true)}
              className="inline-flex items-center gap-2 rounded-xl border border-primary bg-white px-5 py-3 text-base font-semibold text-primary shadow-sm transition hover:bg-blue-50"
            >
              <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12h6m-6 4h6m7 1a2 2 0 01-2 2H6a2 2 0 01-2-2V7a2 2 0 012-2h3l2-2h2l2 2h3a2 2 0 012 2v10z" />
              </svg>
              回访档案
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".xlsx,.xlsm,.csv"
              className="hidden"
              onChange={event => { void handleUpload(event.target.files?.[0]) }}
            />
            <button
              type="button"
              data-guide="upload" onClick={() => fileInputRef.current?.click()}
              disabled={uploading}
              className="inline-flex items-center gap-2 rounded-xl bg-primary px-6 py-3 text-base font-semibold text-white shadow-md shadow-primary/20 transition hover:bg-primary/90 disabled:cursor-wait disabled:opacity-60"
            >
              <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 16V4m0 0L8 8m4-4l4 4M4 16v3a1 1 0 001 1h14a1 1 0 001-1v-3" />
              </svg>
              {uploading ? '正在分析表格…' : '上传表格'}
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-5 px-4 py-6">
        {showFollowUpArchive ? (
          <FollowUpArchive initialTableId={selectedId || ''} onBack={() => setShowFollowUpArchive(false)} />
        ) : (
          <>
        {notice && (
          <div className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-800" role="status">
            {notice}
          </div>
        )}
        {error && (
          <div className="flex items-start justify-between gap-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700" role="alert">
            <span>{error}</span>
            <button type="button" className="shrink-0 font-medium underline" onClick={() => setError('')}>关闭</button>
          </div>
        )}

        {loading ? (
          <div className="rounded-xl bg-white p-12 text-center text-gray-500 shadow-sm">正在加载客户表格…</div>
        ) : tables.length === 0 ? (
          <div className="rounded-xl border-2 border-dashed border-gray-300 bg-white px-6 py-16 text-center shadow-sm">
            <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-2xl bg-primary/10 text-primary">
              <svg className="h-8 w-8" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414A1 1 0 0119 9.414V19a2 2 0 01-2 2z" />
              </svg>
            </div>
            <h2 className="mt-5 text-lg font-semibold text-gray-900">还没有客户表格</h2>
            <p className="mt-2 text-sm text-gray-500">点击右上角“上传表格”，支持 .xlsx、.xlsm 和 .csv。</p>
          </div>
        ) : (
          <>
            <section className="rounded-xl bg-white p-4 shadow-sm">
              <div className="mb-3 flex items-center justify-between gap-3">
                <p className="text-sm font-medium text-gray-700">已导入表格</p>
                {selectedSummary && (
                  <p className="text-xs text-gray-500">
                    {selectedSummary.source_filename || '手动表格'}
                    {selectedSummary.source_sheet ? ` · ${selectedSummary.source_sheet}` : ''}
                  </p>
                )}
              </div>
              <div data-guide="tables" className="flex gap-2 overflow-x-auto pb-1">
                {tables.map(table => (
                  <button
                    key={table.id}
                    disabled={addingRow}
                    type="button"
                    onClick={() => {
                      setSelectedId(table.id)
                      setNotice('')
                      setPage(1)
                      setFilter({ ...emptyFilter })
                      setSearchInput('')
                    }}
                    className={`min-w-[12rem] rounded-lg border px-4 py-3 text-left transition ${
                      table.id === selectedId
                        ? 'border-primary bg-primary/5 text-primary'
                        : 'border-gray-200 bg-gray-50 text-gray-700 hover:border-gray-300 hover:bg-white'
                    }`}
                  >
                    <span className="block truncate text-sm font-semibold">{table.name}</span>
                    <span className="mt-1 flex items-center gap-2 text-xs text-gray-500">
                      {table.row_count} 条记录
                      {table.uncertain_count > 0 && (
                        <span className="rounded-full bg-amber-100 px-2 py-0.5 font-medium text-amber-800">
                          待确认 {table.uncertain_count}
                        </span>
                      )}
                    </span>
                  </button>
                ))}
              </div>
            </section>

            {detail && detail.id === selectedId && (
              <section className="overflow-hidden rounded-xl bg-white shadow-sm">
                <div className="border-b border-gray-200 p-4">
                  <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="text-lg font-semibold text-gray-900">{detail.name}</h2>
                        {detail.uncertain_count > 0 ? (
                          <span className="inline-flex items-center gap-2 rounded-full bg-amber-100 px-2.5 py-1 text-xs font-semibold text-amber-900">
                            黄色待确认 {detail.uncertain_count} 项
                          </span>
                        ) : (
                          <span className="rounded-full bg-green-100 px-2.5 py-1 text-xs font-semibold text-green-800">
                            已全部检查
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-xs text-gray-500">
                        上次更新 {formatDate(detail.updated_at)} · 重复字段达到 40% 且至少出现 3 条时自动归列
                      </p>
                    </div>
                    {!showPendingReview && <div className="flex flex-wrap gap-2">
                      <button type="button" data-guide="row" onClick={() => { void handleAddRow() }} disabled={addingRow || tableLoading || !!bulkAction}
                        className="rounded-lg border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50">
                        {addingRow ? '正在新增…' : '新增行'}
                      </button>
                      <button type="button" data-guide="column" onClick={() => { void handleAddColumn() }} className="rounded-lg border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50">
                        新增列
                      </button>
                      <button
                        type="button"
                        data-guide="organizer" onClick={() => setShowOrganizer(open => !open)}
                        aria-expanded={showOrganizer}
                        title="查看各列重复值，或把多行出现的字段提取到独立列"
                        className="rounded-lg border border-violet-200 bg-violet-50 px-3 py-2 text-sm font-medium text-violet-800 hover:bg-violet-100 disabled:cursor-wait disabled:opacity-60"
                      >
                        整理重复字段
                      </button>
                      <button
                        type="button"
                        onClick={() => { void handleConfirmAllUncertain() }}
                        disabled={detail.uncertain_count === 0 || bulkAction !== null}
                        className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm font-semibold text-amber-900 hover:bg-amber-100 disabled:cursor-not-allowed disabled:opacity-45"
                      >
                        {bulkAction === 'confirm' ? '正在确认…' : `批量确认黄色（${detail.uncertain_count}）`}
                      </button>
                      {!isSelectionMode ? (
                        <button
                          type="button"
                          onClick={beginBatchDelete}
                          disabled={detail.rows.length === 0 || bulkAction !== null}
                          className="rounded-lg border-2 border-red-400 bg-white px-4 py-2 text-sm font-semibold text-red-700 shadow-sm hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-45"
                        >
                          批量删除
                        </button>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={() => { void handleBatchDelete() }}
                            disabled={selectedRowIds.size === 0 || bulkAction !== null}
                            className="rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-45"
                          >
                            {bulkAction === 'delete' ? '正在删除…' : `删除选中（${selectedRowIds.size}）`}
                          </button>
                          <button
                            type="button"
                            onClick={cancelBatchDelete}
                            disabled={bulkAction !== null}
                            className="rounded-lg border border-gray-300 bg-white px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-45"
                          >
                            取消
                          </button>
                        </>
                      )}
                      <button type="button" onClick={() => { void handleDeleteTable() }} className="rounded-lg border border-red-200 px-3 py-2 text-sm font-medium text-red-700 hover:bg-red-50">
                        删除整张表
                      </button>
                    </div>}
                  </div>

                  {!showPendingReview && showOrganizer && (
                    <FieldOrganizer key={detail.id} tableId={detail.id}
                      onClose={() => setShowOrganizer(false)}
                      onApply={handleOrganized}
                      onDuplicates={key => {
                        setShowOrganizer(false)
                        applyFilter(key, 'duplicate', '')
                      }}
                    />
                  )}
                  {!showPendingReview && <>
                    <form data-guide="filters" onSubmit={handleSearch} className="mt-4 flex flex-wrap gap-2">
                      <select aria-label="筛选列" value={columnKey}
                        onChange={event => {
                          const key = event.target.value
                          applyFilter(key, !key && !acceptsText ? 'contains' : match, searchInput)
                        }}
                        className="max-w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm sm:max-w-56">
                        <option value="">全部列</option>
                        {detail.columns.map(col => <option key={col.key} value={col.key}>{col.label}</option>)}
                      </select>
                      <select aria-label="匹配方式" value={match}
                        onChange={event => applyFilter(columnKey, event.target.value as CustomerMatch, searchInput)}
                        className="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm">
                        {Object.entries(MATCH_LABELS).map(([key, label]) => (
                          <option key={key} value={key} disabled={!columnKey && key !== 'contains' && key !== 'exact'}>{label}</option>
                        ))}
                      </select>
                      {acceptsText && <>
                        <input type="search" maxLength={200} value={searchInput} data-guide="query" aria-label="搜索客户"
                          onChange={event => {
                            const value = event.target.value
                            if (!value && search) applyFilter(columnKey, match, '')
                            else setSearchInput(value)
                          }}
                          placeholder={match === 'exact' ? '输入完整的单元格内容' : '搜索整张表，多个关键词用空格分隔'}
                          className="min-w-0 flex-1 basis-56 rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20"
                        />
                        <button data-guide="submit" type="submit" className="rounded-lg bg-gray-900 px-4 py-2 text-sm font-medium text-white hover:bg-gray-800">搜索</button>
                      </>}
                      {(columnKey || searchInput || hasFilter || match !== 'contains') && (
                        <button type="button" data-guide="clear" onClick={() => applyFilter('', 'contains', '')}
                          className="rounded-lg border border-gray-300 px-4 py-2 text-sm text-gray-700 hover:bg-gray-50">
                          清除
                        </button>
                      )}
                    </form>
                    {hasFilter && <p role="status" className="mt-2 break-words text-sm text-primary">
                      {tableLoading ? '正在筛选…' : `${detail.columns.find(col => col.key === columnKey)?.label || '全部列'} · ${MATCH_LABELS[match]}${search ? `「${search}」` : ''} · 匹配 ${detail.total} / ${detail.row_count} 条${match === 'duplicate' ? '，相同值已排在一起' : ''}`}
                    </p>}
                  </>}

                  {!showPendingReview && isSelectionMode && (
                    <div className="mt-4 flex flex-col gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800 sm:flex-row sm:items-center sm:justify-between">
                      <span>批量删除模式：请勾选客户记录。当前已选 {selectedRowIds.size} 条。</span>
                      <button type="button" onClick={cancelBatchDelete} className="self-start font-semibold text-red-700 underline sm:self-auto">
                        退出批量删除
                      </button>
                    </div>
                  )}
                </div>

                {showPendingReview ? <div ref={pendingReviewRef} className="scroll-mt-4">
                  <PendingReviewTable key={detail.id} tableId={detail.id} onClose={() => setShowPendingReview(false)} onChanged={handlePendingReviewChanged} />
                </div> : <>
                <div className={`relative ${tableLoading ? 'opacity-60' : ''}`}>
                  {tableLoading && (
                    <div className="absolute inset-0 z-40 flex items-center justify-center bg-white/50">
                      <span className="rounded-full bg-white px-4 py-2 text-sm text-gray-600 shadow">正在加载…</span>
                    </div>
                  )}
                  <div className="flex w-full items-stretch">
                    <div className="shrink-0 self-stretch border-r border-gray-300 bg-white">
                      <table ref={utilityTableRef} className="h-full border-collapse text-left">
                        <thead className="sticky top-0 z-10 bg-gray-100">
                          <tr ref={utilityHeaderRef} className="h-16">
                            <th className="w-[5.5rem] border-b border-r border-gray-300 bg-gray-100 px-2 py-3 text-center text-xs font-semibold text-gray-500">{selectionTrainingMode ? '选择' : '回访'}</th>
                            {isSelectionMode && (
                              <th className="w-16 border-b border-r border-gray-300 bg-red-50/80 px-2 py-3 text-center">
                                <SelectionSquare
                                  selected={allPageSelected}
                                  partial={somePageSelected}
                                  label={allPageSelected ? '取消选择当前页全部记录' : '选择当前页全部记录'}
                                  onClick={togglePageSelection}
                                />
                              </th>
                            )}
                            <th title="拖动表头右侧的竖线调整列宽；拖动序号格底部的横线调整行高" className="w-14 border-b border-r border-gray-300 bg-gray-100 px-2 py-3 text-center text-xs font-semibold text-gray-500">#</th>
                          </tr>
                        </thead>
                        <tbody>
                          {detail.rows.length === 0 ? (
                            <tr><td colSpan={isSelectionMode ? 3 : 2} className="h-32 border-b border-gray-300" /></tr>
                          ) : detail.rows.map(row => {
                            const selected = selectedRowIds.has(row.id)
                            return (
                              <tr
                                key={`utility-${row.id}`}
                                ref={node => {
                                  if (node) utilityRowRefs.current.set(row.id, node)
                                  else utilityRowRefs.current.delete(row.id)
                                }}
                                style={{ height: `${customRowHeights[row.id] || 64}px` }}
                                className={`border-b border-gray-300 ${selected ? 'bg-red-50/70' : 'bg-white'}`}
                              >
                                <td className={`w-[5.5rem] border-r border-gray-300 px-2 py-2 text-center ${selected ? 'bg-red-50' : 'bg-white'}`}>
                                  <button
                                    type="button"
                                    onClick={() => selectionTrainingMode
                                      ? returnToPractice({ tableId: detail.id, rowId: row.id })
                                      : navigate('/practice', { state: { customerContext: { training_mode: 'follow_up', industry: '', scale: '', pain_points: [] }, userContext: { follow_up_source: { tableId: detail.id, rowId: row.id } } } })}
                                    className="rounded-md bg-primary px-2.5 py-1.5 text-xs font-medium text-white hover:bg-blue-700"
                                    title={selectionTrainingMode ? '选择这条客户记录并返回对练准备' : '基于这条客户记录开始回访练习'}
                                  >{selectionTrainingMode ? '选择' : '回访'}</button>
                                </td>
                                {isSelectionMode && (
                                  <td className={`w-16 border-r border-gray-300 px-2 py-2 text-center ${selected ? 'bg-red-50' : 'bg-white/80'}`}>
                                    <SelectionSquare
                                      selected={selected}
                                      label={selected ? `取消选择第 ${row.position} 条记录` : `选择第 ${row.position} 条记录`}
                                      onClick={() => toggleRowSelection(row.id)}
                                    />
                                  </td>
                                )}
                                <td className={`relative w-14 border-r border-gray-300 px-2 py-2 text-center text-xs text-gray-500 ${selected ? 'bg-red-50' : 'bg-white'}`}>
                                  {row.position}
                                  <button
                                    type="button"
                                    aria-label={`拖动调整第 ${row.position} 条记录的行高`}
                                    title="拖动调整行高"
                                    onPointerDown={event => startRowResize(row.id, event)}
                                    className="absolute bottom-0 left-0 right-0 z-10 h-2 cursor-row-resize touch-none border-t border-transparent hover:border-primary hover:bg-primary/10"
                                />
                                </td>
                              </tr>
                            )
                          })}
                        </tbody>
                      </table>
                    </div>

                    <div className="min-w-0 flex-1 overflow-x-auto">
                      <table data-guide="grid" ref={dataTableRef} style={{ width: `${dataTableWidth}px` }} className="table-fixed border-collapse text-left">
                        <colgroup>
                          {visibleColumns.map(column => (
                            <col key={column.key} style={{ width: `${visibleColumnWidths.get(column.key) || 160}px` }} />
                          ))}
                          <col style={{ width: `${pendingColumnWidth}px` }} />
                          <col style={{ width: '6rem' }} />
                        </colgroup>
                        <thead className="sticky top-0 z-10 bg-gray-100">
                          <tr data-guide="headers" ref={dataHeaderRef} className="h-16">
                            {visibleColumns.map(column => (
                              <th key={column.key} data-guide={column.key === visibleColumns[visibleColumns.length - 1]?.key ? 'last-column' : undefined} className="relative border-b border-r border-gray-300 px-3 py-2 align-top">
                                <button type="button" data-guide={organizedLabel === column.label ? 'organized' : undefined} onClick={() => { void handleRenameColumn(column) }} className="block w-full break-words pr-3 text-left text-sm font-semibold leading-5 text-gray-800 hover:text-primary" title="点击修改列名">
                                  {column.label}
                                </button>
                                <div className="mt-1 text-[11px] font-normal text-gray-500">
                                  {TYPE_LABELS[column.semantic_type] || column.semantic_type}
                                  {column.confidence < 0.65 ? ' · 低置信度' : ''}
                                </div>
                                <button
                                  type="button"
                                  aria-label={`拖动调整“${column.label}”列宽`}
                                  title="拖动调整列宽"
                                  onPointerDown={event => startColumnResize(column.key, event)}
                                  className="absolute bottom-0 right-0 top-0 z-10 w-3 cursor-col-resize touch-none border-l border-transparent hover:border-primary hover:bg-primary/10"
                                />
                              </th>
                            ))}
                            <th aria-label="待确认内容" title="需要人工确认的内容" className="border-b border-r border-gray-300 bg-amber-100 px-3 py-2 text-left text-xs font-semibold text-amber-900">
                              <div className="flex w-full items-center justify-between gap-4">
                                <span className="whitespace-nowrap">待确认内容</span>
                                {detail.uncertain_count > 0 && <button type="button" data-guide="locate" aria-label="定位待确认内容" onClick={() => setShowPendingReview(true)} className="shrink-0 rounded border border-black bg-white px-3 py-1 text-amber-950 hover:bg-amber-50">定位</button>}
                              </div>
                            </th>
                            <th className="border-b border-gray-300 px-3 py-2 text-center text-xs font-semibold text-gray-500">操作</th>
                          </tr>
                        </thead>
                        <tbody>
                          {detail.rows.length === 0 ? (
                            <tr><td colSpan={visibleColumns.length + 2} className="h-32 px-4 py-12 text-center text-sm text-gray-500">{hasFilter ? '没有匹配的客户记录。' : '这张表格暂时没有客户记录。'}</td></tr>
                          ) : detail.rows.map(row => {
                            const unresolved = visiblePendingItems(row, detail.columns)
                            const selected = selectedRowIds.has(row.id)
                            return (
                              <tr
                                key={row.id}
                                data-guide={row.id === lastAddedRow ? 'new-row' : undefined}
                                ref={node => {
                                  if (node) dataRowRefs.current.set(row.id, node)
                                  else dataRowRefs.current.delete(row.id)
                                }}
                                style={{ height: `${customRowHeights[row.id] || 64}px` }}
                                className={`border-b border-gray-300 ${selected ? 'bg-red-50/70' : 'hover:bg-gray-50/60'}`}
                              >
                                {visibleColumns.map(column => {
                                  const uncertain = unresolved.find(item => item.column_key === column.key)
                                  return (
                                    <td key={column.key} className={`border-r border-gray-300 p-0 align-top ${columnKey === column.key && hasFilter ? 'bg-blue-50' : ''}`}>
                                      <EditableCell value={row.cells[column.key] || ''} uncertain={uncertain} rowHeight={customRowHeights[row.id] || 64} onSave={(value, expected) => handleSaveCell(row, column.key, value, expected)} />
                                    </td>
                                  )
                                })}
                                <td className={`border-r border-gray-300 p-2 align-top ${unresolved.length > 0 ? 'bg-amber-50' : ''}`}>
                                  {unresolved.length === 0 ? (
                                    <span className="block min-h-[2.25rem]" />
                                  ) : (
                                    <div className="space-y-1">
                                      {unresolved.map(item => (
                                        <div key={item.column_key} title={`${item.reason}\n原值：${item.value}`} className="rounded border border-amber-200 bg-amber-100/80 px-2 py-1.5 text-xs text-amber-950">
                                          <div className="flex items-center justify-between gap-2">
                                            <span className="min-w-0 truncate font-semibold">{item.label}</span>
                                            <button type="button" onClick={() => { void confirmUncertain(row, [item.column_key]) }} className="shrink-0 rounded bg-white px-2 py-0.5 font-medium text-amber-900 shadow-sm hover:bg-amber-50">确认</button>
                                          </div>
                                          <p className="mt-0.5 truncate text-amber-800">{item.value}</p>
                                        </div>
                                      ))}
                                      {unresolved.length > 1 && (
                                        <button type="button" onClick={() => { void confirmUncertain(row, [], true) }} className="w-full rounded border border-amber-300 bg-white px-2 py-1 text-xs font-medium text-amber-900 hover:bg-amber-50">确认本行全部内容</button>
                                      )}
                                    </div>
                                  )}
                                </td>
                                <td className="px-2 py-2 text-center align-top">
                                  <button type="button" onClick={() => { void handleDeleteRow(row) }} className="rounded px-2 py-1 text-xs font-medium text-red-600 hover:bg-red-50">删除</button>
                                </td>
                              </tr>
                            )
                          })}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>

                <div className="flex flex-col gap-3 border-t border-gray-200 px-4 py-3 text-sm sm:flex-row sm:items-center sm:justify-between">
                  <p className="text-gray-500">
                    {detail.total === 0
                      ? '0 条记录'
                      : `第 ${(detail.page - 1) * detail.page_size + 1}-${Math.min(detail.page * detail.page_size, detail.total)} 条，共 ${detail.total} 条`}
                  </p>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={page <= 1}
                      onClick={() => setPage(current => Math.max(1, current - 1))}
                      className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm text-gray-700 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      上一页
                    </button>
                    <span className="min-w-[4rem] text-center text-gray-500">{page} / {totalPages}</span>
                    <button
                      type="button"
                      disabled={page >= totalPages}
                      onClick={() => setPage(current => Math.min(totalPages, current + 1))}
                      className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm text-gray-700 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      下一页
                    </button>
                  </div>
                </div>
                </>}
              </section>
            )}
          </>
        )}
          </>
        )}
      </main>
    </div>
  )
}
