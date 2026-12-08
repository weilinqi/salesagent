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

test('follow-up school is optional, searches the school instead of the parent, and changing it refreshes sources', async t => {
  const h = harness(), searches = [], starts = []
  h.client.defaults.adapter = async config => {
    const data = JSON.parse(config.data)
    searches.push(data)
    return reply(config, { organization: data.organization, sources: [],
      search_key: 'public:' + JSON.stringify([data.organization, data.product, data.subject, data.grade, data.training_mode,
        data.price_brand_a, data.price_brand_b, data.price_brand_c, data.price_comparison_aspect, ...(data.school ? [data.school] : [])]) })
  }
  const Page = h.load('components/business/practice/CustomerPreparation').default
  const props = { trainingMode: 'follow_up', starting: false,
    initialProfile: { customer_name: '王女士', school: '松二', product: '数学课', target: '高二家长', follow_up_expectation: '预约试听' },
    onStart: async (profile, background) => starts.push({ profile, background }) }
  async function render() { h.render(() => Page(props)); h.mount(); await settle(); return h.render(() => Page(props)) }
  async function search(tree) {
    const button = nodes(tree).find(node => node.type === 'button' && /检索公开资料|更新公开资料/.test(text(node)))
    button.props.onClick()
    await settle()
    return render()
  }
  let tree = await render()
  assert.equal(searches.length, 0)
  tree = await search(tree)
  assert.equal(searches[0].organization, '松二')
  assert.equal(searches[0].school, '松二')
  assert.ok(!JSON.stringify(searches).includes('王女士'))
  const schoolLabel = nodes(tree).find(node => node.type === 'label' && text(node).includes('学校（客户或子女就读学校）'))
  assert.ok(text(schoolLabel).includes('可选'))
  nodes(schoolLabel).find(node => node.type === 'input').props.onChange({ target: { value: '建平' } })
  tree = await render()
  assert.equal(searches.length, 1)
  tree = await search(tree)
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
