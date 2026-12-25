import { useEffect, useState } from 'react'
import customerTableApi from '../../../api/customerTables'
import type { FieldPreview } from '../../../api/customerTables'

interface Props {
  tableId: string
  onDuplicates: (key: string) => void
  onApply: (changes: FieldPreview['changes']) => void
  onClose: () => void
}

export default function FieldOrganizer({ tableId, onDuplicates, onApply, onClose }: Props) {
  const [preview, setPreview] = useState<FieldPreview | null>(null)
  const [selected, setSelected] = useState<string[]>([])
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [scan, setScan] = useState(0)

  useEffect(() => {
    let active = true
    setSelected([])
    setPreview(null)
    setError('')
    customerTableApi.previewRepeatedFields(tableId)
      .then(result => { if (active) setPreview(result) })
      .catch(() => { if (active) setError('扫描失败，请重新扫描。') })
    return () => { active = false }
  }, [tableId, scan])

  const apply = async () => {
    if (saving || !selected.length) return
    setSaving(true)
    setError('')
    try {
      const result = await customerTableApi.deriveRepeatedFields(tableId, selected)
      onApply(result.changes)
    } catch (err: any) {
      const detail = err?.response?.data?.detail
      setError(typeof detail === 'string' ? detail : '整理失败，请重新扫描。')
    } finally {
      setSaving(false)
    }
  }

  return (
    <section aria-label="整理重复字段" className="mt-4 space-y-3 rounded-lg border border-violet-200 bg-violet-50/50 p-4 text-sm text-gray-700">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="mr-auto font-semibold text-gray-900">整表扫描</h3>
        <button type="button" disabled={saving} onClick={() => setScan(n => n + 1)} className="text-violet-800 hover:underline">重新扫描</button>
        <button type="button" disabled={saving} onClick={onClose} className="hover:underline">收起</button>
      </div>
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {!preview && !error && <p role="status">正在检查所有记录…</p>}
      {preview && <>
        <p>按列查看重复值，忽略空白。点击可筛选相关记录，原始行号保留。</p>
        <div data-guide={preview.duplicates.length ? "duplicates" : undefined} className="flex max-h-36 flex-wrap gap-2 overflow-y-auto">
          {preview.duplicates.map(item => (
            <button type="button" key={item.key} disabled={saving} onClick={() => onDuplicates(item.key)}
              className="rounded-md border border-violet-200 bg-white px-3 py-1.5 text-violet-800 hover:border-violet-500">
              {item.label} · {item.groups} 组 / {item.rows} 条
            </button>
          ))}
          {!preview.duplicates.length && <span className="text-gray-500">各列均无重复值。</span>}
        </div>
        <p className="border-t border-violet-100 pt-3">提取至少两行出现的“字段名：内容”，如“预算：5000”。保留原文，跳过已有值和手动清空的单元格。</p>
        {preview.changes.length ? <>
          <div data-guide="pick" className="max-h-52 overflow-y-auto rounded-lg border border-gray-200 bg-white">
            {preview.changes.map(item => (
              <label key={item.label} className="flex cursor-pointer flex-wrap items-center gap-2 border-b border-gray-100 px-3 py-2 last:border-0">
                <input type="checkbox" disabled={saving} checked={selected.includes(item.label)}
                  onChange={() => setSelected(prev => prev.includes(item.label) ? prev.filter(label => label !== item.label) : [...prev, item.label])} />
                <span className="font-medium">{item.source} → {item.new_column ? '新增' : '补入'}「{item.target}」</span>
                <span className="text-xs text-gray-600">填入 {item.filled} 格 · 确认 {item.reviewed} 项 · 跳过 {item.skipped} 格</span>
              </label>
            ))}
          </div>
          <button type="button" disabled={saving || !selected.length} data-guide="apply" onClick={() => { void apply() }}
            className="rounded-md bg-violet-700 px-3 py-2 text-white disabled:opacity-50">
            {saving ? '正在归列…' : `将选中字段归列（${selected.length}）`}
          </button>
        </> : <p className="text-gray-500">没有需要补入的重复字段。</p>}
      </>}
    </section>
  )
}
