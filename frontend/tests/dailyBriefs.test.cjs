const test = require('node:test')
const assert = require('node:assert/strict')
const { harness, reply, settle } = require('./runtime.cjs')

function flatten(node) {
  if (Array.isArray(node)) return node.flatMap(flatten)
  if (!node || typeof node !== 'object') return []
  return [node, ...flatten(node.props?.children)]
}

test('home brief shows headline and unread count, then updates after reading', async t => {
  const h = harness({ 'react-router-dom': { Link: 'a' } })
  const panel = h.load('pages/Briefs/DailyBriefPanel')
  const oldWindow = global.window, oldDocument = global.document
  global.window = new EventTarget()
  global.document = new EventTarget()
  const cleanup = []
  t.after(() => {
    cleanup.forEach(fn => fn())
    global.window = oldWindow
    global.document = oldDocument
  })
  let unread = 1
  h.client.defaults.adapter = async config => {
    assert.equal(config.url, '/api/v1/briefs/today')
    return reply(config, { unread_count: unread, delivery: { 教育培训: 'ready' }, subscribed: 1,
      industries: { 教育培训: [{ id: 'one', industry: '教育培训', headline: '上海考试报名安排', item_count: 3 }] } })
  }
  h.render(panel.default)
  cleanup.push(...h.mount())
  await settle()
  const tree = h.render(panel.default)
  assert.ok(flatten(tree).some(node => node.props?.to === '/briefs/one'))
  assert.match(JSON.stringify(tree), /上海考试报名安排/)
  assert.match(JSON.stringify(tree), /条未读通知/)
  unread = 0
  window.dispatchEvent(new Event('briefs-read'))
  h.render(panel.default)
  cleanup.push(...h.mount())
  await settle()
  assert.doesNotMatch(JSON.stringify(h.render(panel.default)), /条未读通知/)
})

test('briefs distinguish no matching articles from failure or scheduled delivery', () => {
  const { deliveryMessage } = harness().load('pages/Briefs/DailyBriefPanel')
  const status = deliveryMessage({ delivery: { 教育培训: 'empty', 金融: 'failed', 制造业: 'running' } })
  assert.match(status, /教育培训近 48 小时没有匹配新闻/)
  assert.match(status, /金融暂时无法获取/)
  assert.match(status, /正在更新/)
  assert.match(deliveryMessage({ delivery: { 教育培训: 'scheduled' } }), /北京时间 8:30/)
})
