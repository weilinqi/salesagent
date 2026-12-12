const test = require('node:test')
const assert = require('node:assert/strict')
const ts = require('typescript')
const fs = require('node:fs')
const path = require('node:path')
const source = fs.readFileSync(path.join(__dirname, '../src/components/business/practice/defaultVoice.ts'), 'utf8')
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText
const voiceModule = {}
new Function('exports', code)(voiceModule)

test('AI customer default voice follows explicit parent or self identity', () => {
  const choose = voiceModule.defaultVoiceForProfile
  const female = voiceModule.DEFAULT_FEMALE_VOICE
  const male = voiceModule.DEFAULT_MALE_VOICE
  // MiniMax's voice catalog identifies this ID as an adult woman; the old Lyrical ID is male.
  assert.equal(female, 'female-chengshu')
  for (const identity of ['刘静宜妈妈', '奶奶', '姥姥', '外婆', '女性家长', '女儿本人']) {
    assert.equal(choose({ customer_name: identity, target: '学生家长' }), female, identity)
  }
  for (const identity of ['王爸爸', '爷爷', '姥爷', '男性家长', '儿子本人']) {
    assert.equal(choose({ customer_name: identity, target: '学生家长' }), male, identity)
  }
  assert.equal(choose({ customer_name: '王女士', target: '爸爸' }), female)
  assert.equal(choose({ target: '妈妈', student_name: '小明' }), female)
  assert.equal(choose({ target: '学生家长', student_name: '李小红' }), male)
})
