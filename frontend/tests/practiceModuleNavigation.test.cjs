const test = require('node:test')
const assert = require('node:assert/strict')
const { harness, storage, settle } = require('./runtime.cjs')

function nodes(tree) {
  if (tree == null || typeof tree !== 'object') return []
  if (Array.isArray(tree)) return tree.flatMap(nodes)
  return [tree, ...nodes(tree.props?.children)]
}
function text(node) {
  if (node == null || typeof node === 'boolean') return ''
  if (typeof node !== 'object') return String(node)
  return Array.isArray(node) ? node.map(text).join('') : text(node.props?.children)
}
const entry = rowId => ({ customerContext: { training_mode: 'follow_up' }, userContext: { follow_up_source: { tableId: 'table', rowId } } })
const draft = rowId => ({ profile: { customer_name: rowId, identity: '采购经理', product: '设备', history_summary: '', current_progress: '', expectation: '预约演示' }, scripts: ['先确认需求'] })

function setup(organize = async ({ row_id }) => draft(row_id)) {
  storage()
  let location = { key: 'customer-a', state: entry('customer-a') }
  const starts = [], routes = []
  const store = {
    scenarios: [{ id: 'scenario' }], selectedRoleConfig: null, isLoadingScenarios: false, scenarioError: null,
    fetchScenarios() {}, resetSession() { store.selectedRoleConfig = null },
    selectScenario() { store.selectedRoleConfig = { position_level: 'middle', personality: 'rational', decision_style: 'value_oriented', voice: 'saved' } },
    setRoleConfig(config) { store.selectedRoleConfig = config }, async startSession(context) { starts.push(context) },
  }
  const h = harness({
    'react-router-dom': { useLocation: () => location, useNavigate: () => (path, options) => { routes.push(path); location = { key: `route-${routes.length}`, state: options?.state || null } } },
    '../../stores/practiceStore': { usePracticeStore: () => store },
    // Explicit module selection must also ignore stale fallback context.
    '../../stores/spinStore': { useSpinStore: () => ({ customerContext: { training_mode: 'follow_up' } }) },
    '../../contexts/AuthContext': { useAuth: () => ({ user: { id: 'user', username: 'salesperson' } }) },
    '../../api/followUps': { organizeFollowUp: organize },
    '../../components/business/practice/CustomerPreparation': { __esModule: true, default: 'CustomerPreparation' },
    '../../components/business/practice/VoiceSelector': { __esModule: true, default: 'VoiceSelector', VOICE_OPTIONS: [] },
  })
  const page = h.load('pages/Practice/PracticePage').default
  async function render() {
    for (let i = 0; i < 4; i++) { h.render(page); h.mount(); await settle() }
    return h.render(page)
  }
  return { h, render, starts, routes, setEntry(rowId) { location = { key: rowId, state: entry(rowId) } } }
}

test('returning from customer follow-up stays on all four modules and clears customer binding', async () => {
  const app = setup()
  let tree = await app.render()
  assert.ok(nodes(tree).some(node => node.type === 'button' && text(node) === '回访纪要 PDF'))
  nodes(tree).find(node => node.type === 'button' && text(node) === '返回选择模块').props.onClick()
  tree = await app.render()
  const cards = nodes(tree).filter(node => node.type === 'button' && text(node).includes('开始准备 →'))
  assert.equal(cards.length, 4)
  assert.ok(!nodes(tree).some(node => node.type === 'CustomerPreparation'))
  cards.find(node => text(node).startsWith('完整销售对练')).props.onClick()
  tree = await app.render()
  assert.ok(!nodes(tree).some(node => node.type === 'button' && text(node) === '回访纪要 PDF'))
  await nodes(tree).find(node => node.type === 'CustomerPreparation').props.onStart({ product: '设备', target: '采购经理', goal: '预约演示' })
  assert.equal(app.starts[0].customerContext.training_mode, 'full')
  assert.equal(app.starts[0].userContext.follow_up_source, undefined)
})

test('late customer organizing response cannot reopen preparation after returning', async () => {
  let resolve
  const app = setup(() => new Promise(done => { resolve = done }))
  let tree = await app.render()
  nodes(tree).find(node => node.type === 'button' && text(node) === '返回选择模块').props.onClick()
  tree = await app.render()
  resolve(draft('customer-a'))
  tree = await app.render()
  assert.equal(nodes(tree).filter(node => node.type === 'button' && text(node).includes('开始准备 →')).length, 4)
  assert.ok(!nodes(tree).some(node => node.type === 'CustomerPreparation'))
})

test('a new customer entry still opens follow-up after returning to module selection', async () => {
  const app = setup()
  let tree = await app.render()
  nodes(tree).find(node => node.type === 'button' && text(node) === '返回选择模块').props.onClick()
  await app.render()
  app.setEntry('customer-b')
  tree = await app.render()
  const preparation = nodes(tree).find(node => node.type === 'CustomerPreparation')
  assert.equal(preparation.props.trainingMode, 'follow_up')
  assert.equal(preparation.props.initialProfile.customer_name, 'customer-b')
})
