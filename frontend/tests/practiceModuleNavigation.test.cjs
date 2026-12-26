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
const draft = rowId => ({ table_name: '招生跟进', profile: { customer_name: rowId, target: '学生家长', product: '数学测评', needs: '', goal: '预约测评' } })

function setup(getPracticeProfile = async (_, rowId) => draft(rowId), initialState = entry('customer-a')) {
  storage()
  let location = { key: 'customer-a', state: initialState }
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
    '../../contexts/AuthContext': { useAuth: () => ({ user: { id: 'user', username: 'salesperson' } }) },
    '../../api/customerTables': { __esModule: true, default: { getPracticeProfile } },
    '../../components/business/practice/CustomerPreparation': { __esModule: true, default: 'CustomerPreparation', restoreProfile: p => p },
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
  await nodes(tree).find(node => node.type === 'CustomerPreparation').props.onStart({ product: '数学测评', target: '学生家长', needs: '', goal: '预约测评' })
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

test('customer selection returns to each original practice mode with the selected row', async () => {
  for (const trainingMode of ['full', 'rejection', 'price_objection']) {
    const selected = {
      selectionReturn: { trainingMode, draft: { goal: '预约试听', needs: '想了解课程' } },
      userContext: { customer_table_source: { tableId: 'table', rowId: 'customer-a' } },
    }
    const app = setup(undefined, selected)
    const tree = await app.render()
    const preparation = nodes(tree).find(node => node.type === 'CustomerPreparation')
    assert.equal(preparation.props.trainingMode, trainingMode)
    assert.equal(preparation.props.initialProfile.customer_name, 'customer-a')
    assert.equal(preparation.props.initialProfile.goal, '预约测评')
    assert.equal(preparation.props.initialProfile.needs, '想了解课程')
    assert.ok(!nodes(tree).some(node => node.type === 'button' && text(node) === '回访纪要 PDF'))
    await preparation.props.onStart(preparation.props.initialProfile)
    assert.equal(app.starts[0].customerContext.training_mode, trainingMode)
  }
})

const historyKey = 'sales-agent-practice-profile-history:user'
const profile = name => ({
  customer_name: name, industry: '教育培训', product: '数学课', target: '学生家长',
  organization: '', needs: '', preferences: '', goal: '预约体验',
})
const button = (tree, label) => nodes(tree).find(node => node.type === 'button' && text(node) === label)
const form = tree => nodes(tree).find(node => node.type === 'CustomerPreparation').props

test('manual entry is the default and no inline customer picker is rendered', async () => {
  const app = setup(undefined, null)
  let tree = await app.render()
  nodes(tree).find(node => node.type === 'button' && text(node).startsWith('价格异议处理')).props.onClick()
  tree = await app.render()
  assert.ok(!button(tree, '外部填写'))
  assert.ok(!button(tree, '从客户列表选择'))
  assert.equal(form(tree).sourceControls, undefined)
  form(tree).onProfileChange(profile('手动录入'))
  tree = await app.render()
  assert.deepEqual(form(tree).initialProfile, profile('手动录入'))
  await form(tree).onStart(form(tree).initialProfile)
  const saved = JSON.parse(localStorage.getItem(historyKey))
  assert.deepEqual(saved.map(row => [row.trainingMode, row.profile.customer_name]), [['price_objection', '手动录入']])
  assert.equal(app.starts[0].userContext.customer_table_source, undefined)
})

test('a table-origin session stays out of filling history even after manual edits', async () => {
  const app = setup()
  const tree = await app.render()
  await form(tree).onStart(profile('编辑后的表格资料'))
  assert.equal(app.starts[0].userContext.preparation_origin, 'table')
  assert.equal(localStorage.getItem(historyKey), null)
})

test('history keeps legacy manual entries for each module and excludes old table rows', async () => {
  const app = setup(undefined, null)
  const cases = [['full', '完整销售对练'], ['rejection', '拒绝挽回'], ['price_objection', '价格异议处理'], ['follow_up', '回访与跟进']]
  const seed = cases.map(([mode]) => ({ id: mode, createdAt: new Date().toISOString(), trainingMode: mode, profile: profile(mode) }))
  seed.unshift({ ...seed[0], id: 'table', profile: profile('表格记录'), customerRow: { tableId: 't', rowId: 'r' } })
  localStorage.setItem(historyKey, JSON.stringify(seed))
  for (const [mode, title] of cases) {
    let tree = await app.render()
    nodes(tree).find(node => node.type === 'button' && text(node).startsWith(title)).props.onClick()
    tree = await app.render()
    button(tree, '历史填写').props.onClick()
    tree = await app.render()
    const items = nodes(tree).filter(node => node.type === 'li')
    assert.equal(items.length, 1)
    assert.ok(text(items[0]).startsWith(mode))
    button(tree, '返回选择模块').props.onClick()
  }
})

test('deleting an applied history entry preserves the draft and other modules without re-saving it on start', async t => {
  const app = setup(undefined, null)
  const target = { id: 'one', createdAt: new Date().toISOString(), trainingMode: 'full', profile: profile('学生甲') }
  const other = { ...target, trainingMode: 'follow_up' }
  localStorage.setItem(historyKey, JSON.stringify([target, other]))
  const originalWindow = global.window
  t.after(() => { global.window = originalWindow })
  let confirmed = false
  global.window = { confirm: message => { assert.ok(message.includes('学生甲')); return confirmed } }
  let tree = await app.render()
  nodes(tree).find(node => node.type === 'button' && text(node).startsWith('完整销售对练')).props.onClick()
  tree = await app.render()
  button(tree, '历史填写').props.onClick()
  tree = await app.render()
  button(tree, '填入').props.onClick()
  tree = await app.render()
  button(tree, '历史填写').props.onClick()
  tree = await app.render()
  button(tree, '删除').props.onClick()
  assert.deepEqual(JSON.parse(localStorage.getItem(historyKey)), [target, other])
  confirmed = true
  button(tree, '删除').props.onClick()
  tree = await app.render()
  assert.ok(text(tree).includes('本模块暂无手动填写记录'))
  assert.deepEqual(form(tree).initialProfile, target.profile)
  await form(tree).onStart(target.profile)
  assert.deepEqual(JSON.parse(localStorage.getItem(historyKey)), [other])
})


test('knowledge drill keeps the parent concern and opens the matching module', async () => {
  const h = harness({ 'react-router-dom': { Link: 'Link' } })
  const { DrillLink } = h.load('components/business/practice/MethodPractice')
  for (const [book, mode] of [['customer_success', 'follow_up'], ['negotiation', 'price_objection'], ['emotional', 'rejection'], ['influence', 'full']]) {
    const link = DrillLink({ book, goal: '了解顾虑', scenario: '没看到进步，别家还便宜' })
    const app = setup(undefined, link.props.state)
    const prepare = nodes(await app.render()).find(n => n.type === 'CustomerPreparation')
    assert.equal(prepare.props.trainingMode, mode)
    assert.equal(prepare.props.initialProfile.needs, '没看到进步，别家还便宜')
    if (mode === 'follow_up') assert.equal(prepare.props.initialProfile.history_summary, prepare.props.initialProfile.needs)
  }
})


test('a failed customer switch clears the previous profile, contact hint and archive binding', async () => {
  const app = setup(async (_, id) => {
    if (id === 'customer-b') throw new Error('row unavailable')
    return { ...draft(id), contact_hint: '尾号 8000', full_history: '仅属于第一位学生的沟通' }
  })
  let tree = await app.render()
  assert.match(text(tree), /尾号 8000/)
  assert.match(text(tree), /仅属于第一位学生的沟通/)
  app.setEntry('customer-b')
  tree = await app.render()
  assert.match(text(tree), /客户表格读取失败/)
  assert.doesNotMatch(text(tree), /尾号 8000|仅属于第一位学生的沟通|回访纪要 PDF/)
  assert.equal(nodes(tree).find(n => n.type === 'CustomerPreparation').props.initialProfile.customer_name, undefined)
})

test('switching customers ignores stale responses and excludes lookup details from sessions', async () => {
  let resolveA
  const app = setup(async (_, id) => id === 'customer-a' ? new Promise(resolve => { resolveA = resolve }) :
    { ...draft(id), contact_hint: '尾号 9000', full_history: '完整记录仅供核对' })
  await app.render()
  app.setEntry('customer-b')
  await app.render()
  resolveA({ ...draft('customer-a'), contact_hint: '尾号 8000' })
  const tree = await app.render()
  assert.match(text(tree), /尾号 9000/)
  assert.doesNotMatch(text(tree), /尾号 8000/)
  const form = nodes(tree).find(n => n.type === 'CustomerPreparation')
  assert.equal(form.props.initialProfile.customer_name, 'customer-b')
  await form.props.onStart(form.props.initialProfile)
  assert.equal(app.starts[0].userContext.follow_up_source.rowId, 'customer-b')
  assert.doesNotMatch(JSON.stringify(app.starts[0]), /尾号|完整记录仅供核对/)
})


test('a branch or company is not substituted for a missing student school', async () => {
  const app = setup(async () => ({
    table_name: '示例表', profile: { customer_name: '小禾家长', student_name: '小禾', organization: '西区分公司', school: '' },
  }))
  const tree = await app.render()
  const form = nodes(tree).find(node => node.type === 'CustomerPreparation')
  assert.equal(form.props.initialProfile.organization, '')
  assert.equal(form.props.initialProfile.school, '')
})
