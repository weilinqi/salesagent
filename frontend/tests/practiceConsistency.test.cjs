const test = require('node:test')
const assert = require('node:assert/strict')
const { harness } = require('./runtime.cjs')

function contents(node) {
  if (Array.isArray(node)) return node.flatMap(contents)
  if (node == null || typeof node === 'boolean') return []
  return typeof node === 'object' ? [node, ...contents(node.props.children)] : [node]
}

test('next question skips known facts and checked questions across sidebar sections', () => {
  const h = harness()
  const Sidebar = h.load('components/business/practice/PracticeSidebar').default
  const topics = [
    { code: 'student_grade', question: '孩子读几年级？' },
    { code: 'budget_range', question: '预算是多少？', answered: true },
    { code: 'schedule', question: '什么时候方便？' },
  ]
  const deal = {
    stage: 'opening',
    slots: [{ key: 'student_grade', label: '年级', value: '初二', filled: true, source: 'preparation' }],
    gaps: [{ key: 'budget_range', ask: '预算是多少？' }],
  }
  const render = () => contents(h.render(() => Sidebar({
    topics, deal, guidance: { script: '预算是多少?', parent_facts: [] }, collapsed: false,
  })))
  const initial = render()
  assert.equal(initial.filter(value => value === topics[2].question).length, 1)
  assert.ok(!initial.includes(topics[0].question) && !initial.includes(topics[1].question))
  initial.find(node => node.props?.label?.startsWith('已知客户信息')).props.onClick()
  const facts = render()
  assert.ok(facts.includes('准备资料') && facts.includes('初二'))
  assert.ok(!facts.includes('对话中已确认'))
})

function drawRadar(t, scores) {
  const h = harness()
  const Chart = h.load('components/business/practice/ScoreChart').default
  const tree = contents(h.render(() => Chart({ size: 360, scores })))
  const points = []
  const ctx = new Proxy({ arc: (x, y) => points.push([x, y]) }, {
    get: (target, key) => target[key] ?? (() => {}),
  })
  const oldWindow = global.window
  t.after(() => { if (oldWindow === undefined) delete global.window; else global.window = oldWindow })
  global.window = { devicePixelRatio: 2 }
  const canvas = { getContext: () => ctx }
  tree.find(node => node.type === 'canvas').props.ref.current = canvas
  h.mount()
  assert.equal(canvas.width, 720)
  return { tree, radii: points.map(([x, y]) => Math.round(Math.hypot(x - 180, y - 180))) }
}

test('radar keeps the full scale for high scores and includes zero in the mean', t => {
  const { tree, radii } = drawRadar(t, {
    opening: 50, discovery: 50, presentation: 60, objection: 40, closing: 0, rapport: 50,
  })
  assert.ok(tree.includes('41.7'))
  assert.ok(tree.includes('图中刻度 0–100 分 · 每圈 20 分'))
  assert.deepEqual(radii, [65, 65, 78, 52, 0, 65])
})

test('the low scores from the profile screenshot fill a labelled 0–20 radar without changing the marks', t => {
  const scores = { opening: 5, discovery: 5, presentation: 15, objection: 4, closing: 0.5, rapport: 2.5 }
  const { tree, radii } = drawRadar(t, scores)
  assert.ok(tree.includes('5.3'))
  assert.deepEqual(tree.filter(value => typeof value === 'number'), Object.values(scores))
  assert.ok(tree.includes('图中刻度 0–20 分 · 每圈 5 分'))
  assert.deepEqual(radii, [33, 33, 98, 26, 3, 16])
})
