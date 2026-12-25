const test = require('node:test')
const assert = require('node:assert/strict')
const { harness, reply, settle } = require('./runtime.cjs')

function nodes(tree) {
  if (tree == null || typeof tree !== 'object') return []
  return Array.isArray(tree) ? tree.flatMap(nodes) : [tree, ...nodes(tree.props?.children)]
}
function text(node) {
  if (node == null || typeof node === 'boolean') return ''
  if (typeof node !== 'object') return String(node)
  return Array.isArray(node) ? node.map(text).join('') : text(node.props?.children)
}
const button = (tree, label) => nodes(tree).find(node => node.type === 'button' && (node.props['aria-label'] === label || text(node) === label))
const clone = value => JSON.parse(JSON.stringify(value))

function model() {
  const rows = [2, 10, 23, 50, 77, 88].map(position => ({
    id: `row-${position}`, position, cells: { name: `客户${position}`, phone: '待核实' }, original_cells: { name: `客户${position}`, phone: '待核实' },
    uncertain: [{ column_key: 'phone', label: '电话', value: '待核实', reason: '请核实号码', reviewed: false },
      ...(position === 2 ? [{ column_key: 'name', label: '姓名', value: '客户2', reason: '请核实姓名', reviewed: false }] : [])],
  }))
  const snapshot = clone(rows.map(row => ({ id: row.id, position: row.position, cells: row.cells })))
  const calls = []
  const api = {
    async getTable(tableId, page = 1, pageSize = 5, search = '', pendingOnly = false) {
      calls.push({ tableId, page, pageSize, search, pendingOnly })
      const selected = pendingOnly ? rows.filter(row => row.uncertain.some(item => !item.reviewed)) : rows
      const current = Math.min(page, Math.max(1, Math.ceil(selected.length / pageSize)))
      return clone({ id: tableId, name: '客户表', columns: [{ key: 'name', label: '客户姓名' }, { key: 'phone', label: '电话' }],
        total: selected.length, row_count: rows.length, uncertain_count: rows.reduce((n, row) => n + row.uncertain.filter(item => !item.reviewed).length, 0),
        rows: selected.slice((current - 1) * pageSize, current * pageSize).map(row => pendingOnly ? { ...row, uncertain: row.uncertain.filter(item => !item.reviewed) } : row), page: current, page_size: pageSize })
    },
    async updateRow(_tableId, id, payload) {
      const row = rows.find(item => item.id === id)
      row.uncertain.forEach(item => { if (payload.confirm_all || payload.confirm_keys?.includes(item.column_key)
        || payload.confirm_items?.some(confirmed => confirmed.column_key === item.column_key && confirmed.label === item.label && confirmed.value === item.value)) item.reviewed = true })
      return clone(row)
    },
    async confirmAllUncertain() {
      rows.forEach(row => row.uncertain.forEach(item => { item.reviewed = true }))
      return { remaining_count: 0, confirmed_count: 7 }
    },
  }
  return { rows, snapshot, calls, api }
}

function childApp(api) {
  const changed = [], closed = []
  const h = harness({ '../../../api/customerTables': { __esModule: true, default: api } })
  const Page = h.load('components/business/customers/PendingReviewTable').default
  const props = { tableId: 'a', onClose: () => closed.push(true), onChanged: data => changed.push(data) }
  async function render() {
    for (let i = 0; i < 3; i++) { h.render(() => Page(props)); h.mount(); await settle() }
    return h.render(() => Page(props))
  }
  return { render, props, changed, closed, h }
}

test('pending API requests a server-side filter with independent pagination', async () => {
  const h = harness()
  let request
  h.client.defaults.adapter = async config => { request = config; return reply(config, {}) }
  await h.load('api/customerTables').default.getTable('table', 2, 5, '', true)
  assert.equal(request.params.pending_only, true)
  assert.equal(request.params.page, 2)
  assert.equal(request.params.page_size, 5)
})

