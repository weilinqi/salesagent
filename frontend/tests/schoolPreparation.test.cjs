const test = require('node:test')
const assert = require('node:assert/strict')
const { harness, reply, settle } = require('./runtime.cjs')

test('restored and manually entered contacts fill hidden learner details', async () => {
  const h = harness()
  const { restoreProfile, default: Page } = h.load('components/business/practice/CustomerPreparation')
  const old = restoreProfile({ customer_name: '张牧诺爸爸', target: '学生家长', grade: '4；小学' })
  assert.deepEqual([old.target, old.student_name, old.grade], ['学生爸爸', '张牧诺', '小学四年级'])
  const plain = restoreProfile({ customer_name: '张女士', grade: '4', organization: '上宝外' })
  assert.deepEqual([plain.target, plain.student_name, plain.grade], ['学生家长', '', '4'])
  assert.equal(restoreProfile({ customer_name: "Alice's mom", student_name: '艾丽丝' }).student_name, '艾丽丝')

  const starts = []
  const props = {
    initialProfile: { school: '上宝外', product: '数学课', goal: '预约体验' },
    trainingMode: 'full',
    onStart: async profile => starts.push(profile),
  }
  const render = () => h.render(() => Page(props))
  const input = (tree, label) => nodes(tree).find(node => node.props['aria-label'] === label)
  input(render(), '客户姓名').props.onChange({ target: { value: '张牧诺妈妈' } })
  input(render(), '客户姓名').props.onBlur()
  const tree = render()
  const start = nodes(tree).find(node => node.type === 'button' && text(node).includes('直接进入对练'))
  assert.ok(start && !start.props.disabled)
  await start.props.onClick()
  assert.equal(starts[0].target, '学生妈妈')
  assert.equal(starts[0].student_name, '张牧诺')
})
function nodes(tree) {
  if (!tree || typeof tree !== 'object') return []
  return Array.isArray(tree) ? tree.flatMap(nodes) : [tree, ...nodes(tree.props?.children)]
}
function text(node) {
  if (node == null || typeof node === 'boolean') return ''
  if (typeof node !== 'object') return String(node)
  return Array.isArray(node) ? node.map(text).join('') : text(node.props?.children)
}

test('follow-up school is optional, searches the school instead of the parent, and changing it refreshes sources', async () => {
  const h = harness(), searches = [], starts = []
  h.client.defaults.adapter = async config => {
    if (config.url.endsWith('/topics')) return reply(config, { topics: [] })
    if (config.url.endsWith('/background/jobs')) {
      const data = JSON.parse(config.data)
      searches.push(data)
      return reply(config, { job_id: String(searches.length), progress: 0, stage: '准备搜索' })
    }
    if (config.url.includes('/background/jobs/')) {
      const data = searches[Number(config.url.split('/').at(-1)) - 1]
      return reply(config, { status: 'completed', progress: 100, stage: '搜索完成', result: {
        organization: data.organization, sources: [],
        search_key: 'public:' + JSON.stringify([data.organization, data.product, data.subject, data.grade, data.training_mode,
          data.price_brand_a, data.price_brand_b, data.price_brand_c, data.price_comparison_aspect, ...(data.school ? [data.school] : [])]),
      } })
    }
    const data = JSON.parse(config.data)
    throw new Error(`Unexpected request: ${config.url} ${JSON.stringify(data)}`)
  }
  const Page = h.load('components/business/practice/CustomerPreparation').default
  const props = { trainingMode: 'follow_up', starting: false,
    initialProfile: { customer_name: '王女士', school: '松二', product: '数学课', target: '高二家长', follow_up_expectation: '预约试听' },
    onStart: async (profile, background) => starts.push({ profile, background }) }
  async function render() { h.render(() => Page(props)); h.mount(); await settle(); return h.render(() => Page(props)) }
  async function waitForSearch() {
    await new Promise(resolve => setTimeout(resolve, 700))
    await settle()
    return render()
  }
  let tree = await render()
  assert.equal(searches.length, 0)
  assert.equal(nodes(tree).some(node => node.type === 'button' && /检索公开资料|生成 SPIN 提问清单/.test(text(node))), false)
  tree = await waitForSearch()
  assert.equal(searches[0].organization, '松二')
  assert.equal(searches[0].school, '松二')
  assert.ok(!JSON.stringify(searches).includes('王女士'))
  const schoolLabel = nodes(tree).find(node => node.type === 'label' && text(node).includes('学校'))
  assert.ok(text(schoolLabel).includes('可选'))
  nodes(schoolLabel).find(node => node.type === 'input').props.onChange({ target: { value: '建平' } })
  tree = await render()
  assert.equal(searches.length, 1)
  tree = await waitForSearch()
  assert.equal(searches.at(-1).school, '建平')
  assert.equal(searches.at(-1).organization, '建平')
  const start = nodes(tree).find(node => node.type === 'button' && /开始.*对练/.test(text(node)))
  assert.ok(start && !start.props.disabled)
  await start.props.onClick()
  assert.equal(starts[0].profile.school, '建平')
  assert.equal(starts[0].profile.organization, '建平')
  assert.equal(starts[0].profile.customer_name, '王女士')
  assert.equal(JSON.parse(starts[0].background.search_key.slice(7)).at(-1), '建平')
})

