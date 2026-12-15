export type GuideDemoKind = 'search' | 'table' | 'bubble' | 'form' | 'report' | 'settings'

export interface GuideDemoRow {
  primary: string
  secondary: string
  badge?: string
}

export interface GuideDemoVisualFrame {
  src: string
  cursor: { left: string; top: string; click?: boolean }
}

export interface GuideDemoVisual {
  frames: Array<GuideDemoVisualFrame | null>
}

const shot = (name: string, left = '50%', top = '50%'): GuideDemoVisualFrame => ({
  src: `/guide/${name}.png`, cursor: { left, top },
})

export interface GuideDemoTask {
  id: string
  title: string
  useCase: string
  prerequisite?: string
  steps: string[]
  result: string
  kind: GuideDemoKind
  visual?: GuideDemoVisual
  sample: {
    windowTitle: string
    sectionLabel?: string
    query?: string
    rows?: GuideDemoRow[]
    fields?: Array<{ label: string; value: string }>
    metrics?: Array<{ label: string; value: string }>
    messages?: Array<{ role: 'ai' | 'sales'; text: string }>
    bubble?: { title: string; body: string; action: string }
    toggles?: Array<{ label: string; on: boolean }>
    result?: string
  }
}

export const GUIDE_DEMOS: Record<string, GuideDemoTask[]> = {
  dashboard: [
    {
      id: 'recent-review',
      title: '从最近活动查看复盘',
      useCase: '想继续查看刚完成的练习，确认得分和需要改进的地方。',
      prerequisite: '已完成至少一次练习，仪表盘才会显示对应记录。',
      steps: ['在“最近活动”中点击需要复盘的一条已完成练习'],
      result: '系统进入该次练习的复盘页，可继续查看对话、评分和改进建议。',
      kind: 'report',
      visual: { frames: [shot('dashboard-recent-activity', '48%', '20%')] },
      sample: {
        windowTitle: '仪表盘 · 最近活动',
        sectionLabel: '最近活动',
        metrics: [
          { label: '平均得分', value: '82.4' },
          { label: '本周练习', value: '3 次' },
        ],
        rows: [
          { primary: '初二数学咨询', secondary: '今天 10:24 · 已完成', badge: '82 分' },
          { primary: '高三价格异议', secondary: '昨天 18:10 · 已完成', badge: '76 分' },
        ],
        result: '复盘报告已打开：沟通 84 · 需求挖掘 80 · 成交推进 83',
      },
    },
    {
      id: 'weekly-progress',
      title: '查看本周训练进度',
      useCase: '每天开始训练前，先确认本周练了几次、主要提升在哪里。',
      steps: ['查看本周进度', '对比平均得分', '决定今天练哪个模式'],
      result: '根据本周数据进入对练或历史复盘。',
      kind: 'report',
      visual: { frames: [shot('dashboard-weekly-progress', '55%', '40%'), null, null] },
      sample: {
        windowTitle: '仪表盘 · 本周训练',
        sectionLabel: '本周概览',
        metrics: [
          { label: '本周练习', value: '3 / 5 次' },
          { label: '练习时长', value: '42 分钟' },
          { label: '平均得分', value: '82.4' },
          { label: '连续练习', value: '4 天' },
        ],
        result: '本周弱项：价格异议处理，建议继续练习。',
      },
    },
  ],
  practice: [
    {
      id: 'select-training-module',
      title: '选择训练模块',
      useCase: '先按本次沟通目标选择对应的训练入口，例如从头练习完整销售流程。',
      steps: ['在目标训练卡中点击“开始准备”'],
      result: '进入该训练模块的准备页，开始填写本次客户情景。',
      kind: 'form',
      visual: {
        frames: [
          { src: '/guide/practice-module-select.png', cursor: { left: '12%', top: '42%', click: true } },
        ],
      },
      sample: {
        windowTitle: '对练 · 选择训练模块',
        sectionLabel: '完整销售对练',
        fields: [
          { label: '沟通联系人', value: '张三' },
          { label: '当前进度', value: '已了解课程，犹豫价格' },
          { label: '本次目标', value: '推进试听并确认下一步' },
        ],
        result: '已进入该训练模块的准备页。',
      },
    },
    {
      id: 'prepare-practice',
      title: '填写客户情景并生成 SPIN 清单',
      useCase: '准备与家长或学生沟通时，直接使用招生跟进记录或补充外部资料。',
      prerequisite: '已在训练模块卡中点击“开始准备”。',
      steps: ['在准备页直接填写；需要带入记录时，点击页首“客户列表”或“历史填写”', '核对客户姓名，按需填写学校，补齐拟推荐课程和本次沟通目标', '向下查看生成的 SPIN 提问清单，区分现状、问题、影响和价值'],
      result: '客户情景和 SPIN 清单准备好后，可继续查看资料与参考话术。',
      kind: 'form',
      visual: { frames: [
        { src: '/guide/practice-preparation-entry.png', cursor: { left: '56%', top: '10%' } },
        { src: '/guide/practice-spin-before.png', cursor: { left: '50%', top: '48%', click: true } },
        shot('practice-spin-questions-redacted', '49%', '40%'),
      ] },
      sample: {
        windowTitle: '对练 · 情景准备',
        sectionLabel: '完整销售对练',
        fields: [
          { label: '客户姓名', value: '孙经理' },
          { label: '当前进度', value: '已了解课程，犹豫价格' },
          { label: '本次目标', value: '推进试听并确认下一步' },
        ],
        result: '客户情景整理完成。',
      },
    },
    {
      id: 'materials-and-talking-points',
      title: '查看搜索结果和参考气泡后开始对练',
      useCase: '在进入对练前，先查看系统生成的销售资料，再决定是否采用推荐的沟通切入点。',
      prerequisite: '客户情景和必填信息已整理完成。',
      steps: ['填写学校或课程后，向下查看公开资料搜索结果与来源', '在 SPIN 清单下方查看“这个场景，可以怎么聊”的参考气泡', '按需生成或下载准备资料 PDF', '确认必填项后，点击“直接进入对练”'],
      result: '进入实时对练，AI 客户会以已填写的情景和资料为背景开始回应。',
      kind: 'bubble',
      visual: { frames: [
        shot('practice-public-research', '46%', '30%'),
        { src: '/guide/practice-talking-points.png', cursor: { left: '49%', top: '40%' } },
        { src: '/guide/practice-pdf-controls.png', cursor: { left: '28%', top: '50%' } },
        { src: '/guide/practice-talking-points.png', cursor: { left: '49%', top: '87%' } },
      ] },
      sample: {
        windowTitle: '对练 · 销售资料与话术',
        sectionLabel: '进入对练前',
        bubble: {
          title: '这个场景，可以怎么聊',
          body: '提供可参考的提问角度，实际消息仍由你决定和发送。',
          action: '直接进入对练',
        },
        result: '准备完成，进入实时对练。',
      },
    },
    {
      id: 'milestone-trial',
      title: '确认试听里程碑',
      useCase: '客户已经答应试听，需要确认这次沟通真的发生并推进时间线。',
      steps: ['客户答应试听', '侧栏出现“待办事件 · 试听”', '选择试听结果并确认'],
      result: '系统插入时间推进提示，后续对话会承认试听已经发生。',
      kind: 'bubble',
      visual: { frames: [null, shot('practice-live-tip', '45%', '18%'), null] },
      sample: {
        windowTitle: '对练 · 试听里程碑',
        sectionLabel: '实时对话',
        messages: [
          { role: 'sales', text: '那我先给您约周六上午的试听，可以吗？' },
          { role: 'ai', text: '可以，周六上午我们有时间。' },
        ],
        bubble: {
          title: '待办事件 · 试听',
          body: '家长已答应试听。完成试听后，请选择结果继续推进。',
          action: '确认试听结果',
        },
        result: '⏩ 时间推进：试听已完成，家长反馈满意。',
      },
    },
    {
      id: 'end-practice',
      title: '结束对练并查看报告',
      useCase: '家长已经明确报名、拒绝或仍在犹豫，可以结束本轮训练。',
      steps: ['点击“结束对练并查看复盘”', '先查看本阶段总结，再打开完整复盘', '查看综合评价与 SPIN 四维评分', '阅读做得好、需改进和下次练习重点'],
      result: '生成总分、能力分项和改进建议。',
      kind: 'report',
      visual: { frames: [shot('practice-end-controls', '30%', '50%'), shot('practice-phase-summary', '76%', '91%'), shot('practice-review-score', '50%', '35%'), shot('practice-review-details', '50%', '26%')] },
      sample: {
        windowTitle: '对练 · 结束与复盘',
        sectionLabel: '最终复盘',
        metrics: [
          { label: '综合得分', value: '86' },
          { label: '沟通表达', value: '88' },
          { label: '需求挖掘', value: '81' },
          { label: '成交推进', value: '89' },
        ],
        result: '复盘已生成：优势是价值拆解，下一步需加强预算确认。',
      },
    },
    {
      id: 'research-or-kb-search',
      title: '检索公开资料或自己搜知识库',
      useCase: '需要在进入对练前确认学校、课程或退费规则等依据。',
      prerequisite: '已填写学校、机构、课程、年级或学科中的至少一项。',
      steps: ['填写学校、机构或课程后，等待准备页自动检索公开资料', '需要查内部资料时，在搜索框输入关键词并点击“搜索知识库”', '查看检索结果的来源和日期，区分内部知识与外部网络'],
      result: '资料带来源展示：内部知识标注“知识库 · 内部”，网络补充标注“外部网络 · 仅供参考”。',
      kind: 'search',
      visual: { frames: [
        shot('practice-research-loading', '43%', '19%'),
        shot('practice-knowledge-search-controls', '47%', '73%'),
        shot('practice-public-research', '30%', '10%'),
      ] },
      sample: {
        windowTitle: '对练 · 外部公开资料',
        sectionLabel: '检索结果',
        query: '退费规则',
        rows: [
          { primary: '退费与转班规则（内部）', secondary: '来源：教务制度汇编.pdf', badge: '96%' },
          { primary: '学校收费与作息公开说明', secondary: '来源：学校官网 · 2026-09-01', badge: '外部' },
        ],
        result: '找到 1 条内部资料和 1 条公开来源，均已标注出处。',
      },
    },
    {
      id: 'live-coaching-panel',
      title: '跟着侧栏实时指导推进对话',
      useCase: '不清楚下一句该问什么，或者担心重复问客户已经说过的信息。',
      steps: ['进入实时对练后，先看侧栏“这一句说什么”的建议', '发送一轮消息后再看更新后的提醒，按实际情况决定下一句', '展开“我的问题清单”，查看自动识别或手动勾选的已问问题', '查看“待确认的客户信息”，识别还需要询问的内容', '展开“已知客户信息”，避免重复询问已确认的内容'],
      result: '侧栏随对话更新建议与信息状态；建议供参考，消息仍由你决定。',
      kind: 'bubble',
      visual: { frames: [shot('practice-live-tip', '46%', '55%'), shot('practice-live-tip', '48%', '72%'), shot('practice-question-checklist', '43%', '49%'), shot('practice-unknown-customer', '43%', '40%'), shot('practice-known-customer', '43%', '40%')] },
      sample: {
        windowTitle: '对练 · 实时指导',
        sectionLabel: '实时对话',
        messages: [
          { role: 'ai', text: '孩子现在高二，在松江二中。' },
          { role: 'sales', text: '高二数学主要卡在哪几块？' },
        ],
        bubble: {
          title: '这一句说什么',
          body: '年级和学校已确认，可以直接切入薄弱科目：您重点想提升哪一科？',
          action: '已记录到问题清单',
        },
        result: '“学生年级”“就读学校”已记为已知信息，侧栏不再提示询问。',
      },
    },
    {
      id: 'practice-timer',
      title: '暂停并累计练习时长',
      useCase: '中途接电话或离开，回来后继续练习，不想把离开的时间算进去。',
      steps: ['在对话底部查看本次用时', '离开前点击“⏸ 暂停”', '回来后点击“▶ 继续”；退出再进入仍会接着累计'],
      result: '暂停期间不计时，画像页的练习时长按实际练习时间累计。',
      kind: 'report',
      visual: { frames: [shot('practice-timer-controls', '36%', '50%'), shot('practice-timer-controls', '71%', '50%'), shot('practice-timer-controls', '71%', '50%')] },
      sample: {
        windowTitle: '对练 · 练习计时',
        sectionLabel: '本次练习',
        metrics: [
          { label: '本次用时', value: '12:36' },
          { label: '暂停时长', value: '03:12（不计入）' },
          { label: '累计练习', value: '26 分 40 秒' },
        ],
        result: '退出对话后再次进入，计时从 12:36 继续。',
      },
    },
  ],
  customers: [
    {
      id: 'locate-pending-content',
      title: '定位并处理待确认内容',
      useCase: '黄色内容分散在很多行时，集中查看 AI 不确定的内容。',
      prerequisite: '当前表格存在待确认项时，表头才显示“定位”。',
      steps: ['打开有黄色待确认项的客户表格', '在最右侧“待确认内容”表头点击“定位”', '在集中列表逐项核对，可确认单项或当前行', '处理后返回原表格，继续编辑其余客户信息'],
      result: '集中列表保留原始行号，已确认的黄色项会从待确认列表移除。',
      kind: 'table',
      visual: { frames: [shot('customer-table-toolbar', '81%', '77%'), shot('customer-locate-header', '79%', '49%'), shot('customer-pending-redacted', '92%', '49%'), shot('customer-pending-redacted', '91%', '18%')] },
      sample: { windowTitle: '客户管理 · 定位待确认内容', sectionLabel: '待确认内容', result: '已核对的内容从待确认列表移除。' },
    },
    {
      id: 'import-table',
      title: '导入并确认客户表格',
      useCase: '把 Excel 客户名单导入系统，并处理 AI 不确定的黄色单元格。',
      steps: ['在客户管理页点击“上传表格”并选择客户文件', '等待识别完成，再从“已导入表格”选择目标表格', '核对黄色待确认项，必要时使用“定位”集中处理'],
      result: '表格可以正常搜索和编辑，黄色状态消失。',
      kind: 'table',
      visual: { frames: [shot('customer-management-header', '92%', '50%'), shot('customer-imported-tables', '60%', '54%'), shot('customer-table-toolbar', '71%', '13%')] },
      sample: {
        windowTitle: '客户管理 · 导入表格',
        sectionLabel: '华东区客户到访记录（手填）',
        rows: [
          { primary: '张三', secondary: '13800138000', badge: '预算待确认' },
          { primary: '李四', secondary: '13912345678', badge: '已确认' },
          { primary: '孙经理', secondary: '13700022222', badge: '已确认' },
        ],
        result: '已确认 1 条待校验内容，表格识别完成。',
      },
    },
    {
      id: 'search-customer',
      title: '搜索并定位客户',
      useCase: '客户很多时，用姓名、电话或备注快速找到某一条记录。',
      steps: ['在搜索框输入客户姓名、电话或备注', '点击“搜索”，让表格按该关键词筛选'],
      result: '表格仅保留匹配记录，随后可在该行继续编辑或发起回访。',
      kind: 'search',
      visual: { frames: [shot('customer-search-field', '43%', '72%'), shot('customer-table-toolbar', '95%', '52%')] },
      sample: {
        windowTitle: '客户管理 · 搜索客户',
        sectionLabel: '华东区客户到访记录（手填）',
        query: '孙经理',
        rows: [
          { primary: '张三', secondary: '13800138000', badge: 'A' },
          { primary: '孙经理', secondary: '13700022222', badge: 'A' },
          { primary: '王五', secondary: '13600014567', badge: 'B' },
        ],
        result: '找到 1 条记录：孙经理 · 13700022222',
      },
    },
    {
      id: 'start-follow-up',
      title: '从客户记录发起回访',
      useCase: '已经定位到某位客户，希望带着他的信息直接进入回访练习。',
      steps: ['在目标客户所在行点击“回访”', '确认客户姓名、历史沟通摘要和当前进度已自动带入', '补充本次回访预期后，点击“开始回访对练”'],
      result: '进入回访准备页面，客户上下文自动带入。',
      kind: 'bubble',
      visual: { frames: [shot('customer-followup-row', '17%', '23%'), shot('practice-followup-redacted', '50%', '49%'), shot('practice-start-followup', '48%', '50%')] },
      sample: {
        windowTitle: '客户管理 · 发起回访',
        sectionLabel: '孙经理 · 重点客户',
        rows: [
          { primary: '孙经理', secondary: '13700022222', badge: '回访' },
          { primary: '上次沟通', secondary: '已了解课程，预算待确认' },
        ],
        bubble: {
          title: '已带入客户上下文',
          body: '孙经理 · 13700022222 · 已了解课程，预算待确认',
          action: '开始回访练习',
        },
        result: '对练准备页已打开，客户资料和沟通进度已自动填入。',
      },
    },
    {
      id: 'follow-up-archive',
      title: '筛选回访档案并查看建议或纪要',
      useCase: '想跨客户表查找回访记录，或为尚未回访的客户准备下一次沟通。',
      prerequisite: '已在客户管理中导入客户表格。',
      steps: [
        '在客户管理页点击“回访档案”，进入汇总页面',
        '在“来源表格”中选择一张客户表；也可选择“全部表格”跨表查看',
        '按需输入姓名、电话、等级或学科，并设置等级、回访状态及日期范围，然后点击“搜索”',
        '查看每位客户的回访情况：未回访时打开“回访建议 PDF”，已有对练记录时打开“回访纪要 PDF”',
        '在 PDF 中核对已保存的客户信息、资料搜索与对练结果；需要留存时点击“下载”',
      ],
      result: '找到目标客户的回访资料；未回访客户可查看建议，已回访客户可回顾纪要。',
      kind: 'table',
      visual: { frames: [
        shot('followup-archive-overview', '13%', '13%'),
        shot('followup-archive-table-filter', '29%', '46%'),
        shot('followup-archive-overview', '72%', '35%'),
        shot('followup-archive-status-actions', '72%', '54%'),
        shot('followup-archive-memo-redacted', '88%', '5%'),
      ] },
      sample: { windowTitle: '客户管理 · 回访档案' },
    },
  ],
  briefs: [
    {
      id: 'read-brief',
      title: '阅读今日行业简报',
      useCase: '快速了解今天的行业变化，并判断哪些内容可转化为客户沟通话题。',
      steps: ['打开今日简报，先阅读编辑后的摘要和重点结论', '查看信息来源：政策与公开通知、行业媒体、企业或机构公开资料', '需要深入确认时，打开对应来源原文'],
      result: '获得有来源可追溯的行业话题，可作为后续沟通的背景参考。',
      kind: 'report',
      sample: {
        windowTitle: '行业简报 · 今日',
        sectionLabel: 'K12 教育行业动态',
        metrics: [
          { label: '今日新闻', value: '12 条' },
          { label: '重点信息', value: '4 条' },
          { label: '已订阅', value: '是' },
        ],
        result: '示例重点：通货膨胀背景下，家长的教育预算决策周期可能延长。',
      },
    },
    {
      id: 'brief-subscription',
      title: '订阅每日推送',
      useCase: '希望系统每天自动整理已订阅来源的信息，不需要主动逐个搜索。',
      steps: ['打开“我的订阅”，勾选要关注的行业', '按需填写关键词，让推送更精准', '点击“保存订阅”，确认保存成功'],
      result: '后台每天 8:30 拉取订阅行业的新闻；也可点击“立即刷新”。',
      kind: 'settings',
      visual: { frames: [shot('brief-subscribe-form', '38%', '40%'), shot('brief-subscribe-form', '49%', '69%'), shot('brief-subscribe-saved', '28%', '49%')] },
      sample: {
        windowTitle: '行业简报 · 推送设置',
        sectionLabel: '每日简报',
        toggles: [
          { label: '每日简报推送', on: true },
          { label: '重点关注政策变化', on: true },
        ],
        result: '已保存：每天 08:30 推送行业简报。',
      },
    },
    {
      id: 'brief-once',
      title: '一次性生成行业简报',
      useCase: '临时需要某个行业的最新资料，但不想订阅每日推送。',
      steps: ['展开“一次性生成（不订阅）”', '选择行业并按需填写关键词', '点击“生成”，再核对简报的来源原文'],
      result: '生成当前行业简报，不改变每日订阅。',
      kind: 'search',
      visual: { frames: [shot('brief-once-form', '17%', '25%'), shot('brief-once-form', '40%', '59%'), shot('brief-once-form', '94%', '56%')] },
      sample: { windowTitle: '行业简报 · 一次性生成' },
    },
  ],
  knowledge: [
    {
      id: 'upload-knowledge',
      title: '上传销售资料',
      useCase: '把团队话术、产品资料或案例 PDF 放入知识库。',
      steps: ['进入“文档管理”，选择原始 PDF 文件和资料类型', '点击“上传并入库”，等待处理完成', '点击“刷新状态”，检查文档和知识片段数量'],
      result: '文档可被知识库搜索引用。',
      kind: 'table',
      visual: { frames: [shot('knowledge-documents', '48%', '46%'), shot('knowledge-documents', '92%', '47%'), shot('knowledge-documents', '74%', '31%')] },
      sample: {
        windowTitle: '知识库 · 文档入库',
        sectionLabel: '待处理文档',
        rows: [
          { primary: '价格异议话术手册.pdf', secondary: '12.4 MB', badge: '处理中' },
          { primary: 'K12产品介绍.pdf', secondary: '8.1 MB', badge: '已完成' },
        ],
        result: '价格异议话术手册已完成入库，共 68 个片段。',
      },
    },
    {
      id: 'search-knowledge',
      title: '搜索知识库并获得结果',
      useCase: '例如在客户提出预算顾虑时，快速查找“通货膨胀”相关的内部资料与解释角度。',
      steps: ['输入示例词“通货膨胀”', '选择本地检索或自动检索', '阅读匹配片段、来源和匹配度，再按需打开原文'],
      result: '返回可追溯来源的知识片段，为销售解释和应对预算顾虑提供参考。',
      kind: 'search',
      visual: { frames: [shot('knowledge-search', '48%', '64%'), shot('knowledge-search', '29%', '43%'), null] },
      sample: {
        windowTitle: '知识库 · 搜索',
        sectionLabel: '检索结果',
        query: '通货膨胀',
        rows: [
          { primary: '通货膨胀环境下的家庭教育预算沟通', secondary: '来源：宏观经济与教育消费资料.pdf', badge: '92%' },
          { primary: '通货膨胀下：从价格解释转向长期学习价值', secondary: '来源：销售案例库', badge: '87%' },
        ],
        result: '找到 2 条内部资料，均显示来源和匹配度。',
      },
    },
  ],
  history: [
    {
      id: 'filter-history',
      title: '筛选历史练习',
      useCase: '历史集合保存过去的对练，可按时间和场景快速定位需要复盘的一次。',
      steps: ['选择日期范围', '选择练习类型', '查看筛选后的练习记录'],
      result: '列表只保留符合条件的练习。',
      kind: 'search',
      visual: { frames: [shot('history-list', '18%', '26%'), shot('history-list', '7%', '26%'), shot('history-list', '48%', '61%')] },
      sample: {
        windowTitle: '历史 · 练习记录',
        sectionLabel: '近 30 天',
        query: '价格异议',
        rows: [
          { primary: '高三数学价格异议', secondary: '2026-11-25 · 18 分钟', badge: '82 分' },
          { primary: '初二数学价格异议', secondary: '2026-11-21 · 15 分钟', badge: '76 分' },
        ],
        result: '找到 2 条价格异议练习记录。',
      },
    },
    {
      id: 'open-history-report',
      title: '打开历史复盘报告',
      useCase: '从历史练习集合中回看之前的对话，确认哪些销售环节已经改进。',
      steps: ['在目标记录右侧点击“查看”', '在报告中查看评分和能力分项', '查看问题和改进建议；需要时用“查看对话”回顾原话'],
      result: '显示完整对话、评分和改进建议。',
      kind: 'report',
      visual: { frames: [shot('history-list', '96%', '45%'), shot('practice-review-score', '50%', '39%'), shot('practice-review-details', '48%', '34%')] },
      sample: {
        windowTitle: '历史 · 复盘报告',
        sectionLabel: '高三数学价格异议',
        metrics: [
          { label: '综合得分', value: '82' },
          { label: '沟通表达', value: '86' },
          { label: '需求挖掘', value: '78' },
          { label: '成交推进', value: '84' },
        ],
        result: '本次改进建议：先确认预算范围，再进入价格拆解。',
      },
    },
  ],
  profile: [
    {
      id: 'ability-radar',
      title: '查看能力雷达与提升方向',
      useCase: '判断当前最强能力和最需要继续练习的销售环节。',
      steps: ['完成对练并生成复盘后打开“画像”', '先看练习次数、有效练习时长、最强项和待提升', '查看六维能力雷达，再对照下方各项等级与说明'],
      result: '根据已完成且有报告的练习查看能力分布；没有有效样本时显示提示。',
      kind: 'report',
      visual: { frames: [shot('profile-overview', '53%', '45%'), shot('profile-overview', '80%', '41%'), shot('profile-radar', '51%', '48%')] },
      sample: {
        windowTitle: '画像 · 能力分析',
        sectionLabel: '六维能力',
        metrics: [
          { label: '沟通表达', value: '88' },
          { label: '需求挖掘', value: '76' },
          { label: '价值呈现', value: '82' },
          { label: '成交推进', value: '84' },
        ],
        result: '当前待提升：需求挖掘。建议继续练习开放式提问。',
      },
    },
    {
      id: 'edit-profile',
      title: '更新个人资料',
      useCase: '更新画像页显示的姓名和个人简介。',
      steps: ['在画像页右上角点击“编辑资料”', '修改姓名和个人简介', '点击“保存”并确认页面信息更新'],
      result: '姓名和个人简介保存到账号资料。',
      kind: 'form',
      visual: { frames: [
        shot('profile-edit-button', '51%', '51%'),
        shot('profile-edit-form', '49%', '38%'),
        shot('profile-edit-form', '90%', '85%'),
      ] },
      sample: {
        windowTitle: '画像 · 编辑资料',
        sectionLabel: '个人资料',
        fields: [
          { label: '姓名', value: '王老师' },
          { label: '个人简介', value: '专注家长沟通与课程规划' },
        ],
        result: '个人资料已保存。',
      },
    },
    {
      id: 'ability-score-explained',
      title: '看懂系统换算的 1-10 级评分',
      useCase: '想知道分数怎么来的，以及为什么某次练习没有计入。',
      steps: ['查看六维雷达图的报告平均分', '阅读“自我评估”：各项等级由系统从雷达图得分换算，无需手动填写', '展开阅读每项说明和卡片底部的统计口径提示'],
      result: '能力分只统计“已完成且有报告”的练习，次数和时长统计全部练习；样本少于 3 场时标注仅供参考。',
      kind: 'report',
      visual: { frames: [shot('profile-radar', '50%', '46%'), shot('profile-score-explained', '55%', '48%'), shot('profile-score-explained', '46%', '83%')] },
      sample: {
        windowTitle: '画像 · 能力评分',
        sectionLabel: '自我评估',
        metrics: [
          { label: '需求挖掘', value: '7 分' },
          { label: '异议处理', value: '5 分' },
          { label: '样本场次', value: '4 场' },
        ],
        result: '“异议处理”偏低：本次没有回应家长的价格顾虑。',
      },
    },
  ],
  settings: [
    {
      id: 'notification-settings',
      title: '设置通知偏好',
      useCase: '选择只接收重要通知，避免被无关提醒打断。',
      steps: ['打开通知设置', '关闭不需要的提醒', '保存设置'],
      result: '通知中心只显示你选择接收的内容。',
      kind: 'settings',
      visual: { frames: [shot('settings-notifications', '9%', '31%'), shot('settings-notifications', '95%', '52%'), shot('settings-notifications', '91%', '88%')] },
      sample: {
        windowTitle: '设置 · 通知偏好',
        sectionLabel: '通知',
        toggles: [
          { label: '练习完成提醒', on: true },
          { label: '每日行业简报', on: true },
          { label: '周报邮件', on: false },
        ],
        result: '通知偏好已保存。',
      },
    },
    {
      id: 'ai-behavior-settings',
      title: '调整 AI 客户行为',
      useCase: '根据训练需要设置 AI 回复速度、人格风格和提示级别。',
      steps: ['打开设置中的“AI 行为”', '选择 AI 响应速度、人格风格与提示级别', '按需切换“自动阶段总结”，然后保存设置'],
      result: '后续对练按保存的偏好运行。',
      kind: 'settings',
      visual: { frames: [shot('settings-ai-behavior', '9%', '47%'), shot('settings-ai-behavior', '49%', '45%'), shot('settings-ai-behavior', '91%', '79%')] },
      sample: { windowTitle: '设置 · AI 行为' },
    },
    {
      id: 'theme-settings',
      title: '切换外观主题',
      useCase: '根据工作环境切换浅色、深色或跟随系统。',
      steps: ['打开外观设置', '选择主题', '确认页面变化'],
      result: '主题立即应用并在下次登录保留。',
      kind: 'settings',
      visual: { frames: [shot('settings-appearance', '7%', '43%'), shot('settings-appearance', '35%', '23%'), shot('settings-appearance', '19%', '23%')] },
      sample: {
        windowTitle: '设置 · 外观',
        sectionLabel: '主题模式',
        toggles: [
          { label: '浅色模式', on: true },
          { label: '深色模式', on: false },
          { label: '跟随系统', on: false },
        ],
        result: '已切换为浅色模式。',
      },
    },
  ],
}
