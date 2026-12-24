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

test('instant guidance responds before model output and handles invalid saved advice', () => {
  const h = harness()
  const Sidebar = h.load('components/business/practice/PracticeSidebar').default
  const props = {
    collapsed: false, status: 'updating', lastSeller: '直接报名吧，保证能提高。',
    guidance: { reply_id: '1', reply_content: '孩子英语基础能跟上吗(exhale)？', parent_facts: [], script: '' },
    deal: { stage: 'opening', slots: ['current_score','pain_point','weak_subjects','target_goal'].map(key =>
      ({ key, label: key, ask: '待了解？', filled: false })), gaps: [] },
  }
  const render = () => contents(h.render(() => Sidebar(props)))
  const view = render()
  assert.ok(view.includes('上一轮反馈'))
  assert.ok(view.some(item => typeof item === 'string' && item.includes('独立做题')))
  assert.equal(view.filter(item => item === '看问法').length, 3)
  view.find(node => node.type === 'button' && node.props.children === '换一种说法').props.onClick()
  assert.ok(render().some(item => typeof item === 'string' && item.includes('最近的作业')))
  props.status = 'updated'
  props.guidance.script = '周六xxx点来校区，免费测评。'
  render().find(node => node.type === 'button' && node.props.children === '查看推荐原因').props.onClick()
  assert.doesNotMatch(render().filter(item => typeof item === 'string').join(''), /xxx|exhale|免费测评/)
})

test('specialist coaching follows the customer and respects refusal', () => {
  const { liveCoach } = harness().load('components/business/practice/liveCoach')
  assert.match(liveCoach('price_objection', '太贵了').script, /费用/)
  assert.match(liveCoach('follow_up', '你好').script, /上次/)
  assert.match(liveCoach('rejection', '先不考虑').script, /犹豫/)
  assert.match(liveCoach('full', '英语阅读难').script, /生词/)
  assert.equal(liveCoach('price_objection', '不要再联系我').keys.length, 0)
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
