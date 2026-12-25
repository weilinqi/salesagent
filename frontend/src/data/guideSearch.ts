import { GUIDE_SECTIONS, type GuideSection } from './guideContent'
import { GUIDE_DEMOS, type GuideDemoTask } from './guideDemos'

export const modules = GUIDE_SECTIONS.filter(section => section.id !== 'navigation')
const practiceOrder = ['select-training-module', 'prepare-practice', 'research-or-kb-search', 'materials-and-talking-points', 'live-coaching-panel', 'milestone-trial', 'practice-timer', 'end-practice']
export function tasksFor(id: string) {
  const tasks = GUIDE_DEMOS[id] || []
  return id === 'practice' ? [...tasks].sort((a, b) => practiceOrder.indexOf(a.id) - practiceOrder.indexOf(b.id)) : tasks
}

const aliases: Record<string, string> = {
  'add-customer': '加人 添加客户 新增客户 新建客户 录入名单 怎么加人 新增记录 保存',
  'add-column': '表头 改名 加列 自定义字段',
  'find-duplicates': '有重复客户 重复客户 去重 查重 重复电话 手机号码相同',
  'organize-fields': '拆分备注 提取字段 整理重复字段 归列',
  'locate-pending-content': '黄颜色是什么 黄色 标黄 黄格子',
  'search-customer': '找人 查找 手机号 搜不到 怎样查询 过滤',
  'import-table': '导入 上传 Excel xlsx csv 表格',
  'select-training-module': '客户嫌贵 价格太高 价格异议 拒绝',
  'end-practice': '怎么看成绩 完成训练',
  'open-history-report': '怎么看成绩 之前的成绩 历史报告',
  'ability-radar': '怎么看成绩 能力评分',
}
const fold = (text: string) => text.normalize('NFKC').toLowerCase().replace(/[？?，。]/g, '').trim()

export function searchGuide(query: string) {
  const terms = fold(query).split(/\s+/).map(word => word.replace(/^(怎么|如何|怎样|在哪里|我想|为什么)/, '') || word)
  const matches = (text: string) => terms.every(term => fold(text).includes(term))
  return modules.flatMap(section => {
    const tasks = tasksFor(section.id).filter(task => matches([
      section.title, task.title, task.useCase, task.prerequisite, ...task.steps, task.result,
      aliases[task.id], task.question, task.answer,
    ].join(' ')))
    const controls = section.controls.filter(control => matches([section.title, control.label, control.description].join(' ')))
    return tasks.length || controls.length ? [{ section, tasks, controls }] : []
  })
}

export type GuideChoice = { section: GuideSection; task: GuideDemoTask }

export function adjacentGuideChoices(choice: GuideChoice | null): { previous?: GuideChoice; next?: GuideChoice } {
  if (!choice) return {}
  const { section, task } = choice
  const tasks = tasksFor(section.id)
  const index = tasks.findIndex(item => item.id === task.id)
  if (index < 0) return {}
  return {
    previous: index > 0 ? { section, task: tasks[index - 1] } : undefined,
    next: index + 1 < tasks.length ? { section, task: tasks[index + 1] } : undefined,
  }
}
