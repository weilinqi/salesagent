"""Public school research. Only normalized school, place, grade and subjects enter topic queries."""
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import re
from urllib.parse import urlsplit

from app.services import research_digest
from app.services.learner_details import confirmed_grade
from app.services.school_context import (
    _stage, local_spelling, school_aliases, school_official_url, school_registry_entry, school_result_matches,
)

DISTRICTS = ('宝山区', '浦东新区', '徐汇区', '黄浦区', '静安区', '长宁区', '普陀区', '虹口区',
             '杨浦区', '闵行区', '嘉定区', '金山区', '松江区', '青浦区', '奉贤区', '崇明区')
PLACES = ('杨行镇招商花园城', '招商花园城', '淞滨路820号', '淞滨路', '美兰湖', '杨行镇', '杨行',
          '罗店镇', '月浦镇', '吴淞街道', '淞南镇', '大场镇', '顾村镇', '庙行镇', '罗泾镇', '高境镇')
SUBJECTS = ('数学', '英语', '语文', '物理', '化学', '生物', '地理', '历史', '政治', '科学', '道德与法治')
GRADES = ('一年级', '二年级', '三年级', '四年级', '五年级', '六年级', '初一', '初二', '初三', '高一', '高二', '高三')
GRADE = re.compile(r'(?:初|高)中?[一二三123](?:年级)?|(?:十二|十一|[一二三四五六七八九十]|1[012]|[1-9])年级')
TOPICS = {
    '学校基本信息': r'办学|校区|师资|创办|创立|创校|创建|建校|成立|始建|学校名录|公办|民办|学校名单|一贯制|初级中学|高级中学|完全中学|初中|小学|高中|建于|创办于|学校性质|教职工|教师队伍|在校生|学段',
    '学校考情': r'期中|期末|月考|校考|考情|考点|命题|考试分析|质量分析|考查范围|考试范围|考试安排|阶段测试|阶段检测|阶段性评价|学业质量|考查重点|考试时间|考核',
    '历年升学情况': r'升学|录取率|录取人数|毕业去向|中考成绩|高考成绩|录取情况|录取分数',
    '特色班级': r'特色班|实验班|创新班|重点班|分班|特色课程|特色项目|特长班',
    '区域考试情况': r'统考|一模|二模|学业质量|质量调研|期中|期末|学业水平|区考|考试安排|考查重点|质量分析',
    '招生政策': r'招生|入学|对口|学区|录取政策',
    '学科教学特点': r'教学|教材|课程标准|课程安排|课堂|授课|学习任务|探究式|项目化|单元设计|分层练习|单元整体|分层作业',
    '历年考试试卷': r'试卷|真题|试题|模拟卷|样卷|题型',
    '学生考勤制度': r'考勤|出勤|缺勤|旷课|缺课|事假|病假|请假|迟到|早退|缺席|到校登记',
}


def area_hint(text):
    compact = re.sub(r'\s+', '', text)
    return next((x for x in (*PLACES, *DISTRICTS, '上海市') if x in compact), '上海市' if compact == '上海' else '')


def area_only(text):
    name = re.sub(r'\s+|^(?:住在|家住|在)|(?:附近|周边|一带)$', '', text.strip())
    return bool(name and (name.removeprefix('上海市') in DISTRICTS or name in ('上海市', '上海') or
                          name.removeprefix('上海市').removeprefix('宝山区') in PLACES))


def _grade(value):
    value = value.replace('初中', '初').replace('高中', '高').removesuffix('年级')
    if value[:1] in ('初', '高') and len(value) == 2:
        return value.translate(str.maketrans('123', '一二三'))
    if value.isascii() and value.isdigit() and 1 <= int(value) <= 12:
        return GRADES[int(value) - 1]
    for i, numeral in enumerate('一 二 三 四 五 六 七 八 九 十 十一 十二'.split()):
        if value == numeral:
            return GRADES[i]
    return ''


