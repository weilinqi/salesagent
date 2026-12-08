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

test('archive API sends selected table together with the other filters', async () => {
  const h = harness()
  let request
  h.client.defaults.adapter = async config => { request = config; return reply(config, { items: [] }) }
  await h.load('api/customerTables').default.getFollowUpArchives({ tableId: 'source-a', keyword: '张', grade: 'A', page: 2 })
  assert.equal(request.params.table_id, 'source-a')
  assert.equal(request.params.keyword, '张')
  assert.equal(request.params.grade, 'A')
  assert.equal(request.params.page, 2)
})

test('switching source resets grade and page, and late old results cannot replace selected customers', async () => {
  const calls = [], delayed = []
  let first = true
  const response = id => ({
    items: [{ table_id: id, row_id: 'row', source_table: id, customer_name: id === 'a' ? '客户甲' : '客户乙', archive_type: 'advice', follow_up_count: 0 }],
    total: 1, page: 1, page_size: 15, available_grades: [id === 'a' ? 'A' : 'B'],
    available_tables: [{ id: 'a', name: '来源一', row_count: 1 }, { id: 'b', name: '来源二', row_count: 1 }],
  })
  const api = { getFollowUpArchives: params => {
    calls.push(params)
    if (params.tableId === 'a' && !first) return new Promise(resolve => delayed.push(() => resolve(response('a'))))
    first = false
    return Promise.resolve(response(params.tableId))
  } }
  const h = harness({ '../../../api/customerTables': { __esModule: true, default: api } })
  const Page = h.load('components/business/customers/FollowUpArchive').default
  const render = () => h.render(() => Page({ initialTableId: 'a', onBack() {} }))
  render(); h.mount(); await settle()
  let tree = render()
  assert.equal(calls[0].tableId, 'a')
  const source = nodes(tree).find(node => node.type === 'select' && node.props['aria-label'] === '按来源表格筛选客户')
  assert.equal(source.props.value, 'a')
  assert.ok(text(source).includes('来源一') && text(source).includes('来源二'))
  const grade = nodes(tree).find(node => node.type === 'select' && text(node).includes('全部等级'))
  grade.props.onChange({ target: { value: 'A' } })
  render(); h.mount(); await settle()
  tree = render()
  nodes(tree).find(node => node.type === 'select' && node.props['aria-label'] === '按来源表格筛选客户').props.onChange({ target: { value: 'b' } })
  render(); h.mount(); await settle()
  delayed.forEach(resolve => resolve()); await settle()
  tree = render()
  assert.equal(calls.at(-1).tableId, 'b')
  assert.equal(calls.at(-1).grade, '')
  assert.equal(calls.at(-1).page, 1)
  assert.ok(text(tree).includes('客户乙'))
  assert.ok(!text(tree).includes('客户甲'))
})
