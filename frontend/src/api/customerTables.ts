import axios from 'axios'

const API_BASE = '/api/v1/customer-tables'

export interface CustomerColumn {
  key: string
  label: string
  source_header?: string | null
  semantic_type: string
  confidence: number
  derived_from?: string | null
}

export interface UncertainItem {
  column_key: string
  label: string
  value: string
  reason: string
  reviewed: boolean
}

export interface CustomerRow {
  id: string
  position: number
  cells: Record<string, string>
  original_cells: Record<string, string>
  uncertain: UncertainItem[]
}

export interface CustomerTableSummary {
  id: string
  name: string
  source_filename?: string | null
  source_sheet?: string | null
  header_row?: number | null
  columns: CustomerColumn[]
  row_count: number
  uncertain_count: number
  created_at: string
  updated_at: string
}

export interface CustomerTableDetail extends CustomerTableSummary {
  rows: CustomerRow[]
  total: number
  page: number
  page_size: number
}


export type CustomerMatch = 'contains' | 'exact' | 'empty' | 'nonempty' | 'duplicate'

export interface FieldPreview {
  changes: {
    label: string
    source: string
    target: string
    new_column: boolean
    filled: number
    reviewed: number
    skipped: number
  }[]
  duplicates: { key: string; label: string; groups: number; rows: number }[]
}

export interface CustomerTableImportResult extends CustomerTableDetail {
  imported_tables: CustomerTableSummary[]
  added_rows: number
  filled_cells: number
  synced_tables: number
}
export interface RowUpdatePayload {
  cells?: Record<string, string>
  expected_cells?: Record<string, string>
  confirm_keys?: string[]
  confirm_items?: Pick<UncertainItem, 'column_key' | 'label' | 'value'>[]
  confirm_all?: boolean
}

export interface BatchConfirmResponse {
  confirmed_count: number
  remaining_count: number
}

export interface BatchDeleteResponse {
  deleted_count: number
  remaining_rows: number
}

export interface RowDetails {
  contact_hint?: string
  full_history?: string
  pending_labels?: string[]
}

export interface FollowUpArchiveItem {
  advice?: { is_renewal: boolean; book_title: string; next_action: string; next_contact: string }
  table_id: string
  row_id: string
  source_table: string
  customer_name: string
  grade: string
  phone: string
  subject: string
  follow_up_count: number
  last_follow_up_at?: string | null
  archive_type: 'memo' | 'advice'
}

export interface FollowUpArchiveResponse {
  items: FollowUpArchiveItem[]
  total: number
  page: number
  page_size: number
  available_grades: string[]
  available_tables: CustomerTableSummary[]
}

