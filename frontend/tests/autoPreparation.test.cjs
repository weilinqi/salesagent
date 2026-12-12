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
    const body = JSON.parse(config.data)
    if (config.url.endsWith('/background')) {
      searches.push(body)
      return reply(config, { organization: body.organization, sources: [] })
    }
    if (config.url.endsWith('/topics')) {
      topics.push(body)
      return reply(config, { topics: [{ code: 'S1', stage: 'S', question: '目前学习情况怎样？' }] })
    }
    throw new Error(`Unexpected request: ${config.url}`)
  }
  const Page = h.load('components/business/practice/CustomerPreparation').default
  const props = { trainingMode: 'rejection', starting: false,
    initialProfile: { organization: '泗泾中学', product: '数学课', target: '家长' }, onStart: async () => {} }
  let tree = h.render(() => Page(props))
  h.mount()
  assert.equal(searches.length, 0)
  assert.equal(topics.length, 0)
  await new Promise(resolve => setTimeout(resolve, 700))
  await settle()
  tree = h.render(() => Page(props))
  assert.equal(searches.length, 1)
  assert.equal(searches[0].organization, '泗泾中学')
  assert.equal(topics.length, 1)
  assert.equal(topics[0].profile.product, '数学课')
  assert.ok(nodes(tree).some(node => text(node).includes('目前学习情况怎样？')))
  assert.equal(nodes(tree).some(node => node.type === 'button' && /检索公开资料|生成 SPIN 提问清单/.test(text(node))), false)
  const start = nodes(tree).find(node => node.type === 'button' && /请先补充必填信息/.test(text(node)))
  assert.equal(start.props.disabled, true)
  assert.ok(nodes(tree).some(node => typeof node.type === 'function' && node.type.name === 'SalesSuggestions'))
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
  await settle()
  const tree = h.render(() => Suggestions(props))
  assert.equal(requests.length, 1)
  assert.equal(requests[0].profile.product, '数学课')
  assert.ok(nodes(tree).some(node => text(node).includes('先了解目前情况。')))
})
