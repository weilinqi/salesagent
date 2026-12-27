const test = require('node:test')
const assert = require('node:assert/strict')
const { harness, reply, settle } = require('./runtime.cjs')

function nodes(tree) {
  if (!tree || typeof tree !== 'object') return []
  return Array.isArray(tree) ? tree.flatMap(nodes) : [tree, ...nodes(tree.props?.children)]
}
function text(node) {
  if (node == null || typeof node === 'boolean') return ''
  if (typeof node !== 'object') return String(node)
  return Array.isArray(node) ? node.map(text).join('') : text(node.props?.children)
}

test('partial profile automatically starts public research and SPIN preparation', async () => {
  const h = harness(), searches = [], topics = []
  h.client.defaults.adapter = async config => {
    const body = config.data ? JSON.parse(config.data) : null
    if (config.url.endsWith('/background/jobs')) {
      searches.push(body)
      return reply(config, { job_id: 'job-1', progress: 0, stage: '准备搜索' })
    }
    if (config.url.endsWith('/background/jobs/job-1')) {
      return reply(config, { status: 'completed', progress: 100, stage: '搜索完成',
        result: { organization: searches[0].organization, sources: [] } })
    }
    if (config.url.endsWith('/topics')) {
      topics.push(body)
      return reply(config, { topics: [{ code: 'S1', stage: 'S', question: '目前学习情况怎样？' }] })
    }
    throw new Error(`Unexpected request: ${config.url}`)
  }
  const Page = h.load('components/business/practice/CustomerPreparation').default
  const props = { trainingMode: 'rejection', starting: false,
    initialProfile: { organization: '泗泾中学', product: '数学课', target: '家长', needs: '孩子初三', extras: '9年级' }, onStart: async () => {} }
  let tree = h.render(() => Page(props))
  h.mount()
  tree = h.render(() => Page(props))
  assert.ok(nodes(tree).some(node => text(node).includes('正在搜索… 0%')))
  assert.equal(searches.length, 0)
  assert.equal(topics.length, 0)
  await new Promise(resolve => setTimeout(resolve, 700))
  await settle()
  tree = h.render(() => Page(props))
  assert.equal(searches.length, 1)
  assert.equal(searches[0].organization, '泗泾中学')
  assert.equal(searches[0].context, '孩子初三 9年级')
  assert.ok(nodes(tree).some(node => text(node).includes('搜索完成… 100%')))
  assert.equal(topics.length, 1)
  assert.equal(topics[0].profile.product, '数学课')
  assert.ok(nodes(tree).some(node => text(node).includes('目前学习情况怎样？')))
  assert.equal(nodes(tree).some(node => node.type === 'button' && /检索公开资料|生成 SPIN 提问清单/.test(text(node))), false)
  const start = nodes(tree).find(node => node.type === 'button' && /请先补充必填信息/.test(text(node)))
  assert.equal(start.props.disabled, true)
  assert.ok(nodes(tree).some(node => typeof node.type === 'function' && node.type.name === 'SalesSuggestions'))
  h.mount() // Background updates should not restart the topic request.
  tree = h.render(() => Page(props))
  assert.ok(nodes(tree).some(node => text(node).includes('目前学习情况怎样？')))
})

test('public sources are available while the AI summary is pending', async () => {
  const h = harness()
  let polls = 0
  h.client.defaults.adapter = async config => {
    if (config.url.endsWith('/background/jobs')) return reply(config, { job_id: 'preview', progress: 0 })
    if (config.url.endsWith('/jobs/preview')) {
      polls++
      return reply(config, { status: polls === 1 ? 'running' : 'completed', progress: polls === 1 ? 92 : 100,
        result: { organization: '示例中学', sources: [], digest_version: 1,
          insights: [{ title: '课程资料', summary: polls === 1 ? '先看原文' : '整理完毕', sources: [] }] } })
    }
    if (config.url.endsWith('/topics')) return reply(config, { topics: [] })
    throw new Error(config.url)
  }
  const Page = h.load('components/business/practice/CustomerPreparation').default
  const props = { starting: false, initialProfile: { school: '示例中学', product: '英语课程', target: '家长' }, onStart: async () => {} }
  h.render(() => Page(props))
  h.mount()
  await new Promise(resolve => setTimeout(resolve, 500))
  assert.match(text(h.render(() => Page(props))), /先看原文/)
  await new Promise(resolve => setTimeout(resolve, 550))
  assert.match(text(h.render(() => Page(props))), /整理完毕/)
})