def _region(school, location):
    if school:
        city = re.match(r'([\u4e00-\u9fff]{2,6}?市)', school)
        if city and city[1] != '上海市':
            return city[1]
        if school_registry_entry(school) or '宝山' in school:
            return '宝山区'
        for district in DISTRICTS:
            if district.removesuffix('区') in school:
                return district
        if school.startswith('上海') or school_official_url(school):
            return '上海市'
        return location if location in DISTRICTS else ''
    if location in PLACES:
        return '宝山区'
    return location or '宝山区'


@dataclass(frozen=True)
class Direction:
    title: str
    query: str
    scope: str
    school: str
    region: str
    grade: str
    subjects: tuple[str, ...]


def resolution_context(grade, context, subject, product):
    # Do not send customer names, scores or other free-form notes to the name resolver.
    grade = confirmed_grade(grade)
    match = GRADE.search(' '.join((grade, context)))
    group = _grade(grade.strip()) or (_grade(match[0]) if match else '')
    stage = _stage(grade) or _stage(context) or _stage(product)
    stage_name = {'primary': '小学', 'middle': '初中', 'high': '高中'}.get(stage, '')
    return ' '.join(filter(None, (group or stage_name, area_hint(context),
                                  *(s for s in SUBJECTS if s in subject or s in product))))


def school_queries(school, variants, directions):
    """Use short queries alongside the full-name plans, always retaining campus qualifiers."""
    checked = set(school_aliases(school)) | {local_spelling(school)}
    short = next((v for v in variants if v in checked and len(v) >= 4 and school.endswith(v)), '')
    alias = short or local_spelling(school) or school
    region = directions[0].region
    anchor = f'"{alias}"' + (f' {region}' if region and region not in alias else '')
    exam = next(d for d in directions if d.title == '学校考情')
    grade = {'初一': '七年级', '初二': '八年级', '初三': '九年级'}.get(exam.grade, exam.grade)
    subject = ' '.join(exam.subjects)
    return [
        f'{anchor} 学校概况 办学历史',
        f'{anchor} 学生手册 请假 旷课 迟到',
        f'{anchor} 学生评价 学业考试 期末考试安排',
        ' '.join(filter(None, (anchor, grade, subject, '期中 期末 试卷'))),
        ' '.join(filter(None, (anchor, subject, '教学 教研组 课程特色'))),
    ]


