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