test('follow-up keeps research and SPIN without requesting or rendering opening advice', async () => {
  const h = harness(), calls = []
  h.client.defaults.adapter = async config => {
    calls.push(config.url)
    if (config.url.endsWith('/preparation/method')) return reply(config, { opening: '测试开场' })
    if (config.url.endsWith('/background/jobs')) throw new Error('network unavailable')
    if (config.url.endsWith('/topics')) throw new Error('topics unavailable')
    throw new Error(`Unexpected request: ${config.url}`)
  }
  const Page = h.load('components/business/practice/CustomerPreparation').default
  const props = { trainingMode: 'follow_up', starting: false,
    initialProfile: { school: '华二紫竹', grade: '7', product: '数学课程',
      customer_name: '王女士', follow_up_expectation: '确认下一步' }, onStart: async () => {} }
  h.render(() => Page(props))
  h.mount()
  await new Promise(resolve => setTimeout(resolve, 500))
  await settle()
  h.mount()
  await new Promise(resolve => setTimeout(resolve, 550))
  await settle()
  const tree = h.render(() => Page(props))
  assert.ok(nodes(tree).some(node => text(node).includes('搜索完成… 100%')))
  assert.ok(calls.some(url => url.endsWith('/topics')))
  assert.equal(calls.some(url => url.endsWith('/preparation/method')), false)
  assert.equal(nodes(tree).some(node => node.type?.name === 'MethodCard'), false)
  assert.ok(nodes(tree).some(node => node.type?.name === 'SalesSuggestions' && node.props.trainingMode === 'follow_up'))
  assert.ok(nodes(tree).some(node => text(node).includes('上海民办圣华紫竹双语学校')))
  assert.ok(nodes(tree).some(node => text(node).includes('教育部：义务教育课程方案')))
  assert.ok(nodes(tree).some(node => text(node).includes('AI 提问暂不可用；已展示本地 SPIN 问题')))
  assert.ok(nodes(tree).some(node => text(node).includes('数学现在哪个部分最想解决')))
})

test('an older backend falls back to the original research route', async () => {
  const h = harness(), legacy = []
  h.client.defaults.adapter = async config => {
    if (config.url.endsWith('/background/jobs')) {
      throw Object.assign(new Error('Missing route'), { isAxiosError: true, response: { status: 404 } })
    }
    if (config.url.endsWith('/background')) {
      legacy.push(JSON.parse(config.data))
      return reply(config, { organization: '上海民办圣华紫竹双语学校', sources: [], notice: '' })
    }
    if (config.url.endsWith('/topics')) return reply(config, { topics: [] })
    throw new Error(`Unexpected request: ${config.url}`)
  }
  const Page = h.load('components/business/practice/CustomerPreparation').default
  const props = { trainingMode: 'full', starting: false,
    initialProfile: { school: '华二紫竹', grade: '7', product: '数学课程' }, onStart: async () => {} }
  h.render(() => Page(props))
  h.mount()
  await new Promise(resolve => setTimeout(resolve, 500))
  await settle()
  const tree = h.render(() => Page(props))
  assert.equal(legacy.length, 1)
  assert.ok(nodes(tree).some(node => text(node).includes('搜索完成… 100%')))
})

test('suggestion bubbles request AI output on mount', async () => {
  const h = harness(), requests = []
  h.client.defaults.adapter = async config => {
    requests.push(JSON.parse(config.data))
    return reply(config, { items: [{ title: '确认情况', speech: '先了解目前情况。' }] })
  }
  const Suggestions = h.load('components/business/practice/SalesSuggestions').default
  const props = { trainingMode: 'rejection', profile: { product: '数学课', target: '家长' } }
  h.render(() => Suggestions(props))
  h.mount()
  await new Promise(resolve => setTimeout(resolve, 700))
  await settle()
  const tree = h.render(() => Suggestions(props))
  assert.equal(requests.length, 1)
  assert.equal(requests[0].profile.product, '数学课')
  assert.ok(nodes(tree).some(node => text(node).includes('先了解目前情况。')))
})

test('grade 7 English is usable immediately and triggers regional research after debounce', async () => {
  const h = harness(), calls = []
  h.client.defaults.adapter = async config => {
    calls.push(config.url)
    throw new Error('offline')
  }
  const Page = h.load('components/business/practice/CustomerPreparation').default
  const props = { trainingMode: 'full', starting: false, onStart: async () => {},
    initialProfile: { grade: '7', subject: '英语', product: '英语课程', target: '家长', goal: '了解需求' } }
  h.render(() => Page(props))
  h.mount()
  const tree = h.render(() => Page(props))
  assert.match(text(tree), /七年级这学期/)
  assert.match(text(tree), /听力、阅读还是写作/)
  assert.equal(calls.length, 0)
  await new Promise(resolve => setTimeout(resolve, 600))
  assert.equal(calls.filter(url => url.endsWith('/background/jobs')).length, 1)
})