def plan_education(school, context, grade, subject, product):
    location = area_hint(context)
    region = _region(school, location)
    place = location if not school and location in PLACES else ''
    focus = f'"{school}"' if school else ' '.join(filter(None, (region, place)))
    area = region or focus
    grade = confirmed_grade(grade)
    grade_match = GRADE.search(' '.join((grade, context)))
    year_group = _grade(grade.strip()) or (_grade(grade_match[0]) if grade_match else '')
    stage = _stage(year_group or grade) or _stage(context) or _stage(product)
    if year_group == '六年级' and '小学' not in grade and region in (*DISTRICTS, '上海市'):
        stage = 'middle'
    if not stage and school:
        entry = school_registry_entry(school)
        if entry:
            stage = {'初级中学': 'middle', '高级中学': 'high', '小学': 'primary'}.get(entry['kind'], '')
    stage_name = {'primary': '小学', 'middle': '初中', 'high': '高中'}.get(stage, '')
    exam = {'primary': '小升初', 'middle': '中考', 'high': '高考'}.get(stage, '升学')
    subjects = tuple(s for s in SUBJECTS if s in (subject or product))
    learning = ' '.join(filter(None, (year_group or stage_name, *subjects)))
    year = datetime.now(timezone.utc).year
    recent = f'{year-2}至{year}年'
    tests = '一模 二模' if stage in ('middle', 'high') else '期末'
    grade_alias = {'初一': '七年级', '初二': '八年级', '初三': '九年级'}.get(year_group, year_group)
    district_course = ' '.join(filter(None, (area, grade_alias or stage_name, *subjects)))
    queries = {
        '学校基本信息': f'{focus} ' + ('学校 官网 简介 办学特色 师资' if school else f'周边 {stage_name} 学校名录 教育局 办学特色'),
        '学校考情': f'{focus} {learning} 期中 期末 质量分析 考查范围 命题难度 {recent}',
        '历年升学情况': f'{focus} {exam} 毕业去向 升学率 录取情况 {recent}',
        '特色班级': f'{focus} {stage_name} 特色班 实验班 分班 特色课程 {recent}',
        '区域考试情况': f'{district_course} 统考 质量分析 考查重点 考试安排 {tests}',
        '招生政策': f'{focus} {stage_name} 招生简章 入学政策 招生范围 教育局 {year}年',
        '学科教学特点': f'{focus} {learning} 教材版本 教学进度 课堂教学 教研 {recent}',
        '历年考试试卷': f'{focus} {learning} 期中 期末 试卷 真题 题型分析 {recent}',
    }
    queries['学生考勤制度'] = f'{focus} 学生考勤制度 请假手续 迟到早退 学校章程'
    plans = []
    for title, query in queries.items():
        local = title == '区域考试情况' or not school
        learning_topic = title in ('学校考情', '区域考试情况', '学科教学特点', '历年考试试卷')
        scope = (region or '地区待确认') if local else school
        plans.append(Direction(title, ' '.join(query.split()), scope, '' if local else school,
                               region, year_group if learning_topic else '', subjects if learning_topic else ()))
    # For sparse school-specific material, seek separately labelled district evidence.
    if region and (school or place):
        for title, query in (
            ('历年考试试卷', f'{district_course} 期末试卷 真题'),
            ('招生政策', f'{region} {year}年 {stage_name} 招生入学政策 教育局 site:gov.cn'),
        ):
            base = next(p for p in plans if p.title == title)
            plans.append(replace(base, school='', scope=region + '（区域参考）', query=query))
    if school and subjects:
        # Whole-school schedules often omit the subject. They cannot support
        # subject-specific conclusions, so keep them in a separate scope.
        base = next(p for p in plans if p.title == '学校考情')
        plans.append(replace(base, subjects=(), scope=school + '（校级安排）',
                             query=f'{focus} 期中期末考试安排 考试时间 日程'))
    if school:
        note = f'按{school}检索，区域资料仅供对照。' if region else f'按{school}检索，所在地区待确认。'
    elif location:
        note = f'按{focus}检索周边学校和区域资料，请先确认学生就读的学校。'
    else:
        note = '未确认学校和地区，默认参考上海市宝山区资料，请先向家长确认学校。'
    return plans, note


def trusted_host(school, host):
    official = urlsplit(school_official_url(school)).hostname
    return bool(host and (host.endswith(('.gov.cn', '.edu.cn')) or host in ('school.bsedu.org.cn', 'www.shmeea.edu.cn')
                          or official and (host == official or host.endswith('.' + official))))


def reliable_figures(school, row):
    text = f"{row.get('title', '')} {row.get('snippet', '')}"
    if not re.search(r'升学率|录取率|上线率|重高率|普高率|本科率|[0-9]\s*[%％]', text):
        return True
    host = urlsplit(str(row.get('url') or row.get('link') or '')).hostname
    return trusted_host(school, host) and bool(re.search(r'20\d\d', text))


# Exclude address lists, property pages and placeholder text from findings.
_PLACE = r'(?:路|街|弄|广场|小区|花园)'
_NOISE = re.compile(rf'(?:{_PLACE}[、､,，;；\s].{{0,12}}?){{2}}{_PLACE}|附近房源|二手房|房价走势|公交线路|楼盘详情')
_MISSING = re.compile(r'暂无|尚无|无公开|未(?:提供|找到|查到|检索到|公布|披露|公开|见|说明|提及|列明|明确|具体说明|具体列明)|资料不足|信息不足|无法(?:确定|核实|确认)|详见原文|待核实')
_EXAM_DETAIL = re.compile(r'考查|命题|考点|题型|考核|范围|难点|得分|满分|分值|时长|考试安排|考试时间|'
                          r'听力(?!原文|音频|材料)|阅读|写作|应用题|解答题|分钟|\d+月\d+日|第[一二三四五六七八九十0-9]+周|\d+月[上中下]旬')
