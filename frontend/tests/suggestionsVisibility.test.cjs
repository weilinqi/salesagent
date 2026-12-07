const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const ts = require('typescript')
const source = fs.readFileSync(require('node:path').join(__dirname, '../src/components/business/practice/CustomerPreparation.tsx'), 'utf8')
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText

function render() {
  const exports = {}
  const Suggestions = () => null
  const requireMock = name => {
    if (name === 'react') {
      return {
        useState: initial => [typeof initial === 'function' ? initial() : initial, () => {}],
        useRef: initial => ({ current: initial }),
        useEffect: () => {},
      }
    }
    if (name === 'react/jsx-runtime') return { jsx: (type, props) => ({ type, props }), jsxs: (type, props) => ({ type, props }), Fragment: 'fragment' }
    if (name === './SalesSuggestions') return { default: Suggestions }
    return { default: {} }
  }
  new Function('require', 'exports', code)(requireMock, exports)
  const tree = exports.default({ trainingMode: 'rejection', initialProfile: { product: '数学课', target: '家长' }, onStart: () => {}, starting: false })
  const nodes = []
  function visit(node) {
    if (!node || typeof node !== 'object') return
    if (Array.isArray(node)) return node.forEach(visit)
    nodes.push(node)
    visit(node.props?.children)
  }
  visit(tree)
  return { nodes, Suggestions }
}

test('materials stay visible without a toggle and still precede suggestions', () => {
  const { nodes, Suggestions } = render()

  // 资料区直接展示，不再有「展示资料 / 收起资料」按钮
  assert.equal(nodes.some(node => node.props?.['aria-controls'] === 'sales-materials'), false)

  const panelIndex = nodes.findIndex(node => node.props?.id === 'sales-materials')
  assert.ok(panelIndex >= 0, '资料区应该存在')
  assert.notEqual(nodes[panelIndex].props.hidden, true, '资料区默认就是展开的')

  const suggestionsIndex = nodes.findIndex(node => node.type === Suggestions)
  assert.ok(suggestionsIndex > panelIndex, '建议区应排在资料区之后')
  assert.equal(nodes.filter(node => node.type === Suggestions).length, 1)
})