test('AI organizing keeps SPIN and suggestion bubbles available with partial course information', async () => {
  const h = harness(), topics = []
  h.client.defaults.adapter = async config => {
    if (config.url.endsWith('/collect')) return reply(config, {
      profile: { product: '', subject: '', target: '学生家长', goal: '了解需求' },
      questions: [], warning: '', success: true,
    })
    if (config.url.endsWith('/topics')) {
      topics.push(JSON.parse(config.data))
      return reply(config, { topics: [{ code: 'S1', stage: 'S', question: '目前最关注什么？' }] })
    }
    throw new Error(`Unexpected request: ${config.url}`)
  }
  const Page = h.load('components/business/practice/CustomerPreparation').default
  const props = { trainingMode: 'full', starting: false, onStart: async () => {} }
  let tree = h.render(() => Page(props))
  h.mount()
  const textarea = nodes(tree).find(node => node.type === 'textarea')
  textarea.props.onChange({ target: { value: '想先了解家长的需求。' } })
  tree = h.render(() => Page(props))
  const organize = nodes(tree).find(node => node.type === 'button' && text(node).includes('AI 整理'))
  await organize.props.onClick()
  await settle()
  tree = h.render(() => Page(props))
  h.mount()
  assert.ok(nodes(tree).some(node => typeof node.type === 'function' && node.type.name === 'SalesSuggestions'))
  await new Promise(resolve => setTimeout(resolve, 600))
  await settle()
  tree = h.render(() => Page(props))
  assert.equal(topics.length, 1)
  assert.ok(nodes(tree).some(node => text(node).includes('目前最关注什么？')))
})

test('school evidence is separate from the area and missing results differ from failures', () => {
  const { EducationResults } = harness().load('components/business/practice/CustomerPreparation')
  const tree = EducationResults({ background: { education_scope: '默认参考上海市宝山区', education_sections: [
    { title: '历年考试试卷', scope: '宝山区（区域参考）', status: 'found',
      source: { title: '期末卷', summary: '八年级英语', url: 'https://example.org/paper', date: '2025' } },
    { title: '学校考情', status: 'empty' }, { title: '招生政策', status: 'failed' },
  ] } })
  assert.match(text(tree), /区域参考/)
  assert.match(text(tree), /暂无可靠公开资料 · 学校考情/)
  assert.match(text(tree), /检索或概括未完成 · 招生政策/)
  assert.equal(nodes(tree).find(n => n.type === 'a').props.href, 'https://example.org/paper')
})

test('school previews show links only and finished summaries retain all citations', () => {
  const { EducationResults } = harness().load('components/business/practice/CustomerPreparation')
  const source = { title: '教学教研', summary: '同济路、宝杨路、双庆路', url: 'https://example.org/1' }
  const section = { title: '学科教学特点', scope: '示例学校', status: 'pending', source }
  const render = () => EducationResults({ background: { education_sections: [section] } })
  assert.doesNotMatch(text(render()), /同济路/)
  assert.match(text(render()), /生成概括/)
  section.status = 'found'
  assert.doesNotMatch(text(render()), /同济路/)
  section.synthesized = true
  section.source.summary = '英语教学以主题阅读和课堂讨论为主。'
  section.references = [{ title: '教研纪要', url: 'https://example.org/2' }]
  const tree = render()
  assert.match(text(tree), /主题阅读/)
  assert.deepEqual(nodes(tree).filter(n => n.type === 'a').map(n => n.props.href),
    [source.url, section.references[0].url])
})

test('a school mentioned only in follow-up history starts research without a separate grade or subject', async () => {
  const h = harness(), searches = []
  h.client.defaults.adapter = async config => {
    if (config.url.endsWith('/background/jobs')) {
      searches.push(JSON.parse(config.data))
      return reply(config, { job_id: 'school-notes', progress: 0 })
    }
    if (config.url.endsWith('/jobs/school-notes')) return reply(config, {
      status: 'completed', progress: 100, result: { organization: '上海市宝山区杨泰实验中学', sources: [] },
    })
    throw new Error(config.url)
  }
  const Page = h.load('components/business/practice/CustomerPreparation').default
  const props = { trainingMode: 'follow_up', starting: false,
    initialProfile: { history_summary: '孩子就读于杨泰实验中学' }, onStart: async () => {} }
  h.render(() => Page(props))
  h.mount()
  await new Promise(resolve => setTimeout(resolve, 550))
  await settle()
  assert.equal(searches.length, 1)
  assert.match(searches[0].context, /杨泰实验中学/)
})

test('location without a school triggers public search and allows retry', async () => {
  const h = harness(), searches = []
  h.client.defaults.adapter = async config => {
    if (config.url.endsWith('/background/jobs')) {
      searches.push(JSON.parse(config.data))
      return reply(config, { job_id: 'area', progress: 0 })
    }
    if (config.url.endsWith('/jobs/area')) return reply(config, {
      status: 'completed', progress: 100, result: { organization: '', sources: [] },
    })
    throw new Error(config.url)
  }
  const Page = h.load('components/business/practice/CustomerPreparation').default
  const props = { initialProfile: { needs: '住在淞滨路附近', customer_name: '王女士' }, onStart() {} }
  const render = () => h.render(() => Page(props))
  render()
  h.mount()
  await new Promise(resolve => setTimeout(resolve, 500))
  await settle()
  assert.equal(searches[0].school, '')
  assert.match(searches[0].context, /淞滨路/)
  assert.doesNotMatch(JSON.stringify(searches), /王女士/)
  nodes(render()).find(n => n.type === 'button' && text(n) === '重新检索').props.onClick()
  render()
  h.mount()
  await new Promise(resolve => setTimeout(resolve, 500))
  assert.equal(searches.length, 2)
})