test('pending rows keep original numbers, paginate, leave after confirmation, and bulk close without deleting customers', async t => {
  const previousWindow = global.window
  global.window = { ...previousWindow, confirm: () => true }
  t.after(() => { global.window = previousWindow })
  const data = model(), app = childApp(data.api)
  let tree = await app.render()
  assert.equal(data.calls[0].pendingOnly, true)
  assert.equal(data.calls[0].search, '')
  assert.ok(text(tree).includes('共 6 条客户记录'))
  button(tree, '下一页').props.onClick()
  tree = await app.render()
  assert.ok(text(tree).includes('客户88'))
  button(tree, '确认原序号88的电话').props.onClick()
  tree = await app.render()
  assert.equal(data.calls.at(-1).page, 2)
  assert.ok(text(tree).includes('1 / 1'))
  assert.ok(!text(tree).includes('客户88'))
  assert.equal(app.closed.length, 0)
  button(tree, '确认原序号2的电话').props.onClick()
  tree = await app.render()
  assert.ok(text(tree).includes('客户2'))
  assert.equal(button(tree, '确认原序号2的电话'), undefined)
  assert.ok(button(tree, '确认原序号2的姓名'))
  button(tree, '确认原序号2的姓名').props.onClick()
  tree = await app.render()
  assert.equal(button(tree, '确认原序号2的姓名'), undefined)
  button(tree, '批量确认全部待确认内容').props.onClick()
  await app.render()
  assert.equal(app.changed.at(-1).total, 0)
  assert.equal(app.closed.length, 1)
  assert.deepEqual(data.rows.map(row => ({ id: row.id, position: row.position, cells: row.cells })), data.snapshot)
})

test('failed confirmation keeps the customer in the pending table', async () => {
  const data = model()
  data.api.updateRow = async () => { throw new Error('offline') }
  const app = childApp(data.api)
  let tree = await app.render()
  button(tree, '确认原序号10的电话').props.onClick()
  tree = await app.render()
  assert.ok(text(tree).includes('确认失败'))
  assert.ok(button(tree, '确认原序号10的电话'))
  assert.equal(app.closed.length, 0)
  assert.equal(app.changed.length, 0)
})

test('confirming one card does not confirm another fragment from the same source column', async () => {
  const data = model()
  data.rows[0].uncertain.push({ column_key: 'phone', label: '备用电话', value: '另一个号码待补', reason: '请核实', reviewed: false })
  const app = childApp(data.api)
  let tree = await app.render()
  button(tree, '确认原序号2的电话').props.onClick()
  tree = await app.render()
  assert.equal(button(tree, '确认原序号2的电话'), undefined)
  assert.ok(button(tree, '确认原序号2的备用电话'))
  assert.equal(data.rows[0].uncertain.find(item => item.label === '备用电话').reviewed, false)
})

test('a late response from a previously selected table cannot close or replace the current table', async () => {
  let resolve
  const data = model()
  const api = { ...data.api, getTable: (id, ...args) => id === 'a' ? new Promise(done => { resolve = done }) : data.api.getTable(id, ...args) }
  const app = childApp(api)
  await app.render()
  app.props.tableId = 'b'
  let tree = await app.render()
  assert.ok(text(tree).includes('客户10'))
  resolve({ id: 'a', rows: [], total: 0, page: 1, page_size: 5, columns: [] })
  await settle()
  tree = await app.render()
  assert.equal(app.closed.length, 0)
  assert.ok(text(tree).includes('客户10'))
})

test('locating opens the embedded table and returning preserves the original page and search', async () => {
  const data = model()
  const calls = []
  const api = { ...data.api,
    listTables: async () => [{ id: 'a', name: '客户表', row_count: 6, uncertain_count: 7 }],
    getTable: async (...args) => { calls.push(args); return data.api.getTable(...args) },
  }
  const h = harness({
    '../../api/customerTables': { __esModule: true, default: api },
    'react-router-dom': { useNavigate: () => () => {}, useLocation: () => ({ state: null }), useParams: () => ({}) },
    '../../components/business/customers/PendingReviewTable': { __esModule: true, default: 'PendingReviewTable' },
  })
  const Page = h.load('pages/Customers/CustomerManagementPage').default
  async function render() {
    for (let i = 0; i < 5; i++) { h.render(() => Page({})); h.mount(); await settle() }
    return h.render(() => Page({}))
  }
  let tree = await render()
  button(tree, '下一页').props.onClick()
  tree = await render()
  const originalPage = calls.at(-1)[1]
  assert.equal(originalPage, 2)
  button(tree, '定位待确认内容').props.onClick()
  tree = await render()
  const nested = nodes(tree).find(node => node.type === 'PendingReviewTable')
  assert.equal(nested.props.tableId, 'a')
  assert.equal(nodes(tree).filter(node => node.type === 'textarea').length, 0)
  nested.props.onClose()
  tree = await render()
  assert.equal(nodes(tree).find(node => node.type === 'PendingReviewTable'), undefined)
  assert.ok(text(tree).includes('2 / 2'))
  assert.equal(calls.at(-1)[1], originalPage)
  const search = nodes(tree).find(node => node.type === 'input' && node.props.type === 'search')
  search.props.onChange({ target: { value: '客户88' } })
  tree = await render()
  nodes(tree).find(node => node.type === 'form').props.onSubmit({ preventDefault() {} })
  tree = await render()
  assert.equal(calls.at(-1)[3], '客户88')
  button(tree, '定位待确认内容').props.onClick()
  tree = await render()
  nodes(tree).find(node => node.type === 'PendingReviewTable').props.onClose()
  tree = await render()
  assert.equal(nodes(tree).find(node => node.type === 'input' && node.props.type === 'search').props.value, '客户88')
  assert.equal(calls.at(-1)[3], '客户88')
})