const api = {
  async listTables(): Promise<CustomerTableSummary[]> {
    const response = await axios.get(API_BASE)
    return response.data
  },

  async importTable(file: File): Promise<CustomerTableImportResult> {
    const form = new FormData()
    form.append('file', file)
    const response = await axios.post(`${API_BASE}/import`, form)
    return response.data
  },

  async getFollowUpArchives(params: {
    tableId?: string
    keyword?: string
    grade?: string
    archiveStatus?: 'all' | 'practiced' | 'unpracticed'
    followUpFrom?: string
    followUpTo?: string
    page?: number
    pageSize?: number
  } = {}): Promise<FollowUpArchiveResponse> {
    const response = await axios.get(`${API_BASE}/follow-up-archives`, {
      params: {
        table_id: params.tableId || undefined,
        keyword: params.keyword || '',
        grade: params.grade || '',
        archive_status: params.archiveStatus || 'all',
        follow_up_from: params.followUpFrom || undefined,
        follow_up_to: params.followUpTo || undefined,
        page: params.page || 1,
        page_size: params.pageSize || 20,
      },
    })
    return response.data
  },

  async getFollowUpArchivePdf(tableId: string, rowId: string, signal?: AbortSignal, preparation?: {
    profile?: Partial<Record<string, string>>; background?: unknown; bubbles?: string[]
  }): Promise<Blob> {
    const response = await axios.request<Blob>({
      url: `${API_BASE}/follow-up-archives/${tableId}/${rowId}/pdf`,
      method: preparation ? 'POST' : 'GET', data: preparation,
      responseType: 'blob', signal,
    })
    const pdf: Blob = response.data
    if (!pdf.size || await pdf.slice(0, 5).text() !== '%PDF-') {
      throw new Error('未收到有效的回访纪要 PDF，请重新加载后重试。')
    }
    return pdf
  },

  async saveFollowUpPreparation(tableId: string, rowId: string, preparation: {
    profile?: Partial<Record<string, string>>; background?: unknown; bubbles?: string[]
  }): Promise<void> {
    await axios.post(`${API_BASE}/follow-up-archives/${tableId}/${rowId}/preparation`, preparation)
  },

  async getPracticeProfile(tableId: string, rowId: string, signal: AbortSignal) {
    const { data } = await axios.get<RowDetails & { table_name: string; profile: import('../components/business/practice/CustomerPreparation').PreparationProfile }>(
      `${API_BASE}/${tableId}/rows/${rowId}/practice-profile`, { signal })
    return data
  },

  async getTable(
    tableId: string,
    page = 1,
    pageSize = 50,
    search = '',
    pendingOnly = false,
    columnKey = '',
    match: CustomerMatch = 'contains',
  ): Promise<CustomerTableDetail> {
    const response = await axios.get(`${API_BASE}/${tableId}`, {
      params: { page, page_size: pageSize, search, pending_only: pendingOnly, column_key: columnKey || undefined, match },
    })
    return response.data
  },

  async updateRow(
    tableId: string,
    rowId: string,
    payload: RowUpdatePayload,
  ): Promise<CustomerRow> {
    const response = await axios.patch(`${API_BASE}/${tableId}/rows/${rowId}`, payload)
    return response.data
  },

  async deleteRow(tableId: string, rowId: string): Promise<void> {
    await axios.delete(`${API_BASE}/${tableId}/rows/${rowId}`)
  },

  async confirmAllUncertain(tableId: string): Promise<BatchConfirmResponse> {
    const response = await axios.post(`${API_BASE}/${tableId}/uncertain/confirm-all`)
    return response.data
  },

  async deleteRows(tableId: string, rowIds: string[]): Promise<BatchDeleteResponse> {
    const response = await axios.post(`${API_BASE}/${tableId}/rows/batch-delete`, { row_ids: rowIds })
    return response.data
  },

  async addRow(tableId: string): Promise<CustomerRow> {
    const response = await axios.post(`${API_BASE}/${tableId}/rows`, { cells: {} })
    return response.data
  },

  async addColumn(
    tableId: string,
    label: string,
    semanticType = 'text',
  ): Promise<CustomerTableDetail> {
    const response = await axios.post(`${API_BASE}/${tableId}/columns`, {
      label,
      semantic_type: semanticType,
    })
    return response.data
  },

  async previewRepeatedFields(tableId: string): Promise<FieldPreview> {
    const response = await axios.get(`${API_BASE}/${tableId}/columns/derive-repeated-fields`)
    return response.data
  },

  async deriveRepeatedFields(tableId: string, labels: string[]): Promise<CustomerTableDetail & Pick<FieldPreview, 'changes'>> {
    const response = await axios.post(`${API_BASE}/${tableId}/columns/derive-repeated-fields`, { labels })
    return response.data
  },

  async renameColumn(
    tableId: string,
    columnKey: string,
    label: string,
  ): Promise<CustomerTableSummary> {
    const response = await axios.patch(`${API_BASE}/${tableId}/columns/${columnKey}`, { label })
    return response.data
  },

  async deleteTable(tableId: string): Promise<void> {
    await axios.delete(`${API_BASE}/${tableId}`)
  },
}

export default api
