export type GuideDemoKind = 'search' | 'table' | 'bubble' | 'form' | 'report' | 'settings'

export interface GuideDemoRow {
  primary: string
  secondary: string
  badge?: string
}

export interface GuideDemoVisualFrame {
  src?: string
  cursor: { left: string; top: string; click?: boolean }
  crop?: 'top' | 'bottom'
  destination?: 'review' | 'materials-found' | 'customer-confirmed' | 'customer-search-results'
}

export interface GuideDemoVisual {
  frames: GuideDemoVisualFrame[]
}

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
      visual: {
        frames: [
          { src: '/guide/dashboard-recent-activity.png', cursor: { left: '48%', top: '23%', click: true } },
          { destination: 'review', cursor: { left: '88%', top: '10%' } },
        ],
      },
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
          { src: '/guide/practice-introduction.png', cursor: { left: '6%', top: '91%' } },
        ],
      },
      sample: {
        windowTitle: '对练 · 选择训练模块',
        sectionLabel: '完整销售对练',
        fields: [
          { label: '客户姓名', value: '孙经理' },
          { label: '当前进度', value: '已了解课程，犹豫价格' },
          { label: '本次目标', value: '推进试听并确认下一步' },
        ],
        result: '已进入该训练模块的准备页。',
      },
    },
    {
      id: 'prepare-practice',
      title: '整理客户情景并补全必填信息',
      useCase: '用一段初步介绍让系统理解推销对象、背景和本次要达成的目标。',
      prerequisite: '已在训练模块卡中点击“开始准备”。',
      steps: ['填写“初步介绍”，再点击“整理信息”', '核对系统整理后的对象信息，补齐标有“必填”的字段'],
      result: '系统获得完整的客户身份、需求和练习目标，可继续生成销售资料。',
      kind: 'form',
      visual: {
        frames: [
          { src: '/guide/practice-introduction.png', cursor: { left: '6%', top: '91%', click: true } },
          { src: '/guide/practice-required-fields.png', cursor: { left: '50%', top: '55%' } },
        ],
      },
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
      title: '查看销售资料、参考话术后开始对练',
      useCase: '在进入对练前，先查看系统生成的销售资料，再决定是否采用推荐的沟通切入点。',
      prerequisite: '客户情景和必填信息已整理完成。',
      steps: ['点击“展示资料”，展开本次情景的背景和销售资料', '点击“展示 PDF”，查看资料预览；如需留存，再点击“下载 PDF”', '阅读“这个场景，可以怎么聊”气泡：它提供可参考的提问角度，不会自动替你发送', '确认准备完成后，点击“直接进入对练”'],
      result: '进入实时对练，AI 客户会以已填写的情景和资料为背景开始回应。',
      kind: 'bubble',
      visual: {
        frames: [
          { src: '/guide/practice-show-materials.png', cursor: { left: '50%', top: '50%', click: true } },
          { destination: 'materials-found', cursor: { left: '50%', top: '82%', click: true } },
          { src: '/guide/practice-pdf-preview.png', cursor: { left: '50%', top: '26%' } },
          { src: '/guide/practice-talking-points.png', cursor: { left: '50%', top: '85%', click: true }, crop: 'bottom' },
          { src: '/guide/practice-chat-page.png', cursor: { left: '50%', top: '82%' } },
        ],
      },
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
      steps: ['点击“生成阶段总结”', '查看本阶段得分和“做得好 / 需改进 / 建议”，再按需要继续对练或查看完整报告'],
      result: '生成总分、能力分项和改进建议。',
      kind: 'report',
      visual: {
        frames: [
          { src: '/guide/practice-end.png', cursor: { left: '63%', top: '50%', click: true } },
          { src: '/guide/practice-summary.png', cursor: { left: '50%', top: '44%' } },
        ],
      },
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
  ],
  customers: [
    {
      id: 'import-table',
      title: '导入并确认客户表格',
      useCase: '把 Excel 客户名单导入系统，并处理 AI 不确定的黄色单元格。',
      steps: ['点击“上传表格”', '等待识别完成', '确认黄色单元格内容'],
      result: '表格可以正常搜索和编辑，黄色状态消失。',
      kind: 'table',
      visual: {
        frames: [
          { src: '/guide/customer-toolbar.png', cursor: { left: '92%', top: '37%', click: true } },
          { src: '/guide/customer-table.png', cursor: { left: '56%', top: '50%' } },
          { src: '/guide/customer-pending.png', cursor: { left: '82%', top: '82%', click: true } },
          { destination: 'customer-confirmed', cursor: { left: '86%', top: '12%' } },
        ],
      },
      sample: {
        windowTitle: '客户管理 · 导入表格',
        sectionLabel: '华东区客户到访记录（手填）',
        rows: [
          { primary: '张先生', secondary: '13800138000', badge: '预算待确认' },
          { primary: '李女士', secondary: '13912345678', badge: '已确认' },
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
      visual: {
        frames: [
          { src: '/guide/customer-search-empty.png', cursor: { left: '42%', top: '78%' } },
          { src: '/guide/customer-search-filled.png', cursor: { left: '93%', top: '75%', click: true } },
          { destination: 'customer-search-results', cursor: { left: '46%', top: '47%' } },
        ],
      },
      sample: {
        windowTitle: '客户管理 · 搜索客户',
        sectionLabel: '华东区客户到访记录（手填）',
        query: '孙经理',
        rows: [
          { primary: '张先生', secondary: '13800138000', badge: 'A' },
          { primary: '孙经理', secondary: '13700022222', badge: 'A' },
          { primary: '周女士', secondary: '13600014567', badge: 'B' },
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
      visual: {
        frames: [
          { src: '/guide/customer-follow-up.png', cursor: { left: '31%', top: '88%', click: true } },
          { src: '/guide/follow-up-form.png', cursor: { left: '52%', top: '49%' } },
          { src: '/guide/follow-up-start.png', cursor: { left: '50%', top: '53%', click: true } },
          { src: '/guide/practice-chat-page.png', cursor: { left: '50%', top: '82%' } },
        ],
      },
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
  ],
  spin: [
    {
      id: 'research-customer',
      title: '调查客户背景',
      useCase: '进入 SPIN 准备时，先确认客户所在机构和当前业务背景。',
      steps: ['填写客户和组织信息', '点击“调查背景”', '检查来源和摘要'],
      result: '获得可引用的客户背景和业务线索。',
      kind: 'form',
      sample: {
        windowTitle: 'SPIN准备 · 客户调查',
        sectionLabel: '背景调查',
        fields: [
          { label: '客户', value: '孙经理' },
          { label: '机构', value: '华东区某教育机构' },
          { label: '关注问题', value: '续费率和班型升级' },
        ],
        result: '已找到 3 条背景线索，其中 2 条可查看来源。',
      },
    },
    {
      id: 'generate-spin',
      title: '生成针对性 SPIN 问题',
      useCase: '把调查结果转成能在下一次沟通中使用的问题清单。',
      steps: ['确认客户痛点', '点击“生成SPIN问题”', '查看问题所属阶段'],
      result: '生成情境、难点、暗示和需求效益问题。',
      kind: 'report',
      sample: {
        windowTitle: 'SPIN准备 · 问题生成',
        sectionLabel: 'SPIN问题清单',
        metrics: [
          { label: '情境问题', value: '3' },
          { label: '难点问题', value: '4' },
          { label: '暗示问题', value: '3' },
          { label: '需求效益问题', value: '2' },
        ],
        result: '已生成问题，可带着问题进入对练。',
      },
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
      steps: ['打开简报订阅，确认已订阅的信息来源与关注方向', '选择接收时间和重点主题', '保存订阅设置'],
      result: '每天按设定时间收到简报提醒。',
      kind: 'settings',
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
  ],
  knowledge: [
    {
      id: 'upload-knowledge',
      title: '上传销售资料',
      useCase: '把团队话术、产品资料或案例 PDF 放入知识库。',
      steps: ['选择 PDF 或文档', '等待入库处理', '检查分段和处理结果'],
      result: '文档可被知识库搜索引用。',
      kind: 'table',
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
      steps: ['选择日期范围', '选择练习类型或关键词', '查看筛选后的练习集合'],
      result: '列表只保留符合条件的练习。',
      kind: 'search',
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
      steps: ['点击一条历史记录', '打开复盘报告', '查看问题和改进建议'],
      result: '显示完整对话、评分和改进建议。',
      kind: 'report',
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
      steps: ['打开画像', '查看六维能力雷达', '定位待提升项'],
      result: '得到当前能力分布和推荐训练方向。',
      kind: 'report',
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
      useCase: '修改姓名、职位或个人简介，让报告更符合自己的身份。',
      steps: ['点击“编辑资料”', '修改字段', '点击保存'],
      result: '页面和后续报告使用更新后的资料。',
      kind: 'form',
      sample: {
        windowTitle: '画像 · 编辑资料',
        sectionLabel: '个人资料',
        fields: [
          { label: '姓名', value: '王老师' },
          { label: '职位', value: '课程顾问' },
          { label: '简介', value: '专注 K12 家长沟通与课程规划' },
        ],
        result: '个人资料已保存。',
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
      id: 'theme-settings',
      title: '切换外观主题',
      useCase: '根据工作环境切换浅色、深色或跟随系统。',
      steps: ['打开外观设置', '选择主题', '确认页面变化'],
      result: '主题立即应用并在下次登录保留。',
      kind: 'settings',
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