_FILE_INFO = re.compile(r'图片版|含答案|音频|下载|文件格式|资源格式|PDF|DOCX?', re.I)
_GUIDANCE = {
    '学生考勤制度': '只概括学生日常出勤、请假审批、缺勤登记和迟到早退处理。出操、返校、住宿等特定场景必须标明场景和原文年份，禁止引用教职工制度、考场规则、其他学校规定或推测处分',
    '学校基本信息': '优先概括学校所在地、办学性质、学段、沿革或师资。教育局名录明确列出该校和学段也是有效证据，'
                '即使仅有名录，仍需用自己的话概括学校所属区、学段和名录年份。不要罗列地址电话。往年规模须注明统计时间',
    '学校考情': '该校具体考试的时间、考查范围、命题特点或质量分析，不从试卷标题推断难度',
    '历年升学情况': '注明年份和毕业去向，只用明确披露的数据，不推演升学率',
    '特色班级': '有证据的班型和培养内容，特色课程不能当作设班或分班依据',
    '区域考试情况': '区级考试时间安排、范围、考查重点或质量分析，只有试卷资源时跳过，不归于单个学校',
    '招生政策': '注明适用年份、招生对象、范围或入学方式',
    '学科教学特点': '学科具体的教材、进度、教学方法或训练重点，不能用校园活动或学校办学理念替代',
    '历年考试试卷': '说明可查试卷的年份、年级、学科和卷别，有题型或考点再概括，不推断卷面内容，不列下载格式',
}


# Aggregators often concatenate school headings, sometimes without a newline.
_SCHOOL_HEADING = re.compile(
    r'(?:上海市?|华东师范大学)[\u4e00-\u9fff]{1,24}?(?:中学|小学|学校)(?:高境分校|分校|南校|北校|宝山校区)?'
    r'|(?:^|[\n|#*]|[0-9]{2})[ \t]*[\u4e00-\u9fff]{2,14}?(?:中学|小学|学校|附中|[一二三四五六七八九十]中)(?=[：:\s*]|期中|期末|考试)', re.M)


def _school_passage(snippet, school):
    headings = [m for m in _SCHOOL_HEADING.finditer(snippet)
                if not m[0].endswith('教育局学校')]
    if len(headings) < 2:
        return snippet
    pieces = []
    for index, match in enumerate(headings):
        label = match[0].strip(' \t\n|#*0123456789')
        if school_result_matches(school, label):
            end = headings[index + 1].start() if index + 1 < len(headings) else len(snippet)
            pieces.append(snippet[match.start():end])
    return '\n'.join(pieces)


def _evidence_text(snippet, plan):
    """Keep the surrounding facts, even if a short heading precedes the actual paragraph."""
    if plan.school:
        snippet = _school_passage(snippet, plan.school)
    parts = re.split(r'(?<=[。｡！？；])|[|\n]+', snippet)
    clean = []
    for part in parts:
        part = ' '.join(part.strip(' #*').split())
        if not part or _NOISE.search(part) or re.search(r'学校电话|联系电话|邮政编码|学校地址[:：]', part):
            continue
        if part in clean or re.search(r'(?:\d+[.、]\s*[^。]{1,10}){2,}', part):
            continue
        clean.append(part)
    passage = ' '.join(clean)
    # On a directory page, examine the requested school's entry, not the first one.
    if plan.school and plan.school in passage and len(passage) > 600:
        index = passage.index(plan.school)
        passage = passage[max(0, index-100):index+600]
    for match in re.finditer(TOPICS[plan.title], passage):
        start = max(0, match.start() - 130)
        excerpt = passage[start:start+600]
        if plan.title in ('学校考情', '区域考试情况') and not _EXAM_DETAIL.search(excerpt):
            continue
        return excerpt
    return ''


