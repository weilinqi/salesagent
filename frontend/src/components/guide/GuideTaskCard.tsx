import { useEffect, useMemo, useState, type ReactNode } from 'react'
import type { GuideDemoTask } from '../../data/guideDemos'

export type GuideTaskCardView = 'static' | 'dynamic'
type AnimationPhase = 'idle' | 'move' | 'pause' | 'click'

function MockCursor({ visible, position, clicking = false }: { visible: boolean; position: { left: string; top: string }; clicking?: boolean }) {
  return (
    <div
      className={`pointer-events-none absolute z-30 transition-all duration-700 ${visible ? 'opacity-100' : 'opacity-0'}`}
      style={{ left: position.left, top: position.top }}
      aria-hidden="true"
    >
      {clicking && <span className="absolute left-1 top-1 h-5 w-5 rounded-full bg-blue-500/40 animate-ping" />}
      <svg className="h-6 w-6 drop-shadow-md" viewBox="0 0 24 24" fill="none">
        <path d="M5 3l13 9-6 1.5L9 20 5 3z" fill="white" stroke="#111827" strokeWidth="1.8" strokeLinejoin="round" />
      </svg>
    </div>
  )
}

function WindowChrome({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      <div className="flex items-center gap-2 border-b border-slate-200 bg-slate-100 px-3 py-2">
        <span className="h-2.5 w-2.5 rounded-full bg-red-400" />
        <span className="h-2.5 w-2.5 rounded-full bg-amber-400" />
        <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
        <span className="ml-2 truncate text-[11px] font-medium text-slate-600">{title}</span>
      </div>
      <div className="relative min-h-[17rem] bg-slate-50 p-3 sm:p-4">{children}</div>
    </div>
  )
}

