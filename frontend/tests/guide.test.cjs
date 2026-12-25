const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { harness } = require('./runtime.cjs')
const { adjacentGuideChoices, modules, searchGuide, tasksFor } = harness().load('data/guideSearch')

test('help finds common questions, feature names and controls across modules', () => {
  for (const [phrase, id] of [
    ['怎么加人', 'add-customer'], ['客户管理 查重', 'find-duplicates'], ['重复客户', 'find-duplicates'],
    ['黄颜色是什么', 'locate-pending-content'], ['客户嫌贵', 'select-training-module'], ['怎么看成绩', 'open-history-report'],
  ]) {
    assert.ok(searchGuide(phrase).some(group => group.tasks.some(task => task.id === id)), phrase)
  }
  assert.ok(searchGuide('批量删除').some(group => group.controls.some(item => item.label === '批量删除')))
  assert.deepEqual(searchGuide('无此任务abc123'), [])
})

test('customer tutorials pair each step with a real close-up and a walkthrough target when supported', () => {
  const tasks = tasksFor('customers')
  assert.equal(new Set(tasks.map(task => task.id)).size, tasks.length)
  for (const task of tasks) {
    assert.ok(task.question && task.answer)
    assert.equal(task.steps.length, task.visual.frames.length, task.title)
    if (task.targets) assert.equal(task.targets.length, task.steps.length, task.title)
    for (const frame of task.visual.frames) {
      const file = path.join(__dirname, '../public', frame.src)
      const png = fs.readFileSync(file)
      assert.equal(png.toString('ascii', 1, 4), 'PNG', file)
      assert.ok(png.readUInt32BE(16) <= 1200 && png.readUInt32BE(20) <= 600, file)
    }
  }
})


test('guide highlights are rectangles contained in the preview of the original image', () => {
  const { GUIDE_DEMOS } = harness().load('data/guideDemos')
  for (const task of Object.values(GUIDE_DEMOS).flat()) {
    if (!task.visual) continue
    assert.equal(task.visual.frames.length, task.steps.length, task.title)
    for (const frame of task.visual.frames.filter(Boolean)) {
      assert.ok(!('cursor' in frame), frame.src)
      if (!frame.region && !frame.highlight) continue
      const file = path.join(__dirname, '../public', frame.src)
      const image = fs.readFileSync(file)
      // Some legacy PNG paths contain JPEG data. The browser checks their size at load time.
      if (image.toString('ascii', 1, 4) !== 'PNG') continue
      const width = image.readUInt32BE(16), height = image.readUInt32BE(20)
      const [x, y, w, h] = frame.region || [0, 0, width, height]
      assert.ok(w > 0 && h > 0 && x >= 0 && y >= 0 && x + w <= width && y + h <= height, file)
      if (!frame.highlight) continue
      const [left, top, bw, bh] = frame.highlight
      assert.ok(bw > 0 && bh > 0 && left >= x && top >= y && left + bw <= x + w && top + bh <= y + h, file)
    }
  }
})

test('practice search points to the original knowledge search button, not its explanatory text', () => {
  const frame = tasksFor('practice').find(task => task.id === 'research-or-kb-search').visual.frames[1]
  assert.equal(frame.src, '/guide/practice-knowledge-search-controls.png')
  assert.deepEqual(frame.highlight, [656, 133, 182, 63])
})


test('guide links follow module display order and stop at both ends', () => {
  for (const section of modules) {
    const tasks = tasksFor(section.id)
    tasks.forEach((task, index) => {
      const { previous, next } = adjacentGuideChoices({ section, task })
      if (index === 0) assert.equal(previous, undefined)
      else assert.deepEqual(previous, { section, task: tasks[index - 1] })
      if (index === tasks.length - 1) assert.equal(next, undefined)
      else assert.deepEqual(next, { section, task: tasks[index + 1] })
    })
  }
  const section = modules.find(item => item.id === 'practice')
  const task = tasksFor(section.id).find(item => item.id === 'prepare-practice')
  const { previous, next } = adjacentGuideChoices({ section, task })
  assert.equal(previous.task.id, 'select-training-module')
  assert.equal(next.task.id, 'research-or-kb-search')
  assert.deepEqual(adjacentGuideChoices(next).previous, { section, task })
})
