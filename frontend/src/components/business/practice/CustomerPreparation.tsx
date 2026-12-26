import { useEffect, useRef, useState } from 'react'
import axios from 'axios'
import practiceApi, { type PreparedTopic } from '../../../api/practice'
import knowledgeApi, { type SearchResult, type WebSearchResult } from '../../../api/knowledge'
import SalesSuggestions from './SalesSuggestions'
import { MethodCard } from './MethodPractice'
import type { Method } from '../../../api/methods'
import PreparationPdf from './PreparationPdf'

export type PreparationProfile = Record<'industry' | 'scale' | 'product' | 'target' | 'organization' | 'needs' | 'preferences' | 'goal' |
  'price_brand_a' | 'price_brand_b' | 'price_brand_c' | 'price_comparison_aspect' | 'price_concern' |
  'student_name' | 'grade' | 'subject' | 'enrolled_course' | 'enrollment_intent' | 'last_contact' | 'next_step' |
  'customer_name' | 'school' | 'history_summary' | 'current_progress' | 'follow_up_expectation' | 'extras', string>
type Field = [keyof PreparationProfile, string, string]
const priceFields: Field[] = [
  ['price_brand_a', '我方机构', '必填'], ['price_brand_b', '对比机构', '必填'],
  ['price_brand_c', '其他对比机构', '可选'], ['price_comparison_aspect', '价格比较方面', '必填'],
  ['price_concern', '具体价格顾虑', '必填'],
]
const commonFields: Field[] = [
  ['customer_name', '客户姓名', '必填'],
  ['school', '学校', '可选'],
  ['grade', '学段／年级', '可选'],
]
const standardFields: Field[] = [
  ...commonFields,
  ['needs', '学习情况与需求', '可选'],
  ['product', '拟推荐课程或服务', '必填'],
  ['goal', '本次沟通目标', '必填'],
]
const followUpFields: Field[] = [
  ...commonFields,
  ['history_summary', '历史沟通摘要', '可选'],
  ['current_progress', '当前进度', '可选'],
  ['product', '拟推荐课程或服务', '必填'],
  ['follow_up_expectation', '本次回访目标', '必填'],
]
const priceObjectionFields: Field[] = [
  ...commonFields,
  ['product', '拟推荐课程或服务', '必填'],
  ...priceFields,
  ['goal', '本次沟通目标', '必填'],
]
const fieldPlaceholders: Partial<Record<keyof PreparationProfile, string>> = {
  customer_name: '例如：张三',
  school: '例如：上海大学附属宝山外国语学校',
  grade: '例如：小学四年级，仅填写已知信息',
  subject: '例如：数学',
  needs: '可写所在区域和学习情况，例如住在美兰湖附近，英语阅读容易失分',
  history_summary: '记录之前的沟通内容、顾虑和反馈',
  current_progress: '例如：家长正在考虑，约定本周确认试听',
  product: '例如：数学，或五年级数学一对一',
  goal: '例如：争取约一次试听',
  follow_up_expectation: '例如：确认本周试听时间',
  price_brand_a: '我方机构名称',
  price_brand_b: '主要对比机构名称',
  price_brand_c: '其他对比机构名称（可留空）',
  price_comparison_aspect: '例如：单课时价格、课程总价或年费',
  price_concern: '例如：家长认为单课时价格高于预算',
}
const empty: PreparationProfile = {
  industry: '教育培训', scale: '', product: '', target: '', organization: '', needs: '', preferences: '', goal: '',
  student_name: '', grade: '', subject: '', enrolled_course: '', enrollment_intent: '', last_contact: '', next_step: '',
  price_brand_a: '', price_brand_b: '', price_brand_c: '', price_comparison_aspect: '', price_concern: '',
  customer_name: '', school: '', history_summary: '', current_progress: '', follow_up_expectation: '', extras: '',
}

const subjects = ['数学', '英语', '语文', '物理', '化学', '生物', '历史', '地理', '政治', '科学']
const subjectFromProduct = (product: string) => subjects.filter(subject => product.includes(subject)).join('、')
const courseFromSubject = (value: string) => {
  const trimmed = value.trim()
  return trimmed && /^(?:(?:小学|初中|高中)?(?:[一二三四五六七八九十\d]+年级)?\s*)?(?:数学|英语|语文|物理|化学|生物|历史|地理|政治|科学)(?:[、,，/和及](?:数学|英语|语文|物理|化学|生物|历史|地理|政治|科学))*$/.test(trimmed)
    ? `${trimmed}课程` : value
}