function SearchScene({ task, stage }: { task: GuideDemoTask; stage: number }) {
  const sample = task.sample
  const rows = sample.rows || []
  const query = stage >= 1 ? sample.query || '' : ''
  const terms = (sample.query || '').toLowerCase().split(/\s+/).filter(Boolean)
  const filteredRows = stage >= 3
    ? rows.filter(row => {
        const haystack = `${row.primary} ${row.secondary}`.toLowerCase()
        return terms.length === 0 || terms.some(term => haystack.includes(term))
      })
    : rows

  return (
    <WindowChrome title={sample.windowTitle}>
      <div className="mx-auto max-w-3xl space-y-3">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-sm font-bold text-slate-900">{sample.sectionLabel || '搜索与筛选'}</p>
            <p className="text-[11px] text-slate-500">示例数据用于演示搜索结果变化</p>
          </div>
          <span className="rounded-full bg-blue-100 px-2 py-1 text-[10px] font-semibold text-blue-700">演示示例</span>
        </div>

        <div className="flex gap-2">
          <div className={`flex min-w-0 flex-1 items-center rounded-lg border bg-white px-3 py-2 transition ${stage === 1 ? 'border-blue-500 ring-4 ring-blue-100' : 'border-slate-300'}`}>
            <svg className="mr-2 h-4 w-4 shrink-0 text-slate-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="m21 21-4.35-4.35m2.35-5.65a8 8 0 11-16 0 8 8 0 0116 0z" /></svg>
            <span className={`truncate text-xs ${query ? 'text-slate-900' : 'text-slate-400'}`}>{query || '输入客户姓名、电话或备注…'}</span>
          </div>
          <div className={`rounded-lg px-4 py-2 text-xs font-semibold text-white transition ${stage === 2 ? 'scale-105 bg-blue-800 ring-4 ring-blue-200' : 'bg-slate-800'}`}>搜索</div>
        </div>

        <div className="rounded-lg border border-slate-200 bg-white">
          <div className="flex items-center justify-between border-b border-slate-100 px-3 py-2 text-[11px] text-slate-500">
            <span>{stage >= 2 ? (stage === 2 ? '正在搜索…' : `找到 ${filteredRows.length} 条记录`) : '最近客户记录'}</span>
            {stage === 2 && <span className="h-3 w-3 animate-spin rounded-full border-2 border-blue-200 border-t-blue-600" />}
          </div>
          {filteredRows.map((row, index) => (
            <div key={`${row.primary}-${index}`} className={`flex items-center gap-3 border-b border-slate-100 px-3 py-2 last:border-b-0 ${stage >= 3 ? 'bg-blue-50/50' : 'bg-white'}`}>
              <span className="flex h-7 w-7 items-center justify-center rounded-full bg-slate-100 text-[10px] font-semibold text-slate-600">{index + 1}</span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-xs font-semibold text-slate-800">{row.primary}</p>
                <p className="truncate text-[10px] text-slate-500">{row.secondary}</p>
              </div>
              <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-600">{row.badge}</span>
            </div>
          ))}
        </div>
        {stage >= 3 && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-[11px] font-medium text-emerald-800">{sample.result}</div>}
      </div>
      <MockCursor visible={stage === 1 || stage === 2} clicking={stage === 2} position={stage === 1 ? { left: '22%', top: '37%' } : { left: '82%', top: '37%' }} />
    </WindowChrome>
  )
}

function TableScene({ task, stage }: { task: GuideDemoTask; stage: number }) {
  const sample = task.sample
  const rows = sample.rows || []
  return (
    <WindowChrome title={sample.windowTitle}>
      <div className="mx-auto max-w-3xl space-y-3">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-sm font-bold text-slate-900">{sample.sectionLabel || '客户表格'}</p>
            <p className="text-[11px] text-slate-500">识别完成后，黄色内容需要人工确认</p>
          </div>
          <span className={`rounded-lg px-3 py-1.5 text-xs font-semibold text-white ${stage === 0 ? 'bg-blue-600 ring-4 ring-blue-100' : 'bg-slate-700'}`}>上传表格</span>
        </div>

        {stage <= 1 ? (
          <div className="flex min-h-48 flex-col items-center justify-center rounded-lg border-2 border-dashed border-blue-300 bg-blue-50/50 p-6 text-center">
            {stage === 1 ? (
              <>
                <span className="h-8 w-8 animate-spin rounded-full border-4 border-blue-200 border-t-blue-600" />
                <p className="mt-3 text-sm font-semibold text-blue-800">正在识别表格…</p>
                <p className="mt-1 text-[11px] text-blue-600">AI 正在识别列名、日期、电话和备注</p>
              </>
            ) : (
              <>
                <p className="text-sm font-semibold text-slate-800">拖入 Excel 或点击上传</p>
                <p className="mt-1 text-[11px] text-slate-500">示例文件：华东区客户到访记录（手填）.xlsx</p>
              </>
            )}
          </div>
        ) : (
          <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
            <div className="grid grid-cols-[1.2fr_1fr_1fr] bg-slate-100 px-3 py-2 text-[10px] font-semibold text-slate-600">
              <span>客户姓名</span><span>客户电话</span><span>识别状态</span>
            </div>
            {rows.map((row, index) => (
              <div key={`${row.primary}-${index}`} className="grid grid-cols-[1.2fr_1fr_1fr] items-center gap-2 border-t border-slate-100 px-3 py-2 text-xs">
                <span className="font-medium text-slate-800">{row.primary}</span>
                <span className="text-slate-600">{row.secondary}</span>
                <span className={`w-fit rounded px-2 py-1 text-[10px] font-medium ${stage === 2 && index === 0 ? 'bg-amber-100 text-amber-900 ring-2 ring-amber-300' : 'bg-emerald-50 text-emerald-700'}`}>
                  {stage === 2 && index === 0 ? row.badge : '已确认'}
                </span>
              </div>
            ))}
          </div>
        )}
        {stage >= 2 && <div className={`rounded-lg border px-3 py-2 text-[11px] font-medium ${stage === 2 ? 'border-amber-200 bg-amber-50 text-amber-900' : 'border-emerald-200 bg-emerald-50 text-emerald-800'}`}>{stage === 2 ? '发现 1 条待确认内容，请检查黄色单元格。' : sample.result}</div>}
      </div>
      <MockCursor visible={stage === 0 || stage === 2} clicking={stage === 0 || stage === 2} position={stage === 0 ? { left: '84%', top: '20%' } : { left: '66%', top: '59%' }} />
    </WindowChrome>
  )
}

function BubbleScene({ task, stage }: { task: GuideDemoTask; stage: number }) {
  const sample = task.sample
  const hasChat = Boolean(sample.messages?.length)
  const followUpPreparationOpened = task.id === 'start-follow-up' && stage >= 2
  return (
    <WindowChrome title={sample.windowTitle}>
      <div className="mx-auto max-w-3xl space-y-3">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-sm font-bold text-slate-900">{sample.sectionLabel || '业务流程'}</p>
            <p className="text-[11px] text-slate-500">演示操作反馈、业务气泡和最终结果</p>
          </div>
          <span className="rounded-full bg-indigo-100 px-2 py-1 text-[10px] font-semibold text-indigo-700">关键步骤</span>
        </div>

        {followUpPreparationOpened && (
          <div className="overflow-hidden rounded-lg border border-blue-200 bg-white shadow-sm transition-all duration-500">
            <div className="flex items-center justify-between border-b border-blue-100 bg-blue-50 px-3 py-2">
              <div><p className="text-xs font-bold text-blue-950">回访与跟进 · 准备页</p><p className="text-[10px] text-blue-700">客户记录已带入，可在开始前继续修正</p></div>
              <span className={`rounded-full px-2 py-1 text-[10px] font-semibold ${stage === 2 ? 'animate-pulse bg-amber-100 text-amber-900' : 'bg-emerald-100 text-emerald-800'}`}>{stage === 2 ? '正在跳转…' : '已带入'}</span>
            </div>
            <div className="grid gap-2 p-3 sm:grid-cols-2">
              <div className="rounded-md border border-slate-200 p-2"><p className="text-[10px] text-slate-500">客户姓名</p><p className="mt-1 text-xs font-semibold text-slate-800">孙经理</p></div>
              <div className="rounded-md border border-slate-200 p-2"><p className="text-[10px] text-slate-500">当前进度</p><p className="mt-1 text-xs font-semibold text-slate-800">已了解课程，预算待确认</p></div>
              <div className="rounded-md border border-slate-200 p-2 sm:col-span-2"><p className="text-[10px] text-slate-500">回访预期</p><p className={`mt-1 text-xs ${stage >= 3 ? 'font-semibold text-slate-800' : 'text-slate-300'}`}>{stage >= 3 ? '确认试听时间并推进下一步' : '等待填写…'}</p></div>
            </div>
            <div className="flex justify-end border-t border-slate-100 px-3 py-2"><span className={`rounded-md px-3 py-1.5 text-[11px] font-semibold text-white ${stage >= 3 ? 'bg-emerald-600' : 'bg-slate-400'}`}>开始回访对练</span></div>
          </div>
        )}

        {hasChat && !followUpPreparationOpened && (
          <div className="space-y-2 rounded-lg border border-slate-200 bg-white p-3">
            {sample.messages?.map((message, index) => (
              <div key={`${message.role}-${index}`} className={`flex ${message.role === 'sales' ? 'justify-end' : 'justify-start'}`}>
                <div className={`max-w-[80%] rounded-xl px-3 py-2 text-[11px] ${message.role === 'sales' ? 'rounded-br-sm bg-blue-600 text-white' : 'rounded-bl-sm bg-slate-100 text-slate-800'} ${stage === 0 && index > 0 ? 'opacity-30' : 'opacity-100'}`}>{message.text}</div>
              </div>
            ))}
          </div>
        )}

        {!hasChat && sample.rows && !followUpPreparationOpened && (
          <div className="rounded-lg border border-slate-200 bg-white p-3">
            {sample.rows.map((row, index) => (
              <div key={`${row.primary}-${index}`} className="flex items-center justify-between border-b border-slate-100 py-2 last:border-b-0">
                <div><p className="text-xs font-semibold text-slate-800">{row.primary}</p><p className="text-[10px] text-slate-500">{row.secondary}</p></div>
                <span className="rounded bg-blue-50 px-2 py-1 text-[10px] font-medium text-blue-700">{row.badge}</span>
              </div>
            ))}
          </div>
        )}

        {sample.bubble && !followUpPreparationOpened && (
          <div className={`ml-auto max-w-sm rounded-xl border-2 bg-white p-3 shadow-lg transition-all duration-500 ${stage >= 2 ? 'translate-y-0 border-blue-300 opacity-100' : 'translate-y-3 border-slate-200 opacity-20'}`}>
            <div className="flex items-start gap-2">
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-blue-100 text-sm">💬</span>
              <div className="min-w-0 flex-1">
                <p className="text-xs font-bold text-slate-900">{sample.bubble.title}</p>
                <p className="mt-1 text-[11px] leading-5 text-slate-600">{sample.bubble.body}</p>
                <button type="button" className={`mt-2 rounded-md px-3 py-1.5 text-[11px] font-semibold text-white ${stage >= 3 ? 'bg-emerald-600' : 'bg-blue-600'}`}>{stage >= 3 ? '已确认' : sample.bubble.action}</button>
              </div>
            </div>
          </div>
        )}

        {stage >= 3 && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-[11px] font-medium text-emerald-800">{sample.result}</div>}
      </div>
      <MockCursor visible={stage === 1 || stage === 2} clicking={stage === 1 || stage === 2} position={{ left: stage === 1 ? '82%' : '73%', top: stage === 1 ? '23%' : '68%' }} />
    </WindowChrome>
  )
}

function FormScene({ task, stage }: { task: GuideDemoTask; stage: number }) {
  const sample = task.sample
  const fields = sample.fields || []
  return (
    <WindowChrome title={sample.windowTitle}>
      <div className="mx-auto max-w-3xl space-y-3">
        <div>
          <p className="text-sm font-bold text-slate-900">{sample.sectionLabel || '填写准备信息'}</p>
          <p className="text-[11px] text-slate-500">示例内容会决定 AI 客户如何开始对话</p>
        </div>
        <div className="grid gap-2 rounded-lg border border-slate-200 bg-white p-3 sm:grid-cols-2">
          {fields.map((field, index) => (
            <div key={field.label} className={`rounded-lg border px-3 py-2 transition ${stage === index + 1 ? 'border-blue-400 bg-blue-50/50 ring-2 ring-blue-100' : 'border-slate-200 bg-white'}`}>
              <p className="text-[10px] font-medium text-slate-500">{field.label}</p>
              <p className={`mt-1 truncate text-xs ${stage > index ? 'font-semibold text-slate-900' : 'text-slate-300'}`}>{stage > index ? field.value : '等待填写…'}</p>
            </div>
          ))}
        </div>
        <div className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-2">
          <span className="text-[11px] text-slate-500">填写完成后，系统会整理客户背景和训练目标。</span>
          <span className={`rounded-md px-3 py-1.5 text-[11px] font-semibold text-white ${stage >= fields.length ? 'bg-emerald-600' : 'bg-blue-600'}`}>{stage >= fields.length ? '准备完成' : '开始对练'}</span>
        </div>
        {stage >= fields.length && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-[11px] font-medium text-emerald-800">{sample.result}</div>}
      </div>
      <MockCursor visible={stage > 0 && stage < fields.length + 1} clicking={stage === fields.length} position={{ left: '78%', top: '78%' }} />
    </WindowChrome>
  )
}

function ReportScene({ task, stage }: { task: GuideDemoTask; stage: number }) {
  const sample = task.sample
  const metrics = sample.metrics || []
  return (
    <WindowChrome title={sample.windowTitle}>
      <div className="mx-auto max-w-3xl space-y-3">
        <div>
          <p className="text-sm font-bold text-slate-900">{sample.sectionLabel || '报告与统计'}</p>
          <p className="text-[11px] text-slate-500">用具体数据说明当前结果</p>
        </div>
        {metrics.length > 0 && (
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {metrics.map((metric, index) => (
              <div key={metric.label} className={`rounded-lg border border-slate-200 bg-white p-3 transition ${stage >= index ? 'translate-y-0 opacity-100' : 'translate-y-2 opacity-30'}`}>
                <p className="text-[10px] text-slate-500">{metric.label}</p>
                <p className="mt-1 text-lg font-bold text-slate-900">{metric.value}</p>
              </div>
            ))}
          </div>
        )}
        {sample.rows && (
          <div className="rounded-lg border border-slate-200 bg-white">
            {sample.rows.map((row, index) => (
              <div key={`${row.primary}-${index}`} className={`flex items-center justify-between border-b border-slate-100 px-3 py-2 last:border-b-0 ${stage >= 1 && index === 0 ? 'bg-blue-50/70' : ''}`}>
                <div><p className="text-xs font-semibold text-slate-800">{row.primary}</p><p className="text-[10px] text-slate-500">{row.secondary}</p></div>
                <span className="rounded bg-slate-100 px-2 py-1 text-[10px] font-medium text-slate-600">{row.badge}</span>
              </div>
            ))}
          </div>
        )}
        {stage >= 2 && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-[11px] font-medium text-emerald-800">{sample.result}</div>}
      </div>
      <MockCursor visible={stage === 1} clicking position={{ left: '78%', top: '42%' }} />
    </WindowChrome>
  )
}

function SettingsScene({ task, stage }: { task: GuideDemoTask; stage: number }) {
  const sample = task.sample
  const toggles = sample.toggles || []
  return (
    <WindowChrome title={sample.windowTitle}>
      <div className="mx-auto max-w-3xl space-y-3">
        <div>
          <p className="text-sm font-bold text-slate-900">{sample.sectionLabel || '偏好设置'}</p>
          <p className="text-[11px] text-slate-500">修改后会立即反映在页面状态中</p>
        </div>
        <div className="space-y-2 rounded-lg border border-slate-200 bg-white p-3">
          {toggles.map((toggle, index) => {
            const on = stage >= 2 && index === 0 ? !toggle.on : toggle.on
            return (
              <div key={toggle.label} className="flex items-center justify-between rounded-lg border border-slate-100 px-3 py-2">
                <span className="text-xs font-medium text-slate-700">{toggle.label}</span>
                <span className={`relative h-6 w-11 rounded-full transition ${on ? 'bg-blue-600' : 'bg-slate-300'}`}><span className={`absolute top-1 h-4 w-4 rounded-full bg-white shadow transition-all ${on ? 'left-6' : 'left-1'}`} /></span>
              </div>
            )
          })}
        </div>
        {stage >= 2 && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-[11px] font-medium text-emerald-800">{sample.result}</div>}
      </div>
      <MockCursor visible={stage === 1} clicking position={{ left: '82%', top: '39%' }} />
    </WindowChrome>
  )
}

function DemoScene({ task, stage }: { task: GuideDemoTask; stage: number }) {
  if (task.kind === 'search') return <SearchScene task={task} stage={stage} />
  if (task.kind === 'table') return <TableScene task={task} stage={stage} />
  if (task.kind === 'bubble') return <BubbleScene task={task} stage={stage} />
  if (task.kind === 'form') return <FormScene task={task} stage={stage} />
  if (task.kind === 'settings') return <SettingsScene task={task} stage={stage} />
  return <ReportScene task={task} stage={stage} />
}

function DestinationScene({ destination }: { destination: NonNullable<NonNullable<GuideDemoTask['visual']>['frames'][number]['destination']> }) {
  if (destination === 'materials-found') return <div className="min-h-[22rem] bg-white p-5 text-slate-800">
    <button type="button" className="rounded-lg bg-blue-600 px-3 py-2 text-xs font-semibold text-white">收起资料</button>
    <div className="mt-3 rounded-xl bg-slate-50 p-3"><p className="text-xs font-bold">背景介绍：上海中学</p><p className="mt-1 text-xs leading-5 text-slate-600">本次练习围绕高中数学课程咨询展开，家长希望先了解课程安排，再决定是否报名。</p></div>
    <div className="mt-3 rounded-xl border border-slate-200 p-3"><p className="text-sm font-bold">已检索到的相关资料</p>{['学校背景与数学培养方向', '高二数学学习内容与进阶要求', '高中数学课程的一般框架'].map((item, index) => <div key={item} className="mt-2 rounded-lg bg-slate-50 px-3 py-2 text-xs"><span className="mr-2 font-semibold text-blue-600">{index + 1}.</span>{item}<p className="mt-1 pl-5 text-[11px] text-blue-600">来源与检索摘要</p></div>)}</div>
    <div className="mt-3 grid gap-2 sm:grid-cols-2"><button type="button" className="rounded-lg bg-blue-600 px-3 py-2 text-xs font-semibold text-white">展示 PDF</button><button type="button" className="rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-xs font-semibold text-blue-700">下载 PDF</button></div>
  </div>

  if (destination === 'review') return <div className="min-h-[22rem] bg-slate-50 p-5 text-slate-800">
    <div className="flex items-start justify-between border-b border-slate-200 bg-white px-4 py-3"><div><p className="text-lg font-bold">对练复盘</p><p className="mt-1 text-xs text-slate-500">本次练习的评分、改进建议与下次重点</p></div><span className="text-xl text-slate-400">×</span></div>
    <div className="mt-4 rounded-xl bg-white p-4 shadow-sm"><p className="text-sm font-bold">能力评估</p><div className="mt-3 grid grid-cols-4 gap-2 text-center">{[['综合', '82'], ['现状', '80'], ['痛点', '75'], ['价值', '70']].map(([label, score]) => <div key={label} className="rounded-lg bg-slate-50 p-2"><p className="text-lg font-bold text-blue-600">{score}</p><p className="text-[10px] text-slate-500">{label}</p></div>)}</div></div>
    <div className="mt-4 rounded-xl bg-white p-4 shadow-sm"><div className="flex gap-2"><span className="rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white">做得好</span><span className="rounded-md bg-slate-100 px-3 py-1.5 text-xs text-slate-600">需改进</span></div><p className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-slate-700">先确认了客户当前的学习情况，再推进下一步。</p></div>
  </div>

  if (destination === 'customer-confirmed') return <div className="min-h-[22rem] bg-white p-5 text-slate-800">
    <div className="flex items-start justify-between"><div><p className="text-xl font-bold">客户管理</p><p className="mt-1 text-xs text-slate-500">周末班咨询跟进表（教学示例）</p></div><span className="rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-700">待确认内容已处理</span></div>
    <div className="mt-5 overflow-hidden rounded-xl border border-slate-200"><div className="grid grid-cols-4 bg-slate-50 px-3 py-3 text-xs font-semibold text-slate-600"><span>家长姓名</span><span>意向课程</span><span>沟通摘要</span><span>下次回访</span></div><div className="grid grid-cols-4 px-3 py-4 text-xs"><span>林女士</span><span>初二数学周末小班</span><span>希望先试听</span><span>2026-12-05</span></div></div>
    <p className="mt-3 rounded-lg bg-emerald-50 px-3 py-2 text-xs text-emerald-800">黄色待确认内容已保存，表格可继续搜索、编辑或发起回访。</p>
  </div>

  if (destination === 'customer-search-results') return <div className="min-h-[22rem] bg-white p-5 text-slate-800">
    <div className="flex gap-2"><div className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm">林女士</div><button type="button" className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white">搜索</button></div><p className="mt-3 text-xs text-slate-500">找到 1 条匹配客户记录</p>
    <div className="mt-3 overflow-hidden rounded-xl border border-slate-200"><div className="grid grid-cols-4 bg-slate-50 px-3 py-3 text-xs font-semibold text-slate-600"><span>家长姓名</span><span>意向课程</span><span>沟通摘要</span><span>操作</span></div><div className="grid grid-cols-4 px-3 py-4 text-xs"><span>林女士</span><span>初二数学周末小班</span><span>希望先试听</span><button type="button" className="w-fit rounded bg-blue-600 px-2 py-1 text-[11px] text-white">回访</button></div></div>
  </div>

  return <div className="min-h-[22rem] bg-white p-6 text-sm text-slate-700">{destination}</div>
}

function PptScreenshot({ task, frameIndex, animateCursor = false, cursorAtStart = false, clicking = false }: { task: GuideDemoTask; frameIndex: number; animateCursor?: boolean; cursorAtStart?: boolean; clicking?: boolean }) {
  const frames = task.visual?.frames || []
  const frame = frames[Math.min(frameIndex, frames.length - 1)]
  if (!frame) return null

  return (
    <div className="relative overflow-hidden rounded-xl border border-slate-200 bg-slate-100 shadow-sm">
      {frame.destination ? <DestinationScene destination={frame.destination} /> : frame.src && <img
          src={frame.src}
          alt={`${task.title}操作截图`}
          className={frame.crop ? 'block h-64 w-full object-cover bg-white sm:h-80' : 'block max-h-[28rem] w-full object-contain bg-white'}
          style={frame.crop ? { objectPosition: `center ${frame.crop}` } : undefined}
        />}
      {animateCursor && (
        <div className="pointer-events-none absolute z-30 -translate-x-[18%] -translate-y-[16%] transition-all duration-[650ms] ease-out" style={{ left: cursorAtStart ? '8%' : frame.cursor.left, top: cursorAtStart ? '88%' : frame.cursor.top }} aria-hidden="true">
          {clicking && <span className="absolute left-1 top-1 h-9 w-9 rounded-full border-2 border-blue-500/70 bg-blue-300/30 animate-ping" />}
          <svg className="relative h-9 w-9 drop-shadow-lg" viewBox="0 0 24 24" fill="none"><path d="M5 3l13 9-6 1.5L9 20 5 3z" fill="white" stroke="#111827" strokeWidth="1.8" strokeLinejoin="round" /></svg>
        </div>
      )}
    </div>
  )
}

function PptStaticGuide({ task }: { task: GuideDemoTask }) {
  const [step, setStep] = useState(0)
  const frameCount = task.visual?.frames.length || 0
  const selectedStep = Math.min(step, Math.max(0, frameCount - 1))

  return (
    <div className="space-y-3">
      <p className="text-xs text-slate-500">使用 PPT 原始操作截图。选择步骤后，只显示当前动作所在的页面，不额外遮挡原有按钮。</p>
      <PptScreenshot task={task} frameIndex={selectedStep} />
      <div className="grid gap-2 sm:grid-cols-3">
        {task.steps.map((stepText, index) => (
          <button key={stepText} type="button" onClick={() => setStep(index)} className={`flex gap-2 rounded-lg border p-2.5 text-left text-xs transition ${selectedStep === index ? 'border-blue-300 bg-blue-50 text-slate-800 shadow-sm' : 'border-slate-200 bg-white text-slate-600 hover:border-blue-200'}`}>
            <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-blue-600 text-[10px] font-bold text-white">{index + 1}</span>
            <span>{stepText}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

function SimpleFeatureGuide({ task }: { task: GuideDemoTask }) {
  return (
    <div className="space-y-4 rounded-xl border border-slate-200 bg-slate-50 p-4">
      <div>
        <p className="text-sm font-semibold text-slate-900">功能说明</p>
        <p className="mt-1 text-xs leading-5 text-slate-600">这是简单功能的静态示例，不播放与实际操作不一致的动效。</p>
      </div>
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white p-2 shadow-sm"><DemoScene task={task} stage={task.steps.length} /></div>
      <ol className="space-y-2 border-t border-slate-200 pt-3">
        {task.steps.map((step, index) => <li key={step} className="flex gap-2 text-xs leading-5 text-slate-700"><span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-slate-200 text-[10px] font-bold text-slate-700">{index + 1}</span><span>{step}</span></li>)}
      </ol>
    </div>
  )
}

export default function GuideTaskCard({ task, view: controlledView }: { task: GuideDemoTask; view?: GuideTaskCardView }) {
  const [internalView, setInternalView] = useState<GuideTaskCardView>('static')
  const [stage, setStage] = useState(0)
  const [isPlaying, setIsPlaying] = useState(false)
  const [animationPhase, setAnimationPhase] = useState<AnimationPhase>('idle')
  const view = controlledView || internalView
  // Stage 0 is the untouched page. Each task step owns one following frame,
  // so a three-step task can show typing/clicking, feedback, and the final result.
  const lastStage = Math.max(1, task.steps.length)

  useEffect(() => {
    if (!isPlaying) return
    if (stage >= lastStage) {
      setIsPlaying(false)
      setAnimationPhase('idle')
      return
    }

    if (!task.visual) {
      const timer = window.setTimeout(() => setStage(current => Math.min(current + 1, lastStage)), 1000)
      return () => window.clearTimeout(timer)
    }

    const delay = animationPhase === 'move' ? 700 : animationPhase === 'pause' ? 1300 : 250
    const timer = window.setTimeout(() => {
      if (animationPhase === 'move') setAnimationPhase('pause')
      else if (animationPhase === 'pause') setAnimationPhase('click')
      else {
        setStage(current => Math.min(current + 1, lastStage))
        setAnimationPhase('move')
      }
    }, delay)
    return () => window.clearTimeout(timer)
  }, [animationPhase, isPlaying, lastStage, stage, task.visual])

  useEffect(() => {
    setStage(0)
    setIsPlaying(false)
    setAnimationPhase('idle')
  }, [controlledView])

  const switchView = (next: GuideTaskCardView) => {
    setIsPlaying(false)
    setStage(0)
    setAnimationPhase('idle')
    setInternalView(next)
  }

  const playOnce = () => {
    setInternalView('dynamic')
    setStage(0)
    setAnimationPhase(task.visual ? 'move' : 'idle')
    setIsPlaying(true)
  }

  const progress = useMemo(() => `${(stage / lastStage) * 100}%`, [lastStage, stage])

  return (
    <article className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-col gap-3 border-b border-slate-100 p-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-base font-bold text-slate-900">{task.title}</p>
          <p className="mt-1 max-w-3xl text-xs leading-5 text-slate-500">{task.useCase}</p>
          {task.prerequisite && <p className="mt-2 inline-flex rounded-md bg-amber-50 px-2 py-1 text-[11px] leading-4 text-amber-800"><span className="mr-1 font-semibold">操作前提：</span>{task.prerequisite}</p>}
        </div>
        {!controlledView && <div className="flex shrink-0 rounded-lg bg-slate-100 p-1">
          <button type="button" onClick={() => switchView('static')} aria-pressed={view === 'static'} className={`rounded-md px-3 py-1.5 text-xs font-medium ${view === 'static' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-800'}`}>分步截图</button>
          <button type="button" onClick={() => switchView('dynamic')} aria-pressed={view === 'dynamic'} className={`rounded-md px-3 py-1.5 text-xs font-medium ${view === 'dynamic' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-800'}`}>动效演示</button>
        </div>}
      </div>

      <div className="space-y-3 p-4">
        {view === 'static' ? (
          task.visual ? <PptStaticGuide task={task} /> : <SimpleFeatureGuide task={task} />
        ) : task.visual ? (
          <>
            <PptScreenshot task={task} frameIndex={stage} animateCursor cursorAtStart={!isPlaying && stage === 0} clicking={animationPhase === 'click' && Boolean(task.visual.frames[Math.min(stage, task.visual.frames.length - 1)]?.cursor.click)} />
            <div className="h-1.5 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full bg-blue-600 transition-all duration-500" style={{ width: progress }} /></div>
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between" aria-live="polite">
              <div className="flex flex-wrap gap-2">
                {task.steps.map((step, index) => (
                  <button key={step} type="button" disabled={isPlaying} onClick={() => setStage(index + 1)} className={`rounded-full px-2.5 py-1 text-left text-[10px] font-medium transition ${index + 1 <= stage ? 'bg-blue-100 text-blue-800' : 'bg-slate-100 text-slate-400 hover:text-slate-700'} disabled:cursor-wait`}>{index + 1}. {step}</button>
                ))}
              </div>
              <button type="button" onClick={playOnce} disabled={isPlaying} className="shrink-0 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-wait disabled:opacity-60">
                {isPlaying ? '正在播放…' : stage === lastStage && stage > 0 ? '重新播放' : '播放一次'}
              </button>
            </div>
            <p className="text-[11px] text-slate-400">鼠标会先移动到目标位置、停顿约 1.3 秒后再点击；所有演示均不超过 10 秒，结束后停留在最终画面。</p>
          </>
        ) : (
          <SimpleFeatureGuide task={task} />
        )}
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800"><span className="font-semibold">完成结果：</span>{task.result}</div>
      </div>
    </article>
  )
}
