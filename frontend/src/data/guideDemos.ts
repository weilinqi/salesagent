export type GuideDemoKind = 'search' | 'table' | 'bubble' | 'form' | 'report' | 'settings'

export interface GuideDemoRow {
  primary: string
  secondary: string
  badge?: string
}

// Coordinates are pixels in the original screenshot, independent of display size.
export type GuideRect = [x: number, y: number, width: number, height: number]

export interface GuideDemoVisualFrame {
  src: string
  region?: GuideRect
  highlight?: GuideRect
}

export interface GuideDemoVisual {
  frames: Array<GuideDemoVisualFrame | null>
}

const shot = (name: string, options: Omit<GuideDemoVisualFrame, 'src'> = {}): GuideDemoVisualFrame => ({
  src: `/guide/${name}.png`, ...options,
})

export interface GuideDemoTask {
  id: string
  title: string
  useCase: string
  prerequisite?: string
  question?: string
  answer?: string
  targets?: string[]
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

const locateHeader = shot('customer-locate-header', { highlight: [270, 45, 94, 49] })

function customerTask({ shots, ...task }: Omit<GuideDemoTask, 'sample' | 'visual'> & { shots: (string | GuideDemoVisualFrame)[] }): GuideDemoTask {
  return {
    ...task,
    sample: { windowTitle: task.title },
    visual: { frames: shots.map(item => typeof item === 'string' ? shot(`customers/${item}`) : item) },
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
      visual: { frames: [
        shot('dashboard-recent-activity', { region: [0, 0, 1077, 245], highlight: [32, 94, 989, 123] }),
      ] },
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
      visual: { frames: [
        shot('dashboard-weekly-progress', { region: [0, 165, 1116, 459] }),
        shot('dashboard-weekly-progress', { region: [45, 382, 1038, 75] }),
        null,
      ] },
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
      steps: ['选择要练习的模式，点击卡片里的“开始准备”。图中以“完整销售对练”为例。'],
      result: '进入该训练模块的准备页，开始填写本次客户情景。',
      kind: 'form',
      visual: { frames: [
        shot('practice-module-select', { region: [0, 0, 690, 299], highlight: [46, 211, 142, 56] }),
      ] },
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
        shot('practice-preparation-entry', { region: [848, 0, 833, 174] }),
        shot('practice-spin-before', { region: [420, 111, 1195, 567] }),
        shot('practice-spin-questions-redacted', { region: [0, 0, 1971, 658] }),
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
        shot('practice-public-research', { region: [0, 0, 1809, 401] }),
        shot('practice-talking-points', { region: [0, 0, 1287, 227] }),
        shot('practice-pdf-controls'),
        shot('practice-talking-points', { region: [0, 225, 1287, 161], highlight: [13, 300, 1261, 72] }),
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
      visual: { frames: [
        null,
        shot('practice-live-tip', { region: [0, 0, 589, 294] }),
        shot('practice-live-tip', { region: [0, 77, 589, 218] }),
      ] },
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
      steps: ['点击“结束对练并查看复盘”', '看完阶段总结，点击右下角的“查看完整报告”。', '查看综合评价与 SPIN 四维评分', '阅读做得好、需改进和下次练习重点'],
      result: '生成总分、能力分项和改进建议。',
      kind: 'report',
      visual: { frames: [
        shot('practice-end-controls', { highlight: [55, 44, 258, 69] }),
        shot('practice-phase-summary', { region: [540, 568, 484, 179], highlight: [770, 657, 215, 83] }),
        shot('practice-review-score', { region: [0, 0, 1549, 986] }),
        shot('practice-review-details', { region: [0, 0, 1462, 571] }),
      ] },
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
      steps: ['填写学校、机构或课程后，等待准备页自动检索公开资料', '在左侧输入关键词，例如“退费规则”，再点击右侧的“搜索知识库”。', '查看检索结果的来源和日期，区分内部知识与外部网络'],
      result: '资料带来源展示：内部知识标注“知识库 · 内部”，网络补充标注“外部网络 · 仅供参考”。',
      kind: 'search',
      visual: { frames: [
        shot('practice-research-loading', { region: [0, 0, 1203, 310] }),
        shot('practice-knowledge-search-controls', { region: [10, 116, 850, 99], highlight: [656, 133, 182, 63] }),
        shot('practice-public-research', { region: [0, 195, 1809, 227] }),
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
      visual: { frames: [
        shot('practice-live-tip', { region: [0, 288, 589, 570] }),
        shot('practice-live-tip', { region: [0, 288, 589, 570] }),
        shot('practice-question-checklist', { region: [0, 236, 592, 410] }),
        shot('practice-unknown-customer', { region: [0, 0, 562, 340] }),
        shot('practice-known-customer', { region: [0, 0, 588, 457] }),
      ] },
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
      steps: ['在对话底部查看本次用时', '离开前点击计时器右侧的“暂停”，按钮会变为“继续”。', '回来后点击“▶ 继续”；退出再进入仍会接着累计'],
      result: '暂停期间不计时，画像页的练习时长按实际练习时间累计。',
      kind: 'report',
      visual: { frames: [
        shot('practice-timer-controls'),
        null,
        shot('practice-timer-controls', { highlight: [248, 41, 109, 40] }),
      ] },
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
    customerTask({
      id: 'import-table', title: '导入 Excel 客户名单', kind: 'table',
      useCase: '第一次使用，或需要同步新版名单。',
      steps: [
        '点击右上角的“上传表格”，选择 .xlsx、.xlsm 或 .csv 文件。',
        '等导入完成，在“已导入表格”里点选要查看的工作表，核对记录数。',
        '检查表头和前几行。遇到黄色内容，横向滚到最右侧，点“定位”逐项核对。',
      ],
      shots: ['upload', shot('customer-imported-tables'), locateHeader],
      targets: ['upload', 'tables', 'locate'],
      result: '选中的工作表会显示在下方，点击单元格就能编辑。',
      question: '重新上传同名文件，会覆盖我改过的内容吗？',
      answer: '系统会尝试匹配原表，追加新记录并补齐空格。导入后请核对新增数量和表头。没有黄色内容时无需定位。',
    }),
    customerTask({
      id: 'add-customer', title: '新增一位客户', kind: 'table',
      useCase: '在现有名单末尾加一行，填写联系人和电话。',
      steps: [
        '选好工作表，点击“新增列”左边的“新增行”。点击一次就会创建一条空白记录。',
        '页面会清除筛选，跳到末页。直接在新行第一格输入内容，按 Tab 键移到下一格。',
        '想修改已有资料，点击对应单元格即可。离开单元格或按 Ctrl + 回车保存。',
      ],
      shots: ['row', 'new-row', 'edit'],
      targets: ['row', 'new-cell', 'grid'],
      result: '记录总数增加一条。保存后可以按姓名搜索，核对刚录入的客户。',
      question: '为什么添加后之前的搜索结果消失了？',
      answer: '新行还没有姓名，可能不符合原来的条件。系统会先恢复全部记录，再定位到新行，原记录仍保留。',
    }),
    customerTask({
      id: 'search-customer', title: '搜索客户和筛选空值', kind: 'search',
      useCase: '按姓名、手机号、备注查整张表，或找出资料不全的客户。',
      steps: [
        '保留“全部列”和“包含”，在搜索框输入姓名或电话。输入“王女士 上海”可查找同时含有这两个词的记录。',
        '点击“搜索”或按回车。系统会检查当前工作表的所有页。',
        '看搜索框下的匹配数量。点“清除”恢复全部记录。',
        '需要检查漏填的信息？先选“手机号”列，再把匹配方式改为“为空”。也可以选“不为空”或“重复值”。',
      ],
      shots: ['query', 'submit', 'found', 'empty'],
      targets: ['query', 'submit', 'clear', 'filters'],
      result: '列表只显示命中的行，原表行号保留。选择空值或重复值后自动筛选。',
      question: '为什么搜索不到客户？',
      answer: '先确认选对了工作表。点击“清除”，改用“全部列”和“包含”，只输入姓名的一部分或手机尾号再试。',
    }),
    customerTask({
      id: 'find-duplicates', title: '查找重复手机号', kind: 'search',
      useCase: '把相同号码排在一起，核对是否重复录入。',
      steps: [
        '点击表格上方紫色的“整理重复字段”。扫描会检查整张表。',
        '点击“手机号”旁的统计。例如“1 组 / 2 条”表示一个号码出现在两条记录中。',
        '对照联系人和备注，核实是否为同一人。点击“清除”返回全部记录。',
        '也可以直接在表格上方选“手机号”列，再选择“重复值”，随时重新查重。',
      ],
      shots: ['organizer', 'duplicates', 'duplicates-result', 'filter'],
      targets: ['organizer', 'duplicates', 'clear', 'filters'],
      result: '相同的非空值排在一起。查重不会合并或删除任何客户。',
      question: '为什么看不到手机号这一项？',
      answer: '面板仅显示存在重复值的列。先检查列名，也可在表格上方选择电话列，将匹配方式改成“重复值”。',
    }),
    customerTask({
      id: 'organize-fields', title: '把备注里的预算提取成列', kind: 'table',
      useCase: '把多行中重复出现的字段单独列出来，方便筛选。',
      steps: [
        '例如两条备注分别写着“预算：5000”和“预算：8000”。点击“整理重复字段”。',
        '在提取区域勾选“预算”。先看将填入几格、跳过几格，确认目标列正确。',
        '点击“将选中字段归列”。只有勾选的字段会按本次选择处理。',
        '向右滚动核对“预算”列。示例中分别填入 5000 和 8000，两条原备注仍保留。',
      ],
      shots: ['organizer', 'pick', 'apply', 'budget'],
      targets: ['organizer', 'pick', 'apply', 'organized'],
      result: '已有同名列时补空格，否则新增一列。已有内容和原备注保留。',
      question: '为什么没有需要补入的字段？',
      answer: '手动整理至少需要两行写有同一个字段，例如“预算：金额”。已自动归列、没有空格可补或存在多个同名目标列时，不会重复添加。',
    }),
    customerTask({
      id: 'add-column', title: '新增列或修改列名', kind: 'table',
      useCase: '给所有客户加一个“跟进人”字段，或修改现有表头。',
      steps: [
        '在表格上方点击“新增列”，输入列名，例如“跟进人”，点击确定。',
        '向表格右侧滚动，找到新增的“跟进人”列，按行填写内容。',
        '如果只想改名，直接点击原来的列名，例如“城市”，输入新名称并确定。',
      ],
      shots: ['column', 'new-column', 'rename'],
      targets: ['column', 'last-column', 'headers'],
      result: '新列可以逐行填写。修改列名会保留该列已有的内容。',
      question: '新增行和新增列有什么区别？', answer: '多一位客户用“新增行”，多一项要记录的信息用“新增列”。',
    }),
    customerTask({
      id: 'locate-pending-content', title: '核对黄色待确认内容', kind: 'table',
      useCase: '集中检查号码、日期等可能有误的信息。',
      steps: [
        '向右滚动到“待确认内容”表头，点击“定位”。仅有待确认项时才会显示这个按钮。',
        '按原序号核对内容。确认无误后点对应的“确认”。示例里的电话还写着“待补充”，应先回原表补齐。',
        '点击“返回原表”，找到原序号并修改有误的单元格。核实后再确认。',
      ],
      shots: [locateHeader, 'confirm', 'return'],
      targets: ['locate', 'pending', 'return'],
      result: '已确认的项目会从待确认列表移除，原表客户记录仍然保留。',
      question: '可以直接批量确认吗？', answer: '批量确认会处理整张表的所有待确认项，不会自动修正错误。建议逐项核实后再使用。',
    }),
    customerTask({
      id: 'start-follow-up', title: '从客户记录开始回访对练', kind: 'form',
      useCase: '带着已有的客户资料，练习下一次沟通。',
      steps: [
        '找到目标客户，点击该行最左侧的“回访”。',
        '核对带入的资料，补齐客户姓名、拟推荐课程或服务和本次回访目标，例如“确认本周试听时间”。',
        '点击页面下方的“开始回访对练”，与模拟客户练习沟通。',
      ],
      shots: ['follow', 'goal', 'start'],
      result: '系统进入模拟回访，不会拨打真实客户的电话。',
      question: '为什么按钮显示“请先补充必填信息”？', answer: '回到客户信息区，逐一检查标有“必填”的项目，补齐后再开始。',
    }),
    customerTask({
      id: 'follow-up-archive', title: '查找回访建议和纪要', kind: 'search',
      useCase: '跨表查找客户，查看回访前的建议或回访后的 PDF 纪要。',
      steps: [
        '点击页面右上角的“回访档案”。',
        '核对“来源表格”。想跨表搜索时选择“全部表格”。',
        '输入姓名、电话、等级或学科，按需设置回访状态和日期，再点击“搜索”。',
        '在客户右侧点击“查看回访纪要 PDF”或“查看回访建议 PDF”。需要留存时，在预览窗口点“下载”。',
      ],
      shots: ['archive', 'archive-table', 'archive-name', shot('followup-archive-status-actions')],
      targets: ['archive', 'source', 'archive-search', 'archive-pdf'],
      result: '有已完成回访的客户可以查看纪要，尚未回访的客户可以查看建议。',
      question: '找不到某位客户的档案怎么办？', answer: '检查来源表格，选择“全部客户”，清空日期范围后再搜索。',
    }),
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
      result: '每天北京时间 8:30 更新订阅，错过后当天打开可补发。点“立即刷新”可手动更新。',
      kind: 'settings',
      visual: { frames: [
        shot('brief-subscribe-form', { region: [0, 138, 990, 530], highlight: [296, 165, 182, 88] }),
        shot('brief-subscribe-form', { region: [40, 889, 966, 232] }),
        shot('brief-subscribe-saved', { highlight: [27, 20, 200, 77] }),
      ] },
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
      visual: { frames: [
        shot('brief-once-form', { region: [0, 0, 605, 216], highlight: [29, 17, 358, 75] }),
        shot('brief-once-form', { region: [0, 82, 2010, 134] }),
        shot('brief-once-form', { region: [1644, 54, 556, 162], highlight: [2025, 101, 136, 80] }),
      ] },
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
      visual: { frames: [
        shot('knowledge-documents', { region: [0, 0, 845, 448], highlight: [408, 311, 143, 62] }),
        shot('knowledge-documents', { region: [1670, 285, 530, 135], highlight: [2008, 309, 151, 70] }),
        shot('knowledge-documents', { region: [786, 157, 625, 166], highlight: [1018, 192, 168, 86] }),
      ] },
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
      visual: { frames: [
        shot('knowledge-search', { region: [31, 263, 1122, 256] }),
        shot('knowledge-search', { region: [39, 275, 710, 240], highlight: [220, 350, 386, 75] }),
        null,
      ] },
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
      visual: { frames: [
        shot('history-list', { region: [0, 245, 623, 132], highlight: [234, 274, 209, 68] }),
        shot('history-list', { region: [0, 245, 623, 132], highlight: [25, 274, 202, 68] }),
        shot('history-list', { region: [0, 353, 2269, 546] }),
      ] },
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
      visual: { frames: [
        shot('history-list', { region: [1791, 367, 478, 185], highlight: [2120, 419, 100, 65] }),
        shot('practice-review-score', { region: [0, 0, 1549, 986] }),
        shot('practice-review-details', { region: [0, 0, 1462, 571] }),
      ] },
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
      visual: { frames: [
        shot('profile-overview'),
        shot('profile-overview'),
        shot('profile-radar'),
      ] },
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
        shot('profile-edit-button', { highlight: [39, 20, 139, 77] }),
        shot('profile-edit-form', { region: [0, 0, 826, 461] }),
        shot('profile-edit-form', { region: [475, 451, 351, 147], highlight: [719, 497, 78, 79] }),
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
      visual: { frames: [
        shot('profile-radar'),
        shot('profile-score-explained', { region: [0, 0, 851, 430] }),
        shot('profile-score-explained', { region: [0, 422, 856, 314] }),
      ] },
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
      visual: { frames: [
        shot('settings-notifications', { region: [0, 162, 566, 352], highlight: [59, 302, 92, 106] }),
        shot('settings-notifications', { region: [0, 269, 1765, 444] }),
        shot('settings-notifications', { region: [1300, 698, 465, 185], highlight: [1505, 761, 216, 77] }),
      ] },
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
      visual: { frames: [
        shot('settings-ai-behavior', { region: [0, 198, 555, 360], highlight: [34, 434, 93, 108] }),
        shot('settings-ai-behavior', { region: [196, 230, 920, 489] }),
        shot('settings-ai-behavior', { region: [1295, 690, 452, 277], highlight: [1481, 863, 216, 78] }),
      ] },
      sample: { windowTitle: '设置 · AI 行为' },
    },
    {
      id: 'theme-settings',
      title: '切换外观主题',
      useCase: '根据工作环境切换浅色、深色或跟随系统。',
      steps: ['打开外观设置', '选择主题', '确认页面变化'],
      result: '主题立即应用并在下次登录保留。',
      kind: 'settings',
      visual: { frames: [
        shot('settings-appearance', { region: [0, 208, 196, 272], highlight: [15, 372, 93, 70] }),
        shot('settings-appearance', { region: [169, 45, 952, 219] }),
        shot('settings-appearance', { region: [169, 45, 952, 219] }),
      ] },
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