def select_sources(plan, rows):
    """Keep up to three distinct supporting pages for each school or district query."""
    candidates = []
    year = datetime.now(timezone.utc).year
    for row in rows:
        title = str(row.get('title') or '').strip()
        snippet = _evidence_text(str(row.get('snippet') or ''), plan)
        text = title + ' ' + snippet
        url = row.get('url') or row.get('link') or ''
        host = urlsplit(url).hostname
        if not snippet or not host or _NOISE.search(title) or re.search(
                r'资源导航|网站导航|口碑|评价|投诉|避雷|保录|包过|招聘|补习班|广告|家长群|排名', text):
            continue
        if plan.title == '学生考勤制度':
            if not trusted_host(plan.school, host) or not re.search(r'学生|同学|班主任|家长|监护人', snippet):
                continue
            if re.search(r'出勤率是|食堂|订餐|备餐|家长请假陪|调休|上班期间|考勤工资', snippet):
                continue
            if re.search(r'教职工考勤|教师考勤|员工考勤|教工请假|病事假工资|绩效工资|考生须知|监考人员|考场规则|入场时间', text):
                continue
            if not any(
                re.search(TOPICS[plan.title], sentence)
                and re.search(r'应当|必须|不得|须|提交|审批|批准|准假|登记|报备|办理|记录|通知|报告|联系|按.{0,6}处理', sentence)
                for sentence in re.split(r'[。｡！？；]', snippet)
            ):
                continue
        if plan.school:
            if not school_result_matches(plan.school, text):
                continue
        elif not plan.region or plan.region.removesuffix('市') not in text:
            continue
        if plan.scope.endswith('（校级安排）'):
            if not re.search(r'日程|考试安排|考试时间|考试周|\d+月\d+日', snippet):
                continue
            if any(subject in text for subject in SUBJECTS):
                continue
        if plan.title == '学校基本信息' and plan.school and not school_result_matches(plan.school, title):
            if not re.search(r'办学|创办|创建|建校|成立|始建|学校名录|公办|民办|一贯制|学校性质|教职工', snippet):
                continue
        if plan.subjects and not any(s in text for s in plan.subjects):
            continue
        grades = {_grade(v) for v in GRADE.findall(title) or GRADE.findall(text)}
        if plan.grade and plan.title != '区域考试情况':
            if (re.search(r'(?<!期)中考(?!试)', title) and plan.grade != '初三') or ('高考' in title and plan.grade != '高三'):
                continue
        if plan.grade and grades and plan.grade not in grades:
            continue
        trusted = trusted_host(plan.school, host)
        date = str(row.get('date') or '')[:100]
        years = [int(v) for v in re.findall(r'(?<!\d)20\d{2}(?!\d)', title or date)]
        if not years:
            years = [int(v) for v in re.findall(r'(?<!\d)20\d{2}(?!\d)', date or snippet)]
        latest = max(years, default=0)
        if latest > year or (latest and latest < year-2 and plan.title not in ('学校基本信息', '学生考勤制度')):
            continue
        if plan.title in ('历年升学情况', '招生政策', '特色班级') and not trusted:
            continue
        if plan.title == '历年升学情况' and not any(str(y) in text for y in range(year-2, year+1)):
            continue
        rank = (bool(row.get('registry')), trusted, bool(plan.grade and plan.grade in grades), latest >= year-2, latest,
                '学校介绍' in snippet or '办学' in snippet)
        source = dict(title=(title or plan.title)[:300], url=url, publisher=host, date=date,
                      summary='', topic=plan.title)
        candidates.append((rank, source, snippet))
    unique = {}
    for _, source, snippet in sorted(candidates, key=lambda item: item[0], reverse=True):
        unique.setdefault(source['url'].split('#')[0].rstrip('/'), (source, snippet))
    return list(unique.values())[:3]


def collect_sections(directions, candidates):
    """Preview links only. Keep pending/failed states separate from a lack of evidence."""
    sections = {}
    for plan, rows in zip(directions, candidates):
        section = sections.setdefault(plan.title, dict(title=plan.title, scope=plan.scope,
                                                       source=None, status='empty'))
        if isinstance(rows, list) and rows and not section['source']:
            section.update(scope=plan.scope, status='pending', source=rows[0][0])
        elif rows is None:
            section['status'] = 'pending'
        elif isinstance(rows, str) and section['status'] == 'empty':
            section['status'] = 'failed'
    return list(sections.values())