test('customer columns compact blank values and expand for populated pages without table width inflation', async () => {
  const columns = [
    { key: 'phone', label: '电话', semantic_type: 'phone', confidence: 1 },
    { key: 'date', label: '报课时间（2）', semantic_type: 'date', confidence: 1 },
    { key: 'note', label: '沟通记录', semantic_type: 'note', confidence: 1 },
    { key: 'amount', label: '报课金额', semantic_type: 'amount', confidence: 0.5 },
  ]
  const api = {
    listTables: async () => [{ id: 'a', name: '客户表', row_count: 6, columns, uncertain_count: 0 }],
    getTable: async (_id, page = 1) => ({ id: 'a', name: '客户表', columns, total: 6, row_count: 6,
      page, page_size: 5, uncertain_count: 0,
      rows: [{ id: `row-${page}`, position: page, uncertain: [], original_cells: {},
        cells: page === 1 ? { phone: '  ', note: '\n' }
          : { phone: '13800138000', date: '2026-12-20', note: '需要沟通孩子学习情况和后续课程安排', amount: '0' } }],
    }),
  }
  const h = harness({
    '../../api/customerTables': { __esModule: true, default: api },
    'react-router-dom': { useNavigate: () => () => {}, useLocation: () => ({ state: null }), useParams: () => ({}) },
  })
  const Page = h.load('pages/Customers/CustomerManagementPage').default
  async function render() {
    for (let i = 0; i < 5; i++) { h.render(() => Page({})); h.mount(); await settle() }
    return h.render(() => Page({}))
  }
  let tree = await render()
  const widths = tree => nodes(tree).filter(node => node.type === 'col').map(node => parseFloat(node.props.style.width) * (node.props.style.width.endsWith('rem') ? 16 : 1))
  const blankWidths = widths(tree)
  assert.deepEqual(blankWidths, [80, 129, 92, 115, 104, 96])
  const table = nodes(tree).find(node => node.type === 'table' && node.props.className.includes('table-fixed'))
  assert.ok(!table.props.className.includes('min-w-full'))
  assert.equal(table.props.style.width, '616px')
  button(tree, '下一页').props.onClick()
  tree = await render()
  const populatedWidths = widths(tree)
  assert.deepEqual(populatedWidths.slice(0, 2), [125, 129])
  assert.ok(populatedWidths[2] >= 224)
  assert.equal(populatedWidths[3], 115)
  button(tree, '上一页').props.onClick()
  tree = await render()
  assert.deepEqual(widths(tree), blankWidths)
})


test('short customer fields fit their headers and values while long and narrative fields keep their widths', async () => {
  const fields = [
    ['grade', '年级', 'text', '7', '八年级', 80],
    ['employee', '员工姓名', 'person', '喻顾鑫', '李老师', 92],
    ['parent', '家长信息', 'person', '张芷毓妈妈', '陈女士', 102],
    ['level', '客户等级', 'status', 'c', 'A', 92],
    ['subject', '薄弱学科', 'text', '英语', '数学', 92],
    ['identifier', '编号', 'identifier', 'AB1234', '0', 83],
    ['long', '其他信息', 'text', '短', '这是一个很长的信息字段需要保留原有的阅读空间以及完整的显示宽度', 280],
    ['note', 'TMK沟通记录1次', 'note', '目前初二的课程学的差不多了，五月份有安排暑假班的打算'.repeat(3), '', 360],
    ['shortNote', '沟通记录2次', 'note', '稍后联系', '', 224],
    ['multiline', '多行', 'text', '第一行\n第二行', '', 132],
  ]
  const columns = fields.map(([key, label, semantic_type]) => ({ key, label, semantic_type, confidence: 1 }))
  const rows = [3, 4].map((index, position) => ({ id: `r-${position}`, position: position + 1,
    cells: Object.fromEntries(fields.map(field => [field[0], field[index]])), original_cells: {}, uncertain: [] }))
  const api = {
    listTables: async () => [{ id: 'a', name: '客户表', row_count: 2, columns, uncertain_count: 0 }],
    getTable: async () => ({ id: 'a', name: '客户表', columns, rows, total: 2, row_count: 2, page: 1, page_size: 5, uncertain_count: 0 }),
  }
  const h = harness({
    '../../api/customerTables': { __esModule: true, default: api },
    'react-router-dom': { useNavigate: () => () => {}, useLocation: () => ({ state: null }), useParams: () => ({}) },
  })
  const Page = h.load('pages/Customers/CustomerManagementPage').default
  for (let i = 0; i < 5; i++) { h.render(() => Page({})); h.mount(); await settle() }
  const tree = h.render(() => Page({}))
  const widths = nodes(tree).filter(node => node.type === 'col').slice(0, fields.length).map(node => parseFloat(node.props.style.width))
  assert.deepEqual(widths, fields.map(field => field[5]))
})