test('all training modes can start without a school when their other required fields are filled', async () => {
  const profiles = {
    full: { customer_name: '示例客户', product: '数学课', goal: '预约试听' },
    rejection: { customer_name: '示例客户', product: '数学课', goal: '争取继续沟通' },
    price_objection: { customer_name: '示例客户', product: '数学课', goal: '解释价格', price_brand_a: '我方机构', price_brand_b: '对比机构', price_comparison_aspect: '课时价格', price_concern: '超出预算' },
    follow_up: { customer_name: '示例客户', product: '数学课', follow_up_expectation: '确认试听时间' },
  }
  for (const [trainingMode, initialProfile] of Object.entries(profiles)) {
    const h = harness(), starts = []
    const Page = h.load('components/business/practice/CustomerPreparation').default
    const props = { trainingMode, initialProfile, onStart: async profile => starts.push(profile) }
    const tree = h.render(() => Page(props))
    const schoolLabel = nodes(tree).find(node => node.type === 'label' && text(node).includes('学校'))
    assert.ok(text(schoolLabel).includes('可选'), trainingMode)
    const start = nodes(tree).find(node => node.type === 'button' && /直接进入对练|开始回访对练|价格比较已完整，开始对练/.test(text(node)))
    assert.ok(start && !start.props.disabled, trainingMode)
    await start.props.onClick()
    assert.equal(starts[0].school, '', trainingMode)
  }
})


test('student follow-up displays imported facts, accepts just course and goal, and keeps edits', async () => {
  const h = harness(), starts = []
  const Page = h.load('components/business/practice/CustomerPreparation').default
  const props = { trainingMode: 'follow_up', starting: false,
    initialProfile: { customer_name: '小禾家长', student_name: '小禾', grade: '八年级', school: '示例中学',
      current_progress: '等反馈', history_summary: '家长有顾虑；周末再谈' },
    onStart: async profile => starts.push(profile) }
  const render = () => h.render(() => Page(props))
  const field = label => nodes(render()).find(n => n.props['aria-label'] === label).props
  assert.equal(field('客户姓名').value, '小禾家长')
  assert.equal(field('学校').value, '示例中学')
  assert.equal(field('学段／年级').value, '八年级')
  assert.equal(field('历史沟通摘要').value, '家长有顾虑；周末再谈')
  assert.equal(field('当前进度').value, '等反馈')
  field('拟推荐课程或服务').onChange({ target: { value: '数学课' } })
  field('本次回访目标').onChange({ target: { value: '了解学习情况' } })
  field('当前进度').onChange({ target: { value: '已反馈' } })
  const start = nodes(render()).find(n => n.type === 'button' && text(n) === '开始回访对练')
  assert.equal(start.props.disabled, false)
  await start.props.onClick()
  assert.equal(starts[0].history_summary, '家长有顾虑；周末再谈')
  assert.equal(starts[0].current_progress, '已反馈')
  assert.equal(starts[0].student_name, '小禾')
})