def usable_summary(summary):
    return bool(isinstance(summary, str) and summary.strip() and not _MISSING.search(summary) and not _NOISE.search(summary))


def _supported_summary(plan, summary, cited):
    if not isinstance(summary, str) or not 12 <= len(summary.strip()) <= 220:
        return False
    relevant = re.search(TOPICS[plan.title], summary)
    if plan.title == '学科教学特点' and not relevant:
        relevant = re.search(r'学生.{0,20}(?:运用|实践|探究|练习|讨论|设计|实验|训练)|实践活动|学习方式', summary)
    if (not usable_summary(summary) or not relevant
            or re.search(r'https?://|保录|包过|提分承诺|排名|[<>]', summary)):
        return False
    if plan.title == '学生考勤制度' and re.search(r'教职工|教师考勤|教师请假|员工|考场|考生|监考', summary):
        return False
    if plan.title == '学生考勤制度':
        content = ' '.join(snippet for _, snippet in cited)
        for scope in ('出操', '返校', '住宿', '离宿'):
            if scope in content and scope not in summary:
                return False
        years = set(re.findall(r'20\d{2}年', content))
        if years and str(datetime.now(timezone.utc).year) + '年' not in years and not any(year in summary for year in years):
            return False
    if plan.title == '学校考情' and (re.search(r'招生简章|分班|实验班|社团活动|录取分数线', summary)
            or not re.search(r'期中|期末|月考|试卷|考试|命题|学业质量|阶段(?:测试|检测|评价)', summary)):
        return False
    if plan.title in ('学校考情', '区域考试情况') and not _EXAM_DETAIL.search(summary):
        return False
    if plan.title in ('学校考情', '区域考试情况', '历年考试试卷') and _FILE_INFO.search(summary):
        return False
    if plan.grade and any(_grade(g) != plan.grade for g in GRADE.findall(summary)):
        return False
    if plan.subjects and not any(s in summary for s in plan.subjects):
        return False
    # Reject verbatim titles, copied paragraphs (even with punctuation changes) and invented figures.
    normalized = re.sub(r'\W', '', summary)
    evidence = ' '.join(f"{source['title']} {snippet} {source['date']}" for source, snippet in cited)
    if normalized in re.sub(r'\W', '', evidence):
        return False
    sentences = (re.sub(r'\W', '', part) for _, snippet in cited for part in re.split(r'[。！？]', snippet))
    if any(len(sentence) >= 16 and sentence in normalized for sentence in sentences):
        return False

    def figures(text):
        return set(re.findall(r'\d+(?:\.\d+)?%?', text.replace('％', '%')))

    return figures(summary) <= figures(evidence)


def _summary_text(value):
    if not isinstance(value, str):
        return ''
    # Drop a model's trailing disclaimer without weakening validation of the actual facts.
    return re.sub(r'[。；;](?:现有|公开|所给|相关|该)?(?:证据|资料|材料|来源|信息|网页|原文)'
                  r'(?:中)?(?:尚)?未(?:具体)?(?:说明|提供|提及|列明|明确|披露|公开)[^。]*。?\s*$', '。', value.strip())


async def _retry_profile(plan, rows):
    # Use one official entry for a second, narrower model pass. Never paste it as prose.
    official = next(((src, text) for src, text in rows
                     if src['title'] in ('宝山区教育局学校名录', plan.school + '办学信息')
                     and trusted_host(plan.school, src['publisher'])), None)
    if not official:
        return None
    source, content = official
    try:
        reply = await research_digest.ask_json(
            '用自己的话将给定学校的公开办学资料概括成一句话，写明学段、办学类型，'
            '如有名录年份请保留。不要复述标题或原句，不推断学校特色，不写任何缺失声明。'
            '仅返回 {"summary":"概括"}。',
            dict(school=plan.school, evidence=content, date=source['date']), timeout=6)
        summary = _summary_text(reply.get('summary'))
    except Exception:
        return None
    if _supported_summary(plan, summary, [official]):
        return summary, [official]
    return None