test('customer filters, duplicate groups and adding a row use the complete table', async () => {
  const data = model()
  const calls = []
  const api = {
    ...data.api,
    listTables: async () => [{ id: 'a', name: '客户表', row_count: 6, uncertain_count: 7 }],
    getTable: async (...args) => {
      calls.push(args)
      const detail = await data.api.getTable(...args)
      return args[3] ? { ...detail, rows: detail.rows.slice(0, 1), total: 1 } : detail
    },
    addRow: async () => {
      const row = { id: 'new', position: 89, cells: {}, original_cells: {}, uncertain: [] }
      data.rows.push(row)
      return row
    },
  }
  const h = harness({
    '../../api/customerTables': { __esModule: true, default: api },
    'react-router-dom': { useNavigate: () => () => {}, useLocation: () => ({ state: null }), useParams: () => ({}) },
    '../../components/business/customers/FieldOrganizer': { __esModule: true, default: 'FieldOrganizer' },
  })
  const Page = h.load('pages/Customers/CustomerManagementPage').default
  async function render() {
    for (let i = 0; i < 5; i++) { h.render(() => Page({})); h.mount(); await settle() }
    return h.render(() => Page({}))
  }
  let tree = await render()
  button(tree, '整理重复字段').props.onClick()
  tree = await render()
  nodes(tree).find(node => node.type === 'FieldOrganizer').props.onDuplicates('phone')
  tree = await render()
  assert.deepEqual(calls.at(-1), ['a', 1, 5, '', false, 'phone', 'duplicate'])
  button(tree, '清除').props.onClick()
  tree = await render()
  const change = (name, value) => nodes(tree).find(node => node.props?.['aria-label'] === name).props.onChange({ target: { value } })
  change('筛选列', 'name')
  tree = await render()
  change('匹配方式', 'exact')
  tree = await render()
  change('搜索客户', ' 客户88 ')
  tree = await render()
  nodes(tree).find(node => node.type === 'form').props.onSubmit({ preventDefault() {} })
  tree = await render()
  assert.deepEqual(calls.at(-1), ['a', 1, 5, '客户88', false, 'name', 'exact'])
  assert.ok(text(tree).includes('匹配 1 / 6 条'))
  button(tree, '新增行').props.onClick()
  await settle()
  tree = await render()
  assert.deepEqual(calls.at(-1), ['a', 2, 5, '', false, '', 'contains'])
  assert.ok(text(tree).includes('新增第 89 行'))
  assert.ok(text(tree).includes('共 7 条'))
})

test('organizer scans without saving and only submits selected fields', async () => {
  const applied = [], submitted = []
  const changes = ['城市', '意向'].map(label => ({ label, target: label, source: '备注', new_column: true, filled: 2, reviewed: 0, skipped: 0 }))
  const api = {
    previewRepeatedFields: async () => ({ changes, duplicates: [] }),
    deriveRepeatedFields: async (id, labels) => {
      submitted.push([id, ...labels])
      return { changes: [changes[1]] }
    },
  }
  const h = harness({ '../../../api/customerTables': { __esModule: true, default: api } })
  const Panel = h.load('components/business/customers/FieldOrganizer').default
  const render = () => h.render(() => Panel({ tableId: 'a', onApply: result => applied.push(result) }))
  render()
  h.mount()
  await settle()
  let tree = render()
  assert.equal(button(tree, '将选中字段归列（0）').props.disabled, true)
  nodes(tree).filter(node => node.props?.type === 'checkbox')[1].props.onChange()
  tree = render()
  assert.deepEqual(submitted, [])
  button(tree, '将选中字段归列（1）').props.onClick()
  await settle()
  assert.deepEqual(submitted, [['a', '意向']])
  assert.deepEqual(applied, [[changes[1]]])
})
