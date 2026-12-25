"""Public school research. Only normalized school, place, grade and subjects enter topic queries."""
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import re
from urllib.parse import urlsplit

from app.services.school_context import (
    _stage, school_official_url, school_registry_entry, school_result_matches,
)

DISTRICTS = ('宝山区', '浦东新区', '徐汇区', '黄浦区', '静安区', '长宁区', '普陀区', '虹口区',
             '杨浦区', '闵行区', '嘉定区', '金山区', '松江区', '青浦区', '奉贤区', '崇明区')
PLACES = ('杨行镇招商花园城', '招商花园城', '淞滨路820号', '淞滨路', '美兰湖', '杨行镇', '杨行',
          '罗店镇', '月浦镇', '吴淞街道', '淞南镇', '大场镇', '顾村镇', '庙行镇', '罗泾镇', '高境镇')
SUBJECTS = ('数学', '英语', '语文', '物理', '化学', '生物', '地理', '历史', '政治', '科学', '道德与法治')
GRADES = ('一年级', '二年级', '三年级', '四年级', '五年级', '六年级', '初一', '初二', '初三', '高一', '高二', '高三')
GRADE = re.compile(r'(?:初|高)中?[一二三123](?:年级)?|(?:十二|十一|[一二三四五六七八九十]|1[012]|[1-9])年级')
TOPICS = {
    '学校基本信息': r'简介|概况|办学|校区|师资|创办|成立|学校名录|学校介绍|公办|民办|学校名单|学校地址',
    '学校考情': r'期中|期末|月考|校考|考情|考点|命题|考试分析|质量分析',
    '历年升学情况': r'升学|录取率|录取人数|毕业去向|中考成绩|高考成绩|录取情况|录取分数',
    '特色班级': r'特色班|实验班|创新班|重点班|分班|特色课程|特色项目',
    '区域考试情况': r'统考|一模|二模|学业质量|质量调研|期中|期末|学业水平|区考',
    '招生政策': r'招生|入学|对口|学区|录取政策',
    '学科教学特点': r'教学|教材|课程标准|课程安排|教学进度|教研|教学大纲',
    '历年考试试卷': r'试卷|真题|试题|模拟卷|样卷|题型',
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


def plan_education(school, context, grade, subject, product):
    location = area_hint(context)
    region = _region(school, location)
    place = location if not school and location in PLACES else ''
    focus = f'"{school}"' if school else ' '.join(filter(None, (region, place)))
    area = region or focus
    grade_match = GRADE.search(' '.join((grade, context)))
    year_group = _grade(grade.strip()) or (_grade(grade_match[0]) if grade_match else '')
    stage = _stage(year_group or grade) or _stage(context) or _stage(product)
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
        '学校考情': f'{focus} {learning} 期中 期末 考情 考点 命题难度 {recent}',
        '历年升学情况': f'{focus} {exam} 毕业去向 升学率 录取情况 {recent}',
        '特色班级': f'{focus} {stage_name} 特色班 实验班 分班 特色课程 {recent}',
        '区域考试情况': f'{district_course} 统考 期末 {tests}',
        '招生政策': f'{focus} {stage_name} 招生简章 入学政策 招生范围 教育局 {year}年',
        '学科教学特点': f'{focus} {learning} 教材版本 教学进度 教学重点 {recent}',
        '历年考试试卷': f'{focus} {learning} 期中 期末 试卷 真题 题型分析 {recent}',
    }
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


def _excerpt(snippet, title, topic):
    text = re.sub(r'[#*]{1,4}\s*', '', snippet).removeprefix(title).strip()
    if topic == '招生政策' and ('政策问答' in title or len(text) > 160 and '实施方案' in text):
        return title[:180]
    if topic == '学校基本信息' and '学校介绍' in text:
        text = text.split('学校介绍', 1)[1].strip()
    text = re.sub(r'资源详情.*?文档简介', '', text).strip()
    text = re.sub(r'\s*\|\s*', ' ', text)
    if topic in ('区域考试情况', '历年考试试卷') and re.search(r'资源类型|试卷|试题|解析版|答题纸', title):
        return title[:180]
    # Avoid dumping menus and unrelated passages from a search result.
    parts = re.split(r'(?<=[。｡！？])', text)
    match = next((i for i, t in enumerate(parts) if re.search(TOPICS[topic], t)), 0)
    excerpt = ''.join(parts[match:match + 2]) or title
    return excerpt[:160] + ('…' if len(excerpt) > 160 else '')


def collect_sections(directions, outcomes):
    sections = {}
    for plan, rows in zip(directions, outcomes):
        previous = sections.get(plan.title)
        if previous and previous['source']:
            continue
        pending = rows is None
        failed = isinstance(rows, str)
        source = None if failed or pending else select_source(plan, rows)
        if previous and not source:
            if pending or previous['status'] == 'pending':
                previous['status'] = 'pending'
            elif failed:
                previous['status'] = 'failed'
            continue
        sections[plan.title] = dict(title=plan.title, scope=plan.scope, source=source,
                                    status='found' if source else 'pending' if pending else 'failed' if failed else 'empty')
    return list(sections.values())


def select_source(plan, rows):
    """Pick one relevant excerpt per direction independently of the five-item AI digest."""
    best, score = None, ()
    year = datetime.now(timezone.utc).year
    for row in rows:
        title = str(row.get('title') or '').strip()
        snippet = ' '.join(str(row.get('snippet') or '').split())
        text = title + ' ' + snippet
        url = row.get('url') or row.get('link') or ''
        host = urlsplit(url).hostname
        if not snippet or not re.search(TOPICS[plan.title], text) or re.search(
                r'口碑|评价|投诉|避雷|保录|包过|招聘|补习班|广告|家长群|排名', text):
            continue
        if plan.school:
            if not school_result_matches(plan.school, text):
                continue
        elif not plan.region or plan.region.removesuffix('市') not in text:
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
        if latest > year or (latest and latest < year-2 and plan.title != '学校基本信息'):
            continue
        if plan.title in ('历年升学情况', '招生政策', '特色班级') and not trusted:
            continue
        if plan.title == '历年升学情况' and not any(str(y) in text for y in range(year-2, year+1)):
            continue
        rank = (trusted, bool(plan.grade and plan.grade in grades), latest >= year-2, latest,
                '学校介绍' in snippet or '办学' in snippet)
        if rank > score:
            score = rank
            best = dict(title=(title or plan.title)[:300], url=url, publisher=host, date=date,
                        summary=_excerpt(snippet, title, plan.title), topic=plan.title)
    return best