async def summarize_sections(directions, candidates):
    """Batch across topics, keeping references local to one direction and scope."""
    sections = collect_sections(directions, candidates)
    by_title = {section['title']: section for section in sections}
    groups, evidence = [], {}
    for plan, rows in zip(directions, candidates):
        if not isinstance(rows, list) or not rows:
            continue
        records = []
        for source, snippet in rows:
            key = len(evidence)
            evidence[key] = (plan, source, snippet)
            records.append(dict(id=key, title=source['title'], text=snippet,
                                publisher=source['publisher'], date=source['date']))
        groups.append(dict(topic=plan.title, scope=plan.scope, grade=plan.grade, subjects=plan.subjects,
                           focus=_GUIDANCE[plan.title], evidence=records))
    if not groups:
        return sections
    try:
        data = await research_digest.ask_json(
            '你是学校教育资料研究员。逐组核对正文与主题、学校或地区、年级学科是否一致。'
            '每组仅依据同组 evidence 正文，围绕 focus 合并互补事实，用自己的话写一到三句连贯、具体的概括，最多180字。'
            '明确写出学科名、考试或教学主题及有依据的适用范围。不要描述图片版、答案、音频、下载格式。保留有依据的年份，网页发布日期不能当考试年份。'
            '不要摘抄首段、拼接标题、编造数字、补充常识或给出销售建议。不得混用区域和校本资料。'
            '严格区分校级安排与具体学科，其他学校主办、目标学校仅参会的活动不能作为该校特点。'
            '不同学校或更名前后的资料不可直接拼接，沿革关系须有明确证据。教学特点要明确教学方法，单节课须标明是案例。'
            '优先整理目标学校。教育局名录中的校名、学段、年份为有效事实，须概括为学校基本信息。'
            '只有标题、缺少实质事实、内容冲突、导航、地名、广告、泛泛介绍或无关内容均跳过。'
            '有部分依据时只写有依据的部分，绝不追加“未提供”“暂无”等缺失说明，不把通用要求写成本校情况。'
            '各组独立作答，不重复结论。仅返回 {"items":[{"topic":"原主题","summary":"概括","source_ids":[0,1]}]}，'
            'source_ids 只列本组实际采用的证据编号。没有可概括内容则返回空数组。',
            dict(current_date=datetime.now(timezone.utc).date().isoformat(), groups=groups), timeout=15)
        items = data.get('items')
        if not isinstance(items, list):
            raise ValueError('Missing education summaries')
    except Exception:
        for section in sections:
            if section['source']:
                section.update(status='failed', source=None)
        return sections

    accepted = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        ids = item.get('source_ids')
        if not isinstance(ids, list) or not ids or any(type(i) is not int or i not in evidence for i in ids):
            continue
        plan = evidence[ids[0]][0]
        if item.get('topic') != plan.title or any(evidence[i][0] != plan for i in ids):
            continue
        cited = [evidence[i][1:] for i in dict.fromkeys(ids)]
        summary = _summary_text(item.get('summary'))
        if _supported_summary(plan, summary, cited):
            accepted.setdefault(plan, (summary.strip(), cited))
    for plan, rows in zip(directions, candidates):
        if plan.title == '学校基本信息' and plan.school and plan not in accepted and isinstance(rows, list):
            if retry := await _retry_profile(plan, rows):
                accepted[plan] = retry
    # Prefer school and subject-specific results over broader fallback groups.
    seen = set()
    for section in sections:
        if section['source']:
            section.update(status='empty', source=None)
    for plan in directions:
        section = by_title[plan.title]
        if plan not in accepted or section['source']:
            continue
        summary, cited = accepted[plan]
        if summary in seen:
            continue
        seen.add(summary)
        section.update(scope=plan.scope, status='found', synthesized=True, source=dict(cited[0][0], summary=summary),
                       references=[source for source, _ in cited[1:]])
    return sections