function contactDetails(contact: string) {
  const father = /爸爸|父亲|爸$|\b(?:dad|father)\b/i.test(contact)
  const mother = /妈妈|母亲|妈$|\b(?:mom|mum|mother)\b/i.test(contact)
  const target = father === mother ? '学生家长' : father ? '学生爸爸' : '学生妈妈'
  const name = contact.trim().match(/^([\u3400-\u9fff]{2,4}?|[A-Za-z]+(?:[ -][A-Za-z]+){0,2}?)(?:的|['’]s)?\s*(?:爸爸|妈妈|父亲|母亲|家长|爸|妈|\b(?:dad|father|mom|mum|mother|parent))$/i)?.[1]
    || contact.trim().match(/^(?:dad|father|mom|mum|mother|parent)\s+of\s+([A-Za-z]+(?:[ -][A-Za-z]+){0,2}|[\u3400-\u9fff]{2,4})$/i)?.[1] || ''
  const ambiguous = (father && mother) || /孩子|学生|学员|同学|家长|爸爸|妈妈|先生|女士|年级|家里|我是|某某|未知|[一二三四五六七八九]班/.test(name)
  return { target, student_name: ambiguous ? '' : name }
}

function formatStoredGrade(grade: string) {
  const parts = grade.split(/[；;]/).map(part => part.trim()).filter(Boolean)
  const stage = parts.find(part => /^(小学|初中|高中|幼儿园)$/.test(part))
  const joined = parts.length === 2 && stage ? stage + parts.find(part => part !== stage) : grade
  const combined = joined.match(/^(小学|初中|高中|幼儿园)\s*(1[0-2]|[1-9]|十一|十二|[一二三四五六七八九十])\s*(?:年级)?$/)
  if (!combined) return grade
  const numerals = ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十', '十一', '十二']
  return combined[1] + (numerals[Number(combined[2]) - 1] || combined[2]) + '年级'
}

export function restoreProfile(saved?: Partial<PreparationProfile>): PreparationProfile {
  const profile = { ...empty }
  for (const key of Object.keys(empty) as (keyof PreparationProfile)[]) {
    if (typeof saved?.[key] === 'string') profile[key] = saved[key]!.trim()
  }
  profile.industry ||= '教育培训'
  if (/^(暂无|尚无|没有|无|暂不).*(报名|续班|意向)/.test(profile.product)) {
    profile.enrollment_intent ||= profile.product
    profile.product = ''
  }
  const inferred = contactDetails(profile.customer_name)
  if (!profile.target || ['家长', '学生家长'].includes(profile.target)) profile.target = inferred.target
  if (!profile.student_name && !['学生', '学生本人'].includes(profile.target)) profile.student_name = inferred.student_name
  profile.grade = formatStoredGrade(profile.grade)
  if (!profile.product && profile.subject) profile.product = courseFromSubject(profile.subject)
  if (profile.product) profile.subject = subjectFromProduct(profile.product) || profile.subject
  return profile
}
const unknownValues = new Set(['', '未知', '不清楚', '不知道', '待补充', '待了解', '太贵', '很贵', '价格高'])
const isKnown = (value: string) => !unknownValues.has(value.trim())
const spinStageStyles: Record<PreparedTopic['stage'], { label: string; badge: string }> = {
  S: { label: '现状', badge: 'bg-[#DDECE9]' },
  P: { label: '问题', badge: 'bg-[#DEEAF0]' },
  I: { label: '影响', badge: 'bg-[#E2EBDD]' },
  N: { label: '价值', badge: 'bg-[#D9E8E6]' },
}
function localSpinTopics(profile: PreparationProfile): PreparedTopic[] {
  const grade = /^(?:[1-9]|1[0-2])$/.test(profile.grade.trim())
    ? ['一','二','三','四','五','六','七','八','九','十','十一','十二'][Number(profile.grade) - 1] + '年级' : profile.grade.trim().slice(0, 16)
  const subject = (profile.subject || profile.product || '学习').replace(/课程$/, '').slice(0, 35)
  const who = /家长|妈妈|爸爸|父亲|母亲/.test(profile.target) ? '孩子' : '你'
  const english = subject.includes('英语')
  return [
    { code: 'local_s', label: '现状', stage: 'S', priority: 'must',
      question: `${grade ? grade + '这学期，' : ''}${who}平时怎么安排${subject}练习？`, why: '了解当前安排' },
    { code: 'local_p', label: '问题', stage: 'P', priority: 'must',
      question: profile.needs.trim() ? `能举个${who}最近遇到这个困难的例子吗？` : english
        ? `最近做英语作业时，${who}在哪一部分最容易卡住，比如听力、阅读还是写作？`
        : `${subject}现在哪个部分最想解决？`, why: '确认主要问题' },
    { code: 'local_i', label: '影响', stage: 'I', priority: 'should',
      question: `碰到这种情况，${who}一般要多花多少时间才能完成作业？`, why: '了解问题的影响' },
    { code: 'local_n', label: '价值', stage: 'N', priority: 'should',
      question: `过一段时间，${who}能独立完成哪一类${subject}任务，就算有明显进步？`, why: '确认期望结果' },
  ]
}
type ResearchSource = { title: string; summary: string; url: string; date?: string; publisher?: string; topic?: string }
type PriceEvidence = { price: string; snippet: string; title: string; url: string; date?: string }
type PriceComparison = { aspect: string; entries: { slot: string; brand: string; evidence: PriceEvidence[] }[]; market_reference: PriceEvidence[]; organized?: string[]; notice: string }
type EducationSection = { title: string; scope: string; status: 'found' | 'empty' | 'failed' | 'pending'; source?: ResearchSource | null }
export type Background = { education_scope?: string; education_sections?: EducationSection[]; digest_version?: number; roles?: Record<string, string>; insights?: { title: string; summary: string; caveat?: string; sources: ResearchSource[] }[]; search_key?: string; gaps?: string[]; basic_background?: string; organization: string; overview?: { title: string; summary: string; url: string; date?: string; publisher?: string; topic?: string } | null; sources: { title: string; summary: string; url: string; date?: string; publisher?: string; topic?: string }[]; notice: string; checked_at?: string; price_comparison?: PriceComparison }

function sourceLabel(publisher = '') {
  if (publisher.endsWith('.gov.cn') || publisher === '宝山区教育局') return '政府网站'
  if (publisher.endsWith('.edu.cn') || publisher === 'school.bsedu.org.cn') return '教育网站'
  return publisher === '学校官网' ? '学校官网' : '公开网页'
}

export function EducationResults({ background }: { background: Background }) {
  const sections = background.education_sections || []
  if (!sections.length) return null
  const matches = sections.filter(section => section.source)
  const empty = sections.filter(section => section.status === 'empty')
  const pending = sections.filter(section => section.status === 'pending')
  const failed = sections.filter(section => section.status === 'failed')
  return <section aria-label="学校与区域考情" className="mt-3 rounded-xl border border-blue-100 bg-white p-16">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h4 className="font-semibold text-gray-900">学校与区域考情</h4>
      <span className="rounded-full bg-blue-50 px-3 py-1 text-xs font-medium text-blue-700">
        {sections.length} 个方向 · {matches.length} 项有来源
      </span>
    </div>
    <p className="mt-2 text-sm text-slate-600">{background.education_scope}</p>
    {matches.map(({ title, scope, source }) => source && <article key={title} className="mt-3 border-t border-slate-100 pt-3">
      <div className="flex flex-wrap items-center gap-2">
        <h5 className="text-sm font-semibold text-slate-900">{title}</h5>
        <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-600">{scope}</span>
      </div>
      <p className="mt-1 break-words text-sm leading-6 text-slate-700">{source.summary}</p>
      <div className="mt-1 flex flex-wrap items-baseline gap-x-2 text-xs leading-5">
        <a href={source.url} target="_blank" rel="noreferrer" className="break-all text-blue-700 underline underline-offset-2">{source.title === source.summary ? '查看原文' : source.title} ↗</a>
        <span className="break-all text-slate-500">{sourceLabel(source.publisher)} · {source.publisher} · {source.date?.replace(/\s+\d{2}:\d{2}:\d{2}$/, '') || '日期未提供'}</span>
      </div>
    </article>)}
    {empty.length > 0 && <p className="mt-3 rounded-lg bg-slate-50 px-3 py-2 text-xs leading-5 text-slate-600">
      暂无可靠公开资料 · {empty.map(s => s.title).join('、')}
    </p>}
    {pending.length > 0 && <p role="status" className="mt-2 text-xs leading-5 text-blue-700">
      正在检索 · {pending.map(s => s.title).join('、')}
    </p>}
    {failed.length > 0 && <p role="status" className="mt-2 text-xs leading-5 text-amber-800">
      检索未完成 · {failed.map(s => s.title).join('、')}
    </p>}
    <p className="mt-2 text-xs leading-5 text-slate-500">以上为公开检索摘要，升学数据和政策请核对原文及适用年份。</p>
  </section>
}

function fallbackPublicBackground(query: Record<string, string>): Background {
  const stageText = `${query.grade || ''} ${query.context || ''}`
  const middle = /初[一二三123]|初中|[789七八九]年级|^(?:7|8|9)\b/.test(stageText)
  const high = !middle && /高[一二三123]|高中|(?:10|11|12)年级|^(?:10|11|12)\b/.test(stageText)
  const sources: ResearchSource[] = []
  const school = query.school || query.organization || ''
  let organization = query.organization || school
  if (school === '华二紫竹' && middle) {
    organization = '上海民办圣华紫竹双语学校'
    sources.push({ title: '上海民办圣华紫竹双语学校官网',
      summary: '学校官网说明其原名为上海民办华二紫竹双语学校，设有小学和初中学段。',
      url: 'https://www.shzzbs.com/', publisher: '学校官网', topic: '机构背景' })
  }
  if (middle || high || /小学|[1-6一二三四五六]年级/.test(stageText)) {
    sources.push(middle || !high ? {
      title: '教育部：义务教育课程方案和课程标准（2022年版）',
      summary: '教育部公布的义务教育通用课程标准；不代表该学校的教学安排。',
      url: 'https://www.moe.gov.cn/srcsite/A26/s8001/202204/t20220420_619921.html',
      publisher: '中华人民共和国教育部', topic: '通用课程参考', date: '2022-04-21',
    } : {
      title: '教育部：普通高中课程方案和课程标准（2017年版2020年修订）',
      summary: '教育部公布的普通高中通用课程标准；不代表该学校的教学安排。',
      url: 'https://www.moe.gov.cn/srcsite/A26/s8001/202006/t20200603_462199.html',
      publisher: '中华人民共和国教育部', topic: '通用课程参考', date: '2020-06-03',
    })
  }
  const values = [query.organization, query.product, query.subject, query.grade, query.training_mode,
    query.price_brand_a, query.price_brand_b, query.price_brand_c, query.price_comparison_aspect].map(value => value || '')
  if (query.school || query.context) values.push(query.school || '')
  if (query.context) values.push(query.context)
  return { organization, sources, digest_version: 1,
    overview: sources[0]?.topic === '机构背景' ? sources[0] : null,
    insights: sources.length ? [{ title: '可直接查阅的公开资料',
      summary: '可用下方来源核对课程范围，具体教学进度请向家长或学生确认。',
      caveat: '通用课程标准不代表该校的具体教学安排。', sources }] : [],
    basic_background: `已填写信息：学校：${school || '未填写'}；年级：${query.grade || '未填写'}；课程：${query.product || '未填写'}。学校事实尚未核实。`.slice(0, 1200),
    gaps: [],
    notice: '通用课程资料仅供参考，请以原文及学校最新公布的信息为准。',
    checked_at: new Date().toISOString(), search_key: `public:${JSON.stringify(values)}` }
}

function localPriceComparison(profile: PreparationProfile): PriceComparison | undefined {
  if (!profile.price_brand_a && !profile.price_brand_b) return undefined
  const evidence = profile.price_concern ? [{
    price: '客户填写', snippet: profile.price_concern, title: '客户填写的价格比较信息', url: '',
  }] : []
  return {
    aspect: profile.price_comparison_aspect || '价格',
    entries: [
      { slot: 'A', brand: profile.price_brand_a || '未填写', evidence },
      { slot: 'B', brand: profile.price_brand_b || '未填写', evidence },
      ...(profile.price_brand_c ? [{ slot: 'C', brand: profile.price_brand_c, evidence }] : []),
    ],
    market_reference: [],
    organized: [`A｜${profile.price_brand_a || '未填写'}：保留客户填写的价格比较信息，等待公开来源补充。`, `B｜${profile.price_brand_b || '未填写'}：保留客户填写的价格比较信息，等待公开来源补充。`],
    notice: '以上内容来自本次填写。检索公开资料后可查看带来源的价格信息。',
  }
}

export default function CustomerPreparation({ onStart, starting, initialProfile, trainingMode = 'full', onProfileChange, onBackgroundChange, onScriptsChange }: { trainingMode?: 'full' | 'rejection' | 'price_objection' | 'follow_up'; onProfileChange?: (profile: PreparationProfile) => void; onBackgroundChange?: (value: Background | null) => void; onScriptsChange?: (key: string, scripts: string[]) => void; initialProfile?: Partial<PreparationProfile>; onStart: (profile: PreparationProfile, background?: Background, preparedTopics?: PreparedTopic[], scripts?: string[]) => Promise<void>; starting: boolean }) {
  const [profile, setProfile] = useState<PreparationProfile>(() => {
    const restored = restoreProfile(initialProfile)
    if (trainingMode === 'follow_up') {
      restored.follow_up_expectation ||= restored.goal
      restored.school ||= restored.organization
      restored.organization = restored.school
    }
    return restored
  })
  const [preparedTopics, setPreparedTopics] = useState<PreparedTopic[]>([])
  const lastContact = useRef(profile.customer_name)
  const autoStudentName = useRef(initialProfile?.student_name?.trim() ? '' : profile.student_name)
  function completeContact() {
    const contact = profile.customer_name.trim()
    if (contact === lastContact.current) return
    const previous = contactDetails(lastContact.current)
    lastContact.current = contact
    const inferred = contactDetails(contact)
    const fillStudent = !['学生', '学生本人'].includes(profile.target) &&
      (!profile.student_name || profile.student_name === autoStudentName.current)
    autoStudentName.current = fillStudent ? inferred.student_name : ''
    setProfile(current => ({
      ...current,
      target: !current.target || ['家长', '学生家长', previous.target].includes(current.target) ? inferred.target : current.target,
      student_name: fillStudent ? inferred.student_name : current.student_name,
    }))
  }
  const [topicError, setTopicError] = useState('')
  const [preparingTopics, setPreparingTopics] = useState(false)
  const topicRequest = useRef<AbortController | null>(null)
  const lastTopicKey = useRef('')

  const suggestions = useRef<{ key: string; scripts: string[] } | null>(null)
  const [message, setMessage] = useState('')
  const [questions, setQuestions] = useState<string[]>([])
  const [collected, setCollected] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [background, setBackground] = useState<Background | null>(null)
  const [searching, setSearching] = useState(false)
  const [searchProgress, setSearchProgress] = useState<{ percent: number; stage: string } | null>(null)
  const request = useRef<AbortController | null>(null)
  // 用户自己搜知识库：与"检索公开资料"完全分开，互不覆盖
  const [kbQuery, setKbQuery] = useState('')
  const [kbResults, setKbResults] = useState<SearchResult[]>([])
  const [kbWebResults, setKbWebResults] = useState<WebSearchResult[]>([])
  const [kbSearching, setKbSearching] = useState(false)
  const [kbError, setKbError] = useState('')
  const [kbNotice, setKbNotice] = useState('')
  const generation = useRef(0)
  useEffect(() => { onProfileChange?.(profile) }, [profile, onProfileChange])
  useEffect(() => { onBackgroundChange?.(background) }, [background, onBackgroundChange])
  const brandsDiffer = isKnown(profile.price_brand_a) && isKnown(profile.price_brand_b) && profile.price_brand_a.trim().toLowerCase() !== profile.price_brand_b.trim().toLowerCase()
  const priceFieldReady = (key: keyof PreparationProfile) => {
    if (key === 'price_concern') return isKnown(profile[key])
    if (key === 'price_brand_a' || key === 'price_brand_b') return isKnown(profile[key]) && brandsDiffer
    return isKnown(profile[key])
  }
  const isFollowUp = trainingMode === 'follow_up'
  const visibleFields = trainingMode === 'price_objection' ? priceObjectionFields : isFollowUp ? followUpFields : standardFields
  const missingRequiredFields = visibleFields.filter(([key, , requirement]) => requirement === '必填' && !(
    trainingMode === 'price_objection' ? priceFieldReady(key) : isKnown(profile[key])
  ))
  const ready = missingRequiredFields.length === 0
  const missingRequiredLabels = missingRequiredFields.map(([, label]) => label)
  const hasSearchResults = Boolean(background) || kbResults.length > 0 || kbWebResults.length > 0
  const pdfDisabled = starting || busy || (!ready && !hasSearchResults)
  const pdfDisabledReason = !ready ? `还需填写：${missingRequiredLabels.join('、')}` : busy ? '信息整理完成后即可生成 PDF。' : ''
  const sourceCount = (topic: string) => background?.sources.filter(source => source.topic?.startsWith(topic)).length || 0
  const priceComparison = background?.price_comparison?.entries ? background.price_comparison : (trainingMode === 'price_objection' ? localPriceComparison(profile) : undefined)

  useEffect(() => () => { generation.current++; request.current?.abort() }, [])
  const publicQuery = JSON.stringify({
    public_only: true, organization: (profile.school || profile.organization).trim(), school: profile.school.trim(), product: profile.product.trim(),
    grade: profile.grade.trim(), subject: profile.subject.trim(), training_mode: trainingMode,
    // 只保留独立的年级描述，避免将咨询原话带入公开检索。
    context: [profile.needs.trim(), profile.extras.trim()]
      .filter(value => /^(?:孩子)?(?:[初高][一二三123]|[一二三四五六七八九十0-9]{1,2}年级)$/.test(value)).join(' '),
    price_brand_a: profile.price_brand_a.trim(), price_brand_b: profile.price_brand_b.trim(),
    price_brand_c: profile.price_brand_c.trim(), price_comparison_aspect: profile.price_comparison_aspect.trim(),
  })
  const researchRequest = useRef<AbortController | null>(null)
  const [researchError, setResearchError] = useState('')
  const [manualQuery, setManualQuery] = useState('')
  const [retry, setRetry] = useState(0)
  const hasArea = /美兰湖|杨行|招商花园城|淞滨路|所在区域|上海市|浦东新区|(?:宝山|徐汇|黄浦|静安|长宁|普陀|虹口|杨浦|闵行|嘉定|金山|松江|青浦|奉贤|崇明)区|(?:罗店|月浦|淞南|大场|顾村|庙行|罗泾|高境)镇|吴淞街道/.test(profile.needs + ' ' + profile.extras)
  const canResearch = Boolean(
    profile.grade.trim() || profile.subject.trim() || hasArea ||
    profile.school.trim() || profile.organization.trim() || manualQuery === publicQuery ||
    (trainingMode === 'price_objection' && (profile.price_brand_a.trim() || profile.price_brand_b.trim()))
  )
  useEffect(() => {
    researchRequest.current?.abort()
    setBackground(null)
    setResearchError('')
    setSearching(canResearch)
    setSearchProgress(canResearch ? { percent: 0, stage: '准备搜索' } : null)
    if (!canResearch) return
    const controller = new AbortController()
    researchRequest.current = controller
    const timer = setTimeout(async () => {
      const payload = JSON.parse(publicQuery) as Record<string, string>
      const deadline = Date.now() + 20000
      let previewShown = false
      try {
        const { data: started } = await axios.post<{ job_id: string; progress: number; stage: string }>(
          '/api/v1/practice/preparation/background/jobs', payload,
          { signal: controller.signal, timeout: 15000 })
        if (!controller.signal.aborted) setSearchProgress({ percent: started.progress, stage: started.stage })
        while (!controller.signal.aborted) {
          const remaining = deadline - Date.now()
          if (remaining <= 0) throw new Error('Research timed out')
          const { data: job } = await axios.get<{ status: 'running' | 'completed' | 'failed'; progress: number; stage: string; result?: Background }>(
            `/api/v1/practice/preparation/background/jobs/${started.job_id}`,
            { signal: controller.signal, timeout: Math.min(remaining, 15000) })
          if (controller.signal.aborted) return
          setSearchProgress({ percent: job.progress, stage: job.stage })
          if (job.status === 'running' && job.result) {
            previewShown = true
            setBackground(previous => JSON.stringify(previous) === JSON.stringify(job.result) ? previous : job.result!)
          }
          if (job.status === 'completed') {
            if (!job.result) throw new Error('Missing research result')
            setBackground(job.result)
            break
          }
          if (job.status === 'failed') throw new Error(job.stage || 'Research failed')
          await new Promise(resolve => setTimeout(resolve, 500))
        }
      } catch (reason) {
        if (!controller.signal.aborted) {
          const status = axios.isAxiosError(reason) ? reason.response?.status : undefined
          let recovered = false
          if (status === 404 || status === 405 || status === 501) {
            // Deployed backends may still expose the original one-shot route.
            setSearchProgress({ percent: 5, stage: '正在使用兼容检索接口' })
            try {
              const { data } = await axios.post<Background>('/api/v1/practice/preparation/background',
                payload, { signal: controller.signal, timeout: Math.max(1, deadline - Date.now()) })
              if (!controller.signal.aborted) {
                setBackground(data)
                setSearchProgress({ percent: 100, stage: '搜索完成' })
                recovered = true
              }
            } catch { /* A cited local fallback remains available below. */ }
          }
          if (!controller.signal.aborted && !recovered && previewShown) {
            setSearchProgress({ percent: 100, stage: '已保留公开来源' })
            setResearchError('摘要暂未完成，可先查看已找到的公开来源。')
          } else if (!controller.signal.aborted && !recovered) {
            const fallback = fallbackPublicBackground(payload)
            setBackground(fallback)
            setSearchProgress({ percent: 100, stage: '已提供通用资料' })
            setResearchError('在线检索暂不可用；已展示已填写信息及可用的公开来源。')
          }
        }
      } finally {
        if (!controller.signal.aborted) setSearching(false)
      }
    }, 350)
    return () => { clearTimeout(timer); controller.abort() }
  }, [publicQuery, canResearch, retry])

  /**
   * 用户自己搜知识库（内部资料）。
   * 只写 kbResults，不动 background / profile / preparedTopics，避免互相覆盖。
   */
  async function searchKnowledge() {
    const query = kbQuery.trim()
    if (!query || kbSearching) return
    setKbSearching(true)
    setKbError('')
    setKbNotice('')
    try {
      const data = await knowledgeApi.search(query, 5, 'local')
      const results = data.results || []
      const webResults = data.web_results || []
      setKbResults(results)
      setKbWebResults(webResults)
      const notes = (data.notices || []).filter(Boolean).join('；')
      if (!results.length && !webResults.length) {
        setKbNotice(notes || '知识库未找到相关资料。')
      } else {
        setKbNotice(notes)
      }
    } catch {
      setKbError('知识库搜索失败，请稍后重试。')
    } finally {
      setKbSearching(false)
    }
  }


  async function collect() {
    if (!message.trim() || busy || starting) return
    const snapshot = { ...profile }
    const mergeExtracted = (previous: PreparationProfile, extracted: Partial<PreparationProfile>) => {
      const updated = { ...previous }
      for (const key of Object.keys(empty) as (keyof PreparationProfile)[]) {
        if (previous[key] === snapshot[key] && typeof extracted[key] === 'string') updated[key] = extracted[key]!
      }
      return restoreProfile(updated)
    }
    const turn = ++generation.current
    request.current?.abort()
    request.current = new AbortController()
    setBusy(true); setError('')
    try {
      const { data } = await axios.post<{ profile: PreparationProfile; questions: string[]; warning: string; success?: boolean }>('/api/v1/practice/preparation/collect', { profile: snapshot, message, training_mode: trainingMode }, { signal: request.current.signal, timeout: 45000 })
      if (generation.current !== turn) return
      // Do not overwrite edits made while the AI request was running.
      setProfile(previous => mergeExtracted(previous, data.profile))
      generation.current++; setBusy(false); setQuestions(data.questions.slice(0, 2)); setError(data.warning); if (data.success !== false && !data.warning) setMessage(''); setCollected(true)
    } catch {
      if (generation.current === turn) setError('整理暂时失败，请重试或直接填写下方列表。')
    } finally { if (generation.current === turn) setBusy(false) }
  }

  const inferredTarget = isKnown(profile.target)
    ? profile.target.trim()
    : /爸爸|妈妈|父亲|母亲|家长/.test(profile.customer_name) ? '学生家长' : '客户'
  const preparedBase = {
    ...profile,
    target: inferredTarget,
    organization: profile.school.trim() || profile.organization,
  }
  const preparedForPractice = isFollowUp ? { ...preparedBase, goal: profile.follow_up_expectation } : preparedBase
  const topicKey = JSON.stringify([trainingMode, preparedForPractice])
  const [method, setMethod] = useState<Method>()
  useEffect(() => {
    setMethod(undefined)
    if (!profile.customer_name && !profile.product && !profile.needs && !profile.history_summary) return
    const controller = new AbortController()
    const timer = setTimeout(() => {
      axios.post<Method>('/api/v1/practice/preparation/method', { profile: preparedForPractice, training_mode: trainingMode, background: {} },
        { signal: controller.signal }).then(({ data }) => {
          if (!controller.signal.aborted) setMethod(data)
        }).catch(() => { /* 本地 SPIN 清单仍可用 */ })
    }, 300)
    return () => { clearTimeout(timer); controller.abort() }
  }, [topicKey])
  const canPrepareTopics = (collected || isKnown(profile.product)) && isKnown(preparedForPractice.target)
  useEffect(() => {
    topicRequest.current?.abort()
    if (lastTopicKey.current !== topicKey || !canPrepareTopics) {
      setPreparedTopics(canPrepareTopics ? localSpinTopics(preparedForPractice) : [])
      lastTopicKey.current = topicKey
    }
    setTopicError('')
    setPreparingTopics(false)
    if (!canPrepareTopics) return
    const controller = new AbortController()
    topicRequest.current = controller
    const timer = setTimeout(async () => {
      setPreparingTopics(true)
      try {
        const topics = await practiceApi.prepareTopics(preparedForPractice, background || undefined, trainingMode, controller.signal)
        if (!controller.signal.aborted && topics.length) setPreparedTopics(topics)
      } catch {
        if (!controller.signal.aborted) {
          setPreparedTopics(localSpinTopics(preparedForPractice))
          setTopicError('AI 提问暂不可用；已展示本地 SPIN 问题。')
        }
      } finally {
        if (!controller.signal.aborted) setPreparingTopics(false)
      }
    }, 500)
    return () => { clearTimeout(timer); controller.abort() }
  }, [topicKey, canPrepareTopics])

  async function start() {
    if (!ready || starting) return
    generation.current++
    request.current?.abort()
    setBusy(false)
    const confirmed = Object.fromEntries(Object.entries(preparedForPractice)
      .map(([key, value]) => [key, value.trim()])) as PreparationProfile
    const saved = suggestions.current
    await onStart(confirmed, background || undefined, preparedTopics,
      saved?.key === JSON.stringify(preparedForPractice) ? saved.scripts : undefined)
  }

  const DescriptionPanel = isFollowUp ? 'details' : 'div'

  return <section className="space-y-5">
    <DescriptionPanel className="rounded-lg border p-3">
      {isFollowUp
        ? <summary className="cursor-pointer font-medium">用一段描述补充资料</summary>
        : <h3 className="font-medium">{collected ? '继续补充资料...' : '描述一段对练场景'}</h3>}
    {questions.length > 0 && <ul className="list-disc pl-5 text-sm text-gray-700">{questions.map(q => <li key={q}>{q}</li>)}</ul>}
    <label className="block text-sm font-medium">{isFollowUp && '补充说明（可选）'}
      <textarea aria-label={isFollowUp ? '补充说明' : collected ? '继续补充资料' : '描述一段对练场景'} value={message} onChange={e => setMessage(e.target.value)} disabled={busy || starting} maxLength={4000} rows={4} className="mt-2 w-full rounded-lg border p-3" placeholder={isFollowUp
        ? '补充本次回访中客户的新变化、已知异议或希望推进的动作…'
        : trainingMode === 'price_objection'
        ? '请清楚说明：A 品牌、B 品牌、比较的产品或班型，以及客户在价格比较方面有什么具体顾虑…'
        : '例如：与初二学生家长沟通，孩子数学应用题较弱，本次想邀请家长预约测评。'} />
    </label>
    <button type="button" onClick={() => void collect()} disabled={busy || starting || !message.trim()} className="rounded-lg bg-primary px-4 py-2 text-white disabled:opacity-40">{busy ? '正在整理资料…' : isFollowUp ? '补充并整理' : collected ? '补充并整理' : 'AI 整理'}</button>
    {error && <p role="alert" className="text-sm text-amber-700">{error}</p>}
    </DescriptionPanel>
    <div className="overflow-hidden rounded-xl border border-gray-200 bg-white">
      <div className="flex items-center justify-between gap-3 border-b border-gray-200 px-4 py-3">
        <h3 className="text-base font-medium text-gray-900">{isFollowUp ? '客户信息 · 可直接修改' : '对象信息 · 可直接修改'}</h3>
        <span className="rounded bg-gray-100 px-2 py-0.5 text-[10px] font-normal text-gray-500">手填 · 内部</span>
      </div>
      {visibleFields.map(([key, label, requirement]) => <label key={key} className="flex flex-col gap-2 border-b border-gray-100 px-4 py-3 last:border-b-0 sm:flex-row sm:items-start">
        <span className="shrink-0 text-sm text-gray-900 sm:w-52">{label} <span className={requirement === '必填' ? 'rounded bg-red-50 px-1.5 py-0.5 text-xs font-bold text-red-700 ring-1 ring-inset ring-red-200' : 'text-xs font-normal text-gray-400'}>{requirement}</span></span>
        {['price_concern', 'needs', 'history_summary'].includes(key)
          ? <textarea aria-label={label} value={profile[key]} maxLength={1000} disabled={starting} rows={2} onChange={event => setProfile(prev => ({ ...prev, [key]: event.target.value }))} placeholder={fieldPlaceholders[key]} className="min-w-0 flex-1 rounded-lg border border-gray-200 px-3 py-2 text-sm leading-6 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100 disabled:bg-gray-50" />
          : <input aria-label={label} value={profile[key]} maxLength={1000} disabled={starting} onBlur={key === 'customer_name' ? completeContact : key === 'product' ? () => setProfile(prev => ({ ...prev, product: courseFromSubject(prev.product) })) : undefined} onChange={event => setProfile(prev => ({ ...prev, [key]: event.target.value, ...(key === 'school' ? { organization: event.target.value } : {}), ...(key === 'product' ? { subject: subjectFromProduct(event.target.value) } : {}) }))} placeholder={fieldPlaceholders[key] || requirement} className="min-w-0 flex-1 rounded-lg border border-gray-200 px-3 py-2 text-sm outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100 disabled:bg-gray-50" />}
      </label>)}
    </div>

    {searchProgress && <p role="status" className="text-sm text-blue-600">
      {`${searching ? '正在搜索' : '搜索完成'}… ${searchProgress.percent}%${searching ? ` · ${searchProgress.stage}` : ''}`}
    </p>}
    <div id="sales-materials"  className="space-y-4">

    <div className="rounded-lg border p-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-medium">外部公开资料</h3>
        {canResearch && !searching && <button type="button" onClick={() => setRetry(value => value + 1)}
          disabled={starting} className="text-sm text-primary hover:underline">重新检索</button>}
      </div>
      <p className="my-2 text-xs text-gray-600">{canResearch ? '后台按 8 个方向检索，优先近三年资料。可直接对练，PDF 只收录生成时已有的结果。' : '填写学校、年级或学科即可自动检索。只知道地区时，可在场景描述中写明位置后整理资料。'}</p>
      {!canResearch && (profile.product || profile.grade || profile.subject) && <button type="button" className="mb-3 text-sm text-primary underline" onClick={() => setManualQuery(publicQuery)}>查找课程公开资料</button>}
      <div className="flex flex-wrap items-center gap-2">
        <input
          aria-label="知识库搜索关键词"
          value={kbQuery}
          disabled={starting}
          onChange={event => setKbQuery(event.target.value)}
          onKeyDown={event => { if (event.key === 'Enter') { event.preventDefault(); void searchKnowledge() } }}
          placeholder="或自己搜知识库，例如：退费规则"
          className="min-w-0 flex-1 rounded border px-2 py-1.5 text-sm sm:max-w-xs"
        />
        <button type="button" disabled={!kbQuery.trim() || kbSearching || starting} onClick={() => void searchKnowledge()} className="rounded border px-3 py-1.5 text-sm disabled:opacity-40">{kbSearching ? '搜索中…' : '搜索知识库'}</button>
      </div>

      {researchError && <p role="alert" className="mt-2 text-sm text-amber-700">{researchError}</p>}
      {kbError && <p role="alert" className="mt-2 text-sm text-amber-700">{kbError}</p>}
      {kbNotice && <p className="mt-2 text-xs text-gray-500">{kbNotice}</p>}
      {(kbResults.length > 0 || kbWebResults.length > 0) && (
        <div className="mt-3 rounded-lg border border-gray-200 bg-white p-3">
          <div className="flex items-center justify-between gap-2">
            <h4 className="text-sm font-medium">搜索结果</h4>
            <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] text-emerald-700">知识库 · 内部</span>
          </div>
          {kbResults.length > 0 && (
            <ul className="mt-2 space-y-2 text-xs">
              {kbResults.map((item, index) => (
                <li key={`${item.id}-${index}`} className="rounded border border-gray-100 p-2">
                  <p className="text-gray-800">{item.text.slice(0, 200)}</p>
                  <p className="mt-1 text-gray-500">
                    {item.source || '知识库文档'}
                    {typeof item.score === 'number' && ` · 相关度 ${(item.score * 100).toFixed(0)}`}
                  </p>
                </li>
              ))}
            </ul>
          )}
          {kbWebResults.length > 0 && (
            <div className="mt-3 border-t border-gray-100 pt-2">
              <p className="flex items-center gap-2 text-xs text-gray-500">
                知识库未命中，以下为网络结果
                <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] text-amber-700">外部网络 · 仅供参考</span>
              </p>
              <ul className="mt-1 space-y-1 text-xs">
                {kbWebResults.slice(0, 5).map((item, index) => (
                  <li key={`${item.url}-${index}`}>
                    <a href={item.url} target="_blank" rel="noreferrer" className="text-primary underline">{item.title}</a>
                    <span className="text-gray-500"> · {item.date || '日期未提供'}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
    {background && <EducationResults background={background} />}
    {background && (!background.education_sections?.length || !!background.insights?.length || background.gaps?.some(gap => /失败|超时|重试|未完成|不可用/.test(gap))) && <div className="rounded-lg bg-gray-50 p-3 text-sm"><h3 className="font-medium">{background.education_sections?.length ? '资料整理与补充参考' : '背景介绍：' + background.organization}<span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-normal text-amber-700">外部网络 · 仅供参考</span></h3>{!background.education_sections?.length && background.digest_version && background.overview && <div className="my-3 rounded bg-white p-3"><h4 className="font-medium">机构背景</h4><p className="mt-1">{background.overview.summary}</p><a href={background.overview.url} target="_blank" rel="noreferrer" className="text-primary underline">来源：{background.overview.title}</a></div>}{!background.education_sections?.length && !background.overview && background.basic_background && <p className="my-3 rounded bg-white p-3 text-gray-700">{background.basic_background}</p>}{background.digest_version ? background.insights?.length ? <ol className="list-decimal pl-5 space-y-4">{background.insights.map((item, i) => <li key={i}><h4 className="font-medium">{item.title}</h4><p className="mt-1">{item.summary}</p><ul className="mt-2 space-y-1 text-xs">{item.sources.map(source => <li key={source.url}><a href={source.url} target="_blank" rel="noreferrer" className="text-primary underline">{source.title}</a><span className="text-gray-500"> · {source.date || '日期未提供'}</span></li>)}</ul></li>)}</ol> : <p className="text-gray-500">暂无补充摘要，请核对已填写的信息及可用来源。</p> : <><div className="mb-3"><h4 className="font-medium">背景概况</h4>{background.overview ? <><p>{background.overview.summary}</p><a href={background.overview.url} target="_blank" rel="noreferrer" className="text-primary underline">来源：{background.overview.title}</a></> : <p className="text-gray-500">暂未查到可靠的背景概况。</p>}</div><ol className="list-decimal pl-5 space-y-3">{background.sources.map((source, i) => <li key={i}><a href={source.url} target="_blank" rel="noreferrer" className="text-primary underline">{source.title}</a><p>{source.summary}</p><p className="text-xs text-gray-500">{source.topic} · {source.publisher} · {source.date || '日期未提供'}</p></li>)}</ol></>}{background.gaps?.filter(gap => /失败|超时|重试|未完成|不可用/.test(gap)).map((gap, i) => <p key={i} className="mt-2 text-amber-700">{gap}</p>)}<p className="mt-3 text-xs text-gray-500">信息可能不准确或存在时效差异，请仔细甄别，并以来源原文及机构最新公布的信息为准。</p>{background.checked_at && <p className="mt-2 text-xs text-gray-400">查询时间：{new Date(background.checked_at).toLocaleString()}</p>}</div>}
    {trainingMode === 'price_objection' && priceComparison && <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm">
      <h4 className="font-medium text-amber-900">价格资料分别检索</h4>
      <p className="mt-1 text-xs text-amber-800">比较方面：{profile.price_comparison_aspect || '未填写'}。以下只统计已返回的公开来源，具体价格仍需核对原文和日期。</p>
      <ul className="mt-2 space-y-1 text-xs text-gray-700">
        <li>A｜{profile.price_brand_a || '未填写'}：{sourceCount('A品牌价格资料')} 条来源</li>
        <li>B｜{profile.price_brand_b || '未填写'}：{sourceCount('B品牌价格资料')} 条来源</li>
        {profile.price_brand_c && <li>C｜{profile.price_brand_c}：{sourceCount('C品牌价格资料')} 条来源</li>}
        <li>行业市场参考：{sourceCount('市场参考价')} 条来源，仅作参考，不代表 A/B 官方报价</li>
      </ul>
      {priceComparison.organized?.length ? <div className="mt-3 rounded-lg border border-amber-200 bg-white p-3 text-xs">
        <p className="font-semibold text-amber-900">自动整理</p>
        <ul className="mt-1 list-disc space-y-1 pl-5 text-gray-700">{priceComparison.organized.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul>
      </div> : null}
      <div className="mt-3 overflow-hidden rounded-lg border border-amber-200 bg-white">
        <div className="grid grid-cols-[3.5rem_1fr] gap-2 border-b bg-amber-100 px-3 py-2 text-xs font-semibold text-amber-900">
          <span>品牌</span><span>明确价格与来源</span>
        </div>
        {priceComparison.entries.map(entry => <div key={entry.slot} className="grid grid-cols-[3.5rem_1fr] gap-2 border-b px-3 py-2 text-xs last:border-b-0">
          <span className="font-medium">{entry.slot}｜{entry.brand}</span>
          <div className="space-y-1">
            {entry.evidence.length === 0
              ? <p className="text-gray-500">未找到明确金额，需手动核对。</p>
              : entry.evidence.map(item => <p key={`${item.price}-${item.url}-${item.snippet}`}><span className="font-semibold text-amber-800">{item.price}</span>：{item.snippet} {item.url ? <a href={item.url} target="_blank" rel="noreferrer" className="text-primary underline">来源</a> : <span className="text-gray-500">（用户填写，未外部核验）</span>}</p>)}
          </div>
        </div>)}
        <div className="grid grid-cols-[3.5rem_1fr] gap-2 px-3 py-2 text-xs">
          <span className="font-medium">市场</span>
          <div className="space-y-1">
            {priceComparison.market_reference.length === 0
              ? <p className="text-gray-500">未找到有来源的市场参考价，不会自动补造。</p>
              : priceComparison.market_reference.map(item => <p key={`${item.price}-${item.url}`}><span className="font-semibold text-amber-800">{item.price}</span>：{item.snippet} <a href={item.url} target="_blank" rel="noreferrer" className="text-primary underline">来源</a></p>)}
          </div>
        </div>
        <p className="border-t border-amber-100 bg-amber-50 px-3 py-2 text-[11px] text-amber-800">{searching ? '正在补充 A/B 和市场公开来源；当前先显示你填写的比较信息。' : priceComparison.notice}</p>
      </div>
    </div>}
    </div>

    {method && <MethodCard method={method} />}
    <PreparationPdf key={topicKey} prefetch={ready && !searching} profile={preparedForPractice} background={background} trainingMode={trainingMode} disabled={pdfDisabled} disabledReason={pdfDisabledReason} />

    <section aria-label="SPIN 提问清单" className="space-y-3 pt-2">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="font-medium text-gray-900">SPIN 提问清单</h3>
          <p className="mt-1 text-sm text-gray-600">{canPrepareTopics ? '根据已知场景自动准备问题，进入对练后可逐项勾选。' : '填写课程或使用 AI 整理场景后自动生成提问清单。'}</p>
        </div>
        {preparedTopics.length > 0 && <span className="text-xs text-gray-500">{preparedTopics.length} 个问题</span>}
      </div>
      {preparingTopics && <p role="status" className="text-sm text-gray-500">正在生成 SPIN 提问清单…</p>}
      {topicError && <p role="alert" className="text-sm text-amber-700">{topicError}</p>}
      {preparedTopics.length > 0 && <div className="grid gap-3 sm:grid-cols-2">
        {preparedTopics.map(topic => {
          const style = spinStageStyles[topic.stage]
          return <article key={topic.code} className="rounded-3xl rounded-bl-md border border-blue-200/60 bg-blue-50/40 p-4 backdrop-blur-sm">
            <div className="flex items-start gap-3">
              <span className="inline-flex shrink-0 items-center gap-2 rounded-full border border-white/80 bg-white/70 py-1 pl-1 pr-3 shadow-sm">
                <span className={`grid h-8 w-8 place-items-center rounded-full border border-white/80 text-xs font-bold text-gray-950 ${style.badge}`}>{topic.stage}</span>
                <span className="text-sm font-semibold text-blue-900">{style.label}</span>
              </span>
              <p className="min-w-0 pt-1.5 text-sm leading-relaxed text-gray-800">{topic.question}</p>
            </div>
          </article>
        })}
      </div>}
    </section>
    {canPrepareTopics && <SalesSuggestions key={trainingMode + JSON.stringify(preparedForPractice)} trainingMode={trainingMode} profile={preparedForPractice} background={background || undefined} onItems={scripts => { const key = JSON.stringify(preparedForPractice); suggestions.current = { key, scripts }; onScriptsChange?.(key, scripts) }} />}
    <p className="text-xs text-gray-500">{isFollowUp ? '回访模拟会基于客户历史与当前进度展开；未填写的信息保持未知。' : trainingMode === 'price_objection' ? '未填资料保持未知。价格模式中客户会持续关注价格顾虑，不编造报价、优惠或竞品价格。' : '未填资料保持未知。模拟设定：客户沟通谨慎、适度追问，依据你的回应调整态度。'}</p>
    <button type="button" disabled={!ready || starting} onClick={() => void start()} className="w-full rounded-lg bg-primary p-3 font-medium text-white disabled:opacity-40">{!ready ? '请先补充必填信息' : starting ? '正在进入对练…' : isFollowUp ? '开始回访对练' : trainingMode === 'price_objection' ? '价格比较已完整，开始对练' : '直接进入对练'}</button>
    {!ready && <p className="text-sm text-gray-500">还需填写：{missingRequiredLabels.join('、')}。</p>}
  </section>
}
