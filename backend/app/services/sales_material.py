"""Targeted public search and bounded, source-linked sales preparation PDFs."""
import asyncio
import json
import io
import re
from datetime import datetime, timezone
from html import escape
from urllib.parse import urlsplit
from typing import Literal
from pydantic import BaseModel, Field, HttpUrl
from app.services.preparation import PreparationProfile, LABELS, lookup_overview
from app.services.search import search_via_mcp, search_batch, SearchUnavailable
from app.services.research_digest import identify_roles, make_plans, summarize, entity_matches, entity_aliases
from app.services.education_research import (
    DISTRICTS, area_only, plan_education, reliable_figures, collect_sections, select_sources, summarize_sections,
    resolution_context, school_queries, usable_summary,
)
from app.services.school_context import clean_school_hint, school_in_notes, local_school_name, is_school, school_search_name, school_result_matches, resolve_school_name, school_official_url, school_registry_entry, school_evidence, school_needs_confirmation, _stage

_RESEARCH_IN_FLIGHT: dict[tuple, asyncio.Task[dict]] = {}
_RESEARCH_LISTENERS: dict[tuple, dict] = {}

class MaterialSource(BaseModel):
    title: str = Field(max_length=300)
    summary: str = Field(max_length=2000)
    url: HttpUrl
    date: str = Field(default='', max_length=100)
    publisher: str = Field(default='', max_length=200)
    topic: str = Field(default='', max_length=100)

class MaterialInsight(BaseModel):
    title: str = Field(max_length=60)
    summary: str = Field(max_length=220)
    caveat: str = Field(default='', max_length=300)
    sources: list[MaterialSource] = Field(min_length=1, max_length=12)

class EducationSection(BaseModel):
    title: str = Field(max_length=40)
    scope: str = Field(max_length=100)
    source: MaterialSource | None = None
    synthesized: bool = False  # Older saved sessions contain search excerpts only.
    references: list[MaterialSource] = Field(default_factory=list, max_length=2)
    status: Literal['found', 'empty', 'failed', 'pending']


class MaterialBackground(BaseModel):
    education_scope: str = Field(default='', max_length=300)
    education_sections: list[EducationSection] = Field(default_factory=list, max_length=9)
    roles: dict[str, str] = Field(default_factory=dict)
    insights: list[MaterialInsight] = Field(default_factory=list, max_length=5)
    digest_version: int = 0
    organization: str = Field(default='', max_length=1000)
    overview: MaterialSource | None = None
    sources: list[MaterialSource] = Field(default_factory=list, max_length=12)
    notice: str = Field(default='', max_length=1000)
    checked_at: str = Field(default='', max_length=100)
    gaps: list[str] = Field(default_factory=list, max_length=10)
    search_key: str = Field(default='', max_length=18000)
    basic_background: str = Field(default='', max_length=1200)
    price_comparison: dict = Field(default_factory=dict)

class MaterialRequest(BaseModel):
    profile: PreparationProfile
    background: MaterialBackground
    training_mode: Literal['full', 'rejection', 'price_objection', 'follow_up'] = 'full'

def search_key(organization, product, needs, target, school=''):
    values = (organization, product, needs, target, school) if school else (organization, product, needs, target)
    return '\n'.join(x.strip() for x in values)


def public_school_context(profile, mode='full'):
    notes = [profile.needs, profile.extras]
    if mode == 'follow_up' and not (profile.school or profile.organization):
        notes.extend(note for note in (profile.current_progress, profile.history_summary, profile.follow_up_expectation)
                     if re.search(r'学校|中学|小学|就读|读书|上学|附中|[一二三四五六七八九十]中', note))
    return ' '.join(value.strip() for value in notes if value.strip())[:3000]


def public_search_key(organization, product, subject, grade, mode, brand_a, brand_b, brand_c, aspect, school='', context=''):
    values = [organization, product, subject, grade, mode, brand_a, brand_b, brand_c, aspect]
    if school or context:
        values.append(school)
    if context:
        values.append(context)
    return "public:" + json.dumps([value.strip() for value in values], ensure_ascii=False)


def background_matches(body: MaterialRequest):
    p, background = body.profile, body.background
    if background.search_key.startswith("public:"):
        current = public_search_key(
            p.organization, p.product, p.subject, p.grade, body.training_mode,
            p.price_brand_a, p.price_brand_b, p.price_brand_c, p.price_comparison_aspect, p.school,
            public_school_context(p, body.training_mode))
        grade_only = public_search_key(
            p.organization, p.product, p.subject, p.grade, body.training_mode,
            p.price_brand_a, p.price_brand_b, p.price_brand_c, p.price_comparison_aspect, p.school,
            ' '.join(v.strip() for v in (p.needs, p.extras)
                     if re.fullmatch(r'(?:孩子)?(?:[初高][一二三123]|[一二三四五六七八九十0-9]{1,2}年级)', v.strip())))
        legacy = public_search_key(
            p.organization, p.product, p.subject, p.grade, body.training_mode,
            p.price_brand_a, p.price_brand_b, p.price_brand_c, p.price_comparison_aspect, p.school)
        return background.search_key in (current, grade_only, legacy)
    if not background.search_key:
        return background == MaterialBackground()
    return background.search_key == search_key(p.organization, p.product, p.needs, p.target, p.school)


def general_education_source(target='', needs='', product='', context=''):
    """A cited general source when school-specific web search is unavailable."""
    stage = _stage(' '.join((target, context, needs, product)))
    if stage in ('primary', 'middle'):
        return dict(title='教育部：义务教育课程方案和课程标准（2022年版）',
            summary='教育部公布的义务教育通用课程标准，可用于核对学段与学科学习要求；不代表该学校的教学安排。',
            url='https://www.moe.gov.cn/srcsite/A26/s8001/202204/t20220420_619921.html',
            date='2022-04-21', publisher='中华人民共和国教育部', topic='通用课程参考')
    if stage == 'high':
        return dict(title='教育部：普通高中课程方案和课程标准（2017年版2020年修订）',
            summary='教育部公布的普通高中通用课程标准，可用于核对学段与学科学习要求；不代表该学校的教学安排。',
            url='https://www.moe.gov.cn/srcsite/A26/s8001/202006/t20200603_462199.html',
            date='2020-06-03', publisher='中华人民共和国教育部', topic='通用课程参考')
    return None


def fallback_research(organization='', product='', needs='', target='', school='', school_context=''):
    sources = []
    school_name = school or organization
    if school_name == '华二紫竹' and _stage(' '.join((target, school_context, needs, product))) in ('primary', 'middle'):
        sources.append(dict(title='上海民办圣华紫竹双语学校官网',
            summary='学校官网说明其原名为上海民办华二紫竹双语学校，设有小学和初中学段。',
            url='https://www.shzzbs.com/', date='', publisher='学校官网', topic='机构背景'))
        school_name = '上海民办圣华紫竹双语学校'
    general = general_education_source(target, needs, product, school_context)
    if general:
        sources.append(general)
    subject = '；'.join(f'{label}：{value.strip()}' for label, value in (
        ('学校', school or organization), ('拟推荐课程', product), ('年级', target), ('学科', needs)) if value.strip())
    insights = [dict(title='可直接查阅的公开资料',
        summary='公开搜索暂不可用；已提供已知的学校官网或教育部通用课程来源，请核对原文。',
        caveat='通用课程标准不代表该校的具体教学安排。', sources=sources)] if sources else []
    overview = {key: sources[0][key] for key in ('title', 'summary', 'url')} if sources and sources[0]['topic'] == '机构背景' else None
    return dict(organization=school_name, overview=overview, roles={}, digest_version=1,
        sources=sources, insights=insights,
        gaps=['公开搜索暂不可用；已保留已填写信息与可用的公开来源。'],
        basic_background=('已填写信息：' + subject + '。学校事实尚未核实。')[:1200],
        checked_at=datetime.now(timezone.utc).isoformat(),
        search_key=search_key(organization, product, needs, target, school),
        price_comparison={}, notice='公开检索暂不可用；通用课程资料不代表学校或机构的具体安排。')


PRICE_PATTERN = re.compile(r'(?:¥|￥)\s*\d+(?:\.\d+)?(?:\s*元)?|\d+(?:\.\d+)?\s*(?:万元|元\s*/\s*(?:课时|小时|年|学期|期|月)|元|万)')


def extract_price_evidence(sources, topic, limit=4):
    evidence, seen = [], set()
    for source in sources:
        if not str(source.get('topic', '')).startswith(topic):
            continue
        summary = str(source.get('summary', ''))
        for match in PRICE_PATTERN.finditer(summary):
            price = match.group().strip()
            key = (price, source.get('url', ''))
            if key in seen:
                continue
            seen.add(key)
            start, end = max(0, match.start() - 45), min(len(summary), match.end() + 55)
            evidence.append({
                'price': price[:80],
                'snippet': summary[start:end].strip()[:180],
                'title': str(source.get('title', '价格来源'))[:200],
                'url': str(source.get('url', '')),
                'date': str(source.get('date', ''))[:100],
            })
            if len(evidence) >= limit:
                return evidence
    return evidence


def _price_insights(entries, market_reference, price_aspect):
    insights = []
    for entry in entries:
        evidence = entry.get('evidence') or []
        brand = entry.get('brand') or '未填写品牌'
        slot = entry.get('slot') or ''
        prices = list(dict.fromkeys(item.get('price') for item in evidence if item.get('price')))
        if prices:
            summary = f"{slot}｜{brand}：检索到明确价格 {'、'.join(prices[:6])}；比较方面为{price_aspect}。"
        else:
            summary = f"{slot}｜{brand}：暂未检索到明确金额，建议查看品牌官网、公众号或重新检索；不会自动补造。"
        insights.append({
            'title': f"{slot}品牌价格｜{brand}"[:60],
            'summary': summary[:220],
            'caveat': '价格来自公开检索摘要，具体班型、校区和有效期请核对来源原文。',
            'sources': [
                {'title': item.get('title', '价格来源'), 'summary': item.get('snippet', ''),
                 'url': item.get('url', ''), 'date': item.get('date', '')}
                for item in evidence if item.get('url')
            ],
        })
    if market_reference:
        prices = list(dict.fromkeys(item.get('price') for item in market_reference if item.get('price')))
        insights.append({
            'title': '行业市场参考价',
            'summary': f"检索到公开市场参考金额：{'、'.join(prices[:6])}；不代表 A/B 官方报价，比较方面为{price_aspect}。",
            'caveat': '市场参考价可能包含不同班型或地区，不能直接当作某品牌官方价格。',
            'sources': [
                {'title': item.get('title', '市场参考来源'), 'summary': item.get('snippet', ''),
                 'url': item.get('url', ''), 'date': item.get('date', '')}
                for item in market_reference if item.get('url')
            ],
        })
    return insights[:5]


def _school_insights(sources):
    return [
        {
            'title': str(source.get('title', '学校公开资料'))[:60],
            'summary': str(source.get('summary', '暂无可核验摘要'))[:220],
            'caveat': '来自公开检索摘要；学校官网、公众号和最新招生安排请以原文为准。',
            'sources': [source],
        }
        for source in sources
        if source.get('topic') == '机构背景'
    ][:5]

def entities(organization):
    return list(dict.fromkeys(x.strip() for x in re.split(r'[、,，;；\n]+', organization) if x.strip()))[:3]


def queries(organization, product, needs, target):
    subjects = [s for s in ('数学','英语','语文','物理','化学','生物') if s in product]
    grade = re.findall(r'高[一二三]|初[一二三]|[一二三四五六]年级', target + needs)
    scope = ' '.join(subjects) or product
    plans = []
    for organization in entities(organization):
        plans.append(('机构相关资料', f'"{organization}" {scope} {" ".join(grade)} 课程 教学 试题' if subjects else f'"{organization}" {scope} 业务 应用', organization, subjects))
        if subjects:
            plans.append(('课程与难度线索', f'"{organization}" {scope} {" ".join(grade)} 教材 教学进度 试卷 难度', organization, subjects))
    if product:
        plans.append(('产品资料', f'"{product}" {needs[:120]} 产品介绍 适用范围', product, []))
    return plans

async def research(organization='', product='', needs='', target='', training_mode='full',
                   price_brand_a='', price_brand_b='', price_brand_c='', price_comparison_aspect='', school='', *, admissions=False, progress=None, school_context='', on_sources=None):
    key = (asyncio.get_running_loop(), organization, product, needs, target, training_mode,
           price_brand_a, price_brand_b, price_brand_c, price_comparison_aspect, school, admissions, school_context)
    task = _RESEARCH_IN_FLIGHT.get(key)
    listeners = _RESEARCH_LISTENERS.setdefault(key, {})
    token = object()
    listeners[token] = (progress, on_sources)
    if task is None:
        def broadcast(index, *args):
            for pair in list(listeners.values()):
                if pair[index]:
                    pair[index](*args)

        async def run():
            # School verification, searches, overview and LLM synthesis share connections.
            async with search_batch():
                return await _research(organization, product, needs, target, training_mode,
                                       price_brand_a, price_brand_b, price_brand_c, price_comparison_aspect,
                                       school, admissions=admissions, school_context=school_context,
                                       progress=lambda *args: broadcast(0, *args),
                                       on_sources=lambda preview: broadcast(1, preview))

        task = asyncio.create_task(run())
        _RESEARCH_IN_FLIGHT[key] = task

        def finish(completed: asyncio.Task[dict]) -> None:
            if _RESEARCH_IN_FLIGHT.get(key) is completed:
                _RESEARCH_IN_FLIGHT.pop(key, None)
                _RESEARCH_LISTENERS.pop(key, None)
            try:
                completed.exception()
            except asyncio.CancelledError:
                pass

        task.add_done_callback(finish)
    try:
        # Each caller attaches its own search key to the result.
        return dict(await asyncio.shield(task))
    finally:
        listeners.pop(token, None)
        if not listeners and not task.done():
            _RESEARCH_IN_FLIGHT.pop(key, None)
            _RESEARCH_LISTENERS.pop(key, None)
            task.cancel()


async def _research(organization='', product='', needs='', target='', training_mode='full',
                    price_brand_a='', price_brand_b='', price_brand_c='', price_comparison_aspect='', school='', *, admissions=False, progress=None, school_context='', on_sources=None):
    def report(percent, stage):
        if progress is not None:
            progress(percent, stage)

    report(5, '正在用大模型推测学校全称并核对学段')
    supplied_organization = organization
    organization = school.strip() or organization
    if admissions or school:
        organization = clean_school_hint(organization)
    if admissions and area_only(organization) and not (school and organization in ('美兰湖', '杨行')):
        school_context = organization + ' ' + school_context
        organization = ''
    if not organization and (admissions or training_mode == 'follow_up'):
        organization = school_in_notes(school_context) or school_in_notes(needs)
    school_hint = organization
    school_request = admissions or bool(school) or (training_mode == 'follow_up' and bool(school_hint))
    variants = []
    # Resolve the school before building search plans. Short names such as 至德
    # do not contain 学校/中学 and otherwise get treated as companies.
    school_resolution_attempted = bool(school_request and organization)
    pre_resolved_school = ''
    if school_resolution_attempted:
        # Reserve time for topic searches and model synthesis.
        context = resolution_context(target, school_context, needs, product)
        try:
            pre_resolved_school = await asyncio.wait_for(
                resolve_school_name(organization, search_via_mcp, context=context, variants=variants), timeout=6)
        except asyncio.TimeoutError:
            pre_resolved_school = local_school_name(organization, context)
    if pre_resolved_school:
        organization = pre_resolved_school
    report(20, '已完成学校名称核验')

    price_aspect = price_comparison_aspect or '价格'
    if training_mode == 'price_objection':
        roles = {
            'seller': price_brand_a,
            'customer': organization,
            'product': product,
            'need': needs,
            'target': target,
        }
        grade = ' '.join(re.findall(r'初[一二三]|高[一二三]|[一二三四五六七八九]年级|小学|初中|高中', target + ' ' + product)[:1])
        price_plans = []
        brands = (
            ('A品牌价格资料', price_brand_a),
            ('B品牌价格资料', price_brand_b),
            ('C品牌价格资料', price_brand_c),
        )
        if organization:
            for alias in list(dict.fromkeys([school_search_name(organization), *entity_aliases(organization)]))[:3]:
                price_plans.append(('机构背景', f'"{alias}" 官网 学校简介 办学 教学', organization, []))
            price_plans.append(('机构背景', f'{organization} 公众号 学校新闻 校园 动态', organization, []))
        for label, brand in brands:
            if brand:
                price_plans.append((label, f'"{brand}" "{product[:100]}" {price_aspect[:100]} 官网 价格 收费', brand, []))
                price_plans.append((label, f'{brand} {product[:100]} {price_aspect[:100]} 公众号 收费标准 课时费', brand, []))
                subject = next((item for item in ('数学', '英语', '语文', '物理', '化学', '生物') if item in product), '')
                if subject:
                    price_plans.append((label, f'{brand} {grade} {subject} {product[:100]} 收费 课时费 价格', brand, []))
        if product:
            price_plans.append(('市场参考价', f'"{product[:100]}" {price_aspect[:100]} 市场 价格 区间 平台 公众号', product, []))
            price_plans.append(('市场参考价', f'{product[:100]} {grade} 收费标准 课时费 参考价', product, []))
        plan_priority = {'机构背景': -1, 'A品牌价格资料': 0, 'B品牌价格资料': 1, '市场参考价': 2, 'C品牌价格资料': 3}
        price_plans.sort(key=lambda plan: plan_priority.get(plan[0], 9))
        plans = price_plans
    else:
        if admissions:
            roles = dict(customer=organization, seller='', product=product, need=needs, target=target, subject=needs)
        else:
            roles = await identify_roles(organization, product, needs, target)
        if school_request:
            roles['customer'] = organization
        plans = make_plans(roles)
    education_customer = school_request or is_school(roles.get('customer')) or any(term in product + target for term in ('课程', '教培', '学生', '家长', '辅导', '年级'))
    resolved_school = roles.get('customer') or ''
    if education_customer and resolved_school:
        resolved_school = (pre_resolved_school if school_resolution_attempted else await resolve_school_name(
            resolved_school, search_via_mcp, context=' '.join((target, school_context, needs, product))))
        if resolved_school:
            plans = [(topic, query.replace(f'"{anchor}"', f'"{resolved_school}"') if anchor == roles.get('customer') else query, anchor, subjects)
                     for topic, query, anchor, subjects in plans]
        else:
            # A model guess without an authoritative match is not a search term.
            plans = [plan for plan in plans if plan[2] != roles.get('customer')]
            if school_hint:
                plans.append(('待核实学校线索',
                    f'"{school_hint}" 学校 教育局 学校名录 官网 公众号', '', []))
                plans.append(('待核实学校线索',
                    f'"{school_hint}" 学校 site:mp.weixin.qq.com', '', []))
                plans.append(('待核实学校线索',
                    f'"{school_hint}" 学校 site:baike.baidu.com', '', []))
    if education_customer and resolved_school:
        official_url = school_official_url(resolved_school)
        official_host = (urlsplit(official_url).hostname or '') if official_url else ''
        if official_host:
            plans.insert(0, ('机构背景',
                f'"{resolved_school}" site:{official_host} 学校 简介 办学',
                roles.get('customer') or resolved_school, []))
    directions, education_scope, exam_city = [], '', ''
    if school_request:
        directions, education_scope = plan_education(
            resolved_school, school_context, target, needs if admissions else '', product)
        if school_needs_confirmation(school_hint, resolved_school, resolution_context(target, school_context, needs, product)):
            education_scope = f'“{school_hint}”可能对应多所学校或存在错字，请核实校名和校区。' + education_scope
        region = directions[0].region
        exam_city = '上海' if region in DISTRICTS else region.removesuffix('市')
        if exam_city:
            plans = [(topic, f'{exam_city} {query}' if topic == '升学考试考查方向' else query, anchor, subjects)
                     for topic, query, anchor, subjects in plans]
        # The dedicated queries replace the generic school curriculum and social-feed searches.
        plans = [p for p in plans if p[0] not in ('课程大纲', '学校动态与公众号')]
        if resolved_school:
            plans = [p for p in plans if p[0] != '机构背景' or 'site:' in p[1]]
        if not resolved_school and school_hint:
            education_scope = '学校简称待核实。' + education_scope
            if training_mode == 'follow_up' and re.fullmatch(r'[\u4e00-\u9fffA-Za-z0-9]{2,40}', school_hint):
                # Search the supplied spelling too. Unverified leads can never
                # silently turn regional facts into findings about this school.
                discovery, _ = plan_education(school_hint, school_context, target, needs, product)
                plans.extend(('待核实学校线索', d.query, '', []) for d in discovery if d.school)
    supplements = school_queries(resolved_school, variants, directions) if directions and resolved_school else []
    queries = [p[1] for p in plans] + [d.query for d in directions] + supplements
    report(30, '正在检索学校和区域的 9 项资料' if directions else '正在检索公开资料')
    finished_searches = 0
    async def search(query):
        nonlocal finished_searches
        try:
            rows = await asyncio.wait_for(search_via_mcp(query, 10), 12)
            valid = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                url = row.get('url') or row.get('link') or ''
                if not isinstance(url, str) or '\\' in url or '%5c' in url.lower() or len(url) > 2083:
                    continue
                try:
                    parts = urlsplit(url)
                    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username:
                        continue
                    HttpUrl(url)
                    if directions and not reliable_figures(resolved_school, row):
                        continue
                except ValueError:
                    continue
                valid.append(row)
            return valid
        except SearchUnavailable as exc:
            return str(exc)
        except asyncio.TimeoutError:
            return '搜索超时，请稍后重试。'
        except Exception:
            return '搜索连接失败，请稍后重试。'
        finally:
            finished_searches += 1
            report(30 + int(50 * finished_searches / max(1, len(queries))),
                   f'已完成 {finished_searches}/{len(queries)} 项公开检索')
    candidates = [None] * len(directions)

    async def search_direction(index, direction):
        rows = await search(direction.query)
        candidates[index] = select_sources(direction, rows) if isinstance(rows, list) else rows
        if on_sources:
            partial_sections = collect_sections(directions, candidates)
            partial_sources = [section['source'] for section in partial_sections if section['source']]
            on_sources(dict(
                organization=resolved_school or organization, education_scope=education_scope,
                education_sections=partial_sections, sources=partial_sources,
                insights=[], digest_version=1, checked_at=datetime.now(timezone.utc).isoformat(),
                notice='资料陆续返回中，可先查看已找到的原文。'))
        return rows

    results = await asyncio.gather(
        *(search(p[1]) for p in plans),
        *(search_direction(i, direction) for i, direction in enumerate(directions)),
        *(search(query) for query in supplements))
    end = len(plans) + len(directions)
    outcomes, topic_rows = results[:len(plans)], results[len(plans):end]
    pool = []
    if supplements:
        # A school profile may include curriculum facts; a paper may document
        # the school's exam. Re-check each hit against each topic independently.
        pool = [row for d, hits in zip(directions, topic_rows) if d.school and isinstance(hits, list)
                for row in hits]
        pool.extend(row for hits in results[end:] if isinstance(hits, list) for row in hits)
        for i, direction in enumerate(directions):
            if direction.school:
                selected = select_sources(direction, pool)
                if selected:
                    candidates[i] = selected
    if directions and resolved_school:
        # Share the school profile query with the legacy overview and PDF pipeline.
        plans.append(('机构背景', directions[0].query, roles['customer'], []))
        outcomes.append(topic_rows[0])
    report(80, '正在核对来源')
    def school_source_rank(row):
        url = str(row.get('url') or row.get('link') or '')
        if '%5c' in url.lower() or '\\' in url:
            return -100
        host = (urlsplit(url).hostname or '').lower()
        official = (urlsplit(school_official_url(resolved_school)).hostname or '').lower() if resolved_school else ''
        score = (30 if official and (host == official or host.endswith('.' + official))
                 else 20 if host.endswith(('.gov.cn', '.edu.cn')) or host == 'school.bsedu.org.cn' else 10)
        title = str(row.get('title') or '')
        if title.strip() == resolved_school:
            score += 8
        if any(term in title for term in ('简介', '介绍', '概况', '章程', '学校概况')):
            score += 5
        if any(term in title for term in ('招聘', '预算', '决算', '录取名单')):
            score -= 6
        return score
    overview = None
    customer = roles.get('customer')
    if customer and resolved_school and training_mode != 'price_objection':
        background_rows = [row for plan, rows in zip(plans, outcomes)
                           if plan[0] == '机构背景' and isinstance(rows, list)
                           for row in rows if school_source_rank(row) >= 0]
        if education_customer:
            background_rows.sort(key=school_source_rank, reverse=True)
        overview = await lookup_overview(resolved_school if education_customer else customer, background_rows, school_context=education_customer)
    report(88, '正在整理可引用资料')
    sources, gaps, seen = [], [], set()
    if education_customer and roles.get('customer') and not resolved_school:
        gaps.append('学校简称未能核实为正式校名；已跳过学校专属检索，仍可参考通用课程和考试资料。')
    grades = set(re.findall(r'高[一二三]|初[一二三]|[一二三四五六]年级', target + needs))
    for plan, rows in zip(plans, outcomes):
        if isinstance(rows, list) and plan[0] == '机构背景' and education_customer:
            rows = sorted((row for row in rows if isinstance(row, dict)),
                          key=school_source_rank, reverse=True)
        found = 0
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict): continue
            if school_source_rank(row) < 0: continue
            title, summary = str(row.get('title','')), str(row.get('snippet',''))
            corpus = title + ' ' + summary
            school_plan = bool(roles.get('customer')) and education_customer and plan[2] == roles.get('customer')
            if school_plan and not school_result_matches(resolved_school, corpus):
                continue
            if plan[0] == '待核实学校线索' and not school_result_matches(school_hint, corpus):
                continue
            if plan[0] == '通用课程参考' and not any(t in corpus for t in ('课程标准', '教学大纲', '学习目标', '教育部', '教育委员会')): continue
            if plan[0] == '升学考试考查方向':
                if exam_city and exam_city not in corpus and not (
                        (urlsplit(row.get('url') or row.get('link')).hostname or '').endswith('.gov.cn')
                        and not re.search(r'[省市区县]', title)):
                    continue
                exam = '高考' if '高考' in plan[1] else '中考'
                if exam not in corpus or not any(t in corpus for t in ('考试范围', '考查', '命题', '课程标准', '考试说明', '考试大纲')):
                    continue
            if plan[0] == '机构背景' and not any(t in corpus for t in (
                '简介', '概况', '成立', '主营', '培养', '示范', '重点', '办学', '校史', '招生', '发展',
                '总部', '品牌', '上市', '门店', '经营', '规模', '集团', '业务', '餐饮', '火锅', '汽车',
                '新能源', '航空', '航线', '客运', '物流', '制造', '研发', '能源', '创办', '沿革', '学校介绍')): continue
            url = row.get('url') or row.get('link') or ''
            parts = urlsplit(url) if isinstance(url, str) else None
            if not parts or parts.scheme not in ('https','http') or not parts.hostname or not summary: continue
            # Exact supplied entity/product name; never accept a partial same-name match.
            if plan[2] and not school_plan and not entity_matches(plan[2], corpus): continue
            if plan[3] and not any(s in corpus for s in plan[3]): continue
            row_grades = set(re.findall(r'高[一二三]|初[一二三]|[一二三四五六]年级', corpus))
            # The entrance exam covers the whole school stage, not only the
            # student's current grade (e.g. 高一 still needs 高考 scope).
            if plan[0] not in ('产品资料', '课程衔接', '产品适配', '机构背景', '升学考试考查方向') and grades and row_grades and not grades.intersection(row_grades): continue
            if any(s in corpus for s in ('用户评价','产品评价','口碑','好评','差评','投诉','避雷')): continue
            canonical = url.split('#')[0].rstrip('/')
            if canonical in seen: continue
            seen.add(canonical); found += 1
            sources.append(dict(title=title[:300], summary=summary[:1200], url=url,
                date=str(row.get('date') or '')[:100], publisher=parts.hostname,
                topic=plan[0]))
            if found >= (1 if training_mode == 'price_objection' else (3 if len(plans) > 3 else 4)): break
        if not found:
            gaps.append(plan[0] + ('：' + rows if isinstance(rows, str) else '：暂无同时匹配关键词的公开资料。'))
    # A dated education bureau directory is a school-specific public source.
    # It supplies name and school stage when the search API omits the listing.
    if education_customer and resolved_school and not any(
            source.get('topic') == '机构背景' for source in sources):
        entry = school_registry_entry(resolved_school)
        if entry:
            source = dict(title='宝山区教育局学校名录',
                summary=f"宝山区教育局{entry['published'][:4]}年学校名录列有{resolved_school}，办学层次为{entry['kind']}。名单日期为{entry['published']}，近期安排以学校或教育局最新公告为准。",
                url=entry['source'], date=entry['published'], publisher='宝山区教育局', topic='机构背景')
            sources.insert(0, source)
            if overview is None:
                overview = {key: source[key] for key in ('title', 'summary', 'url')}
            gaps = [gap for gap in gaps if not gap.startswith('机构背景：')]
        elif resolved_school == '上海民办圣华紫竹双语学校':
            source = dict(title='上海民办圣华紫竹双语学校官网',
                summary='学校官网说明其原名为上海民办华二紫竹双语学校，设有小学和初中学段。',
                url='https://www.shzzbs.com/', date='', publisher='学校官网', topic='机构背景')
            sources.insert(0, source)
            if overview is None:
                overview = {key: source[key] for key in ('title', 'summary', 'url')}
            gaps = [gap for gap in gaps if not gap.startswith('机构背景：')]
    if directions and resolved_school:
        # Always include the authority's dated entry, even when an SEO page
        # already qualified as an organization source. It is evidence for the model.
        profiles = [dict(source, snippet=source['summary']) for source in sources
                    if source['topic'] == '机构背景']
        entry = school_registry_entry(resolved_school)
        if entry:
            profiles.append(dict(title='宝山区教育局学校名录', registry=True,
                                 url=entry['source'], date=entry['published'],
                                 snippet=f"上海市宝山区教育局学校名录（{entry['published']}）"
                                         f" 学校名称：{resolved_school} 办学层次：{entry['kind']}"))
        profiles.extend(school_evidence(resolved_school, '学校基本信息'))
        for i, direction in enumerate(directions):
            if direction.school and direction.title == '学生考勤制度':
                extra = school_evidence(resolved_school, direction.title)
                if extra:
                    candidates[i] = select_sources(direction, extra + pool)
        selected = select_sources(directions[0], profiles + pool)
        if selected:
            candidates[0] = selected
    if education_customer and (not resolved_school or not sources):
        general = general_education_source(target, needs, product, school_context)
        if general and not any(source['topic'] == '通用课程参考' for source in sources):
            sources.insert(0, general)
    if any(s in product for s in ('数学','英语','语文','物理','化学','生物')):
        gaps.append('课程难度需核对课程或试题原文；不能根据学校名气或检索摘要推断。')
    # Run the school topic synthesis alongside the optional general digest. Do not
    # recycle rejected school snippets in the supplementary school/price panel.
    report(92, '正在使用大模型核对来源并概括资料')
    verified_sources = [s for s in sources if s['topic'] != '待核实学校线索'
                        and not (directions and s['topic'] in ('机构背景', '相关业务与需求'))]
    if training_mode == 'price_objection':
        sections = await summarize_sections(directions, candidates)
    else:
        if verified_sources and on_sources and not directions:
            on_sources(dict(organization=resolved_school or organization, overview=overview,
                            sources=verified_sources[:12], digest_version=1,
                            insights=[dict(title='已找到的公开来源', summary='可先打开原文，核对适用年级和课程范围。',
                                           sources=verified_sources[:4])],
                            checked_at=datetime.now(timezone.utc).isoformat(),
                            notice='公开来源仅供参考，请以原文为准。'))
        sections, insights = await asyncio.gather(
            summarize_sections(directions, candidates), summarize(roles, verified_sources[:12]))
    education = dict(education_scope=education_scope, education_sections=sections)
    if sections:
        # The practice persona and topic generator also consume overview and sources.
        # Keep link metadata for unselected school pages, without feeding the raw text back in.
        overview = sections[0]['source'] if resolved_school else None
        sources = [dict(s, summary=overview['summary'] if overview and s['url'] == overview['url'] else '')
                   if s['topic'] in ('机构背景', '相关业务与需求') else s for s in sources]
        existing_urls = {s['url'] for s in sources}
        extras = []
        for section in sections:
            source = section['source']
            if not source or source['url'] in existing_urls:
                continue
            existing_urls.add(source['url'])
            extras.append(dict(source, topic=(section['scope'] + ' · ' + section['title'])[:100]))
        if training_mode == 'price_objection':
            sources.extend(extras)
        else:
            sources = extras + sources
    price_comparison = {}
    if training_mode == 'price_objection':
        entries = []
        for slot, brand, topic in (
            ('A', price_brand_a, 'A品牌价格资料'),
            ('B', price_brand_b, 'B品牌价格资料'),
            ('C', price_brand_c, 'C品牌价格资料'),
        ):
            if brand:
                entries.append({'slot': slot, 'brand': brand, 'evidence': extract_price_evidence(sources, topic)})
        market_reference = extract_price_evidence(sources, '市场参考价')
        price_comparison = {
            'aspect': price_aspect,
            'entries': entries,
            'market_reference': market_reference,
            'organized': [item['summary'] for item in _price_insights(entries, market_reference, price_aspect)],
            'notice': '已按 A/B 品牌分别整理明确出现的金额；单位不一致时不自动计算差价，未出现的品牌价格不会由模型补造。',
        }
        school_sources = [source for source in sources if source.get('topic') == '机构背景']
        insights = [] if sections else _school_insights(school_sources)
        if not school_sources:
            gaps.append('学校背景：暂未检索到可核验的公开资料，请检查学校全称或重新检索。')
    else:
        if verified_sources and not insights and not sections:
            insights = [dict(title='可直接查阅的公开资料',
                summary='大模型暂未完成可靠概括；以下是已找到的原文来源，请按适用年级和地区核对。',
                caveat='仅展示来源，不推断学校或课程事实。', sources=verified_sources[:4])]
        leads = [source for source in sources if source['topic'] == '待核实学校线索'][:3]
        if leads and len(insights) < 5:
            insights.append(dict(title='待核实学校线索',
                summary='以下公开网页提到了输入的学校名称，但尚不能确认其正式校名或学段。请打开原文核对。',
                caveat='仅供查找线索，不作为已核实的学校事实。', sources=leads))
    report(98, '正在完成资料整理')
    if sources and not insights and not sections:
        gaps.append('已检索到资料，但暂未完成可靠概括，请重试；未将零散摘要充作整理结果。')
    return dict(**education, organization=resolved_school or roles.get('customer') or organization, overview=overview,
        roles=roles, insights=insights, digest_version=1, sources=sources[:12], gaps=list(dict.fromkeys(gaps))[:10],
        basic_background=('公开资料尚未提供可核验的机构背景时，当前已知情景信息为：' +
            '；'.join(f'{label}：{value.strip()}' for label, value in (
                ('学校／校区' if admissions else '机构/公司', organization), ('拟推荐课程' if admissions else '产品或服务', product),
                ('年级' if admissions else '对象身份', target), ('学科' if admissions else '需求与场景', needs))
                if value and value.strip()) +
            '。以上仅为使用者填写内容，不代表已核实的机构事实。'),
        checked_at=datetime.now(timezone.utc).isoformat(), search_key=search_key(supplied_organization,product,needs,target,school),
        price_comparison=price_comparison,
        notice='围绕客户机构、产品和需求整合，最多5个方面；依据公开检索摘要，未逐篇核实原文。各条保留出处，适用范围及最新安排请以原文为准。')

def render_material(body: MaterialRequest):
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from app.services.report_pdf import _register_chinese_font
    font = _register_chinese_font()
    if font == 'Helvetica':
        raise ValueError('未找到可用的中文字体，请安装中文字体后重试。')
    style = ParagraphStyle('Material', fontName=font, fontSize=10, leading=17, wordWrap='CJK', spaceAfter=8)
    heading = ParagraphStyle('Heading', parent=style, fontSize=15, leading=23, spaceBefore=12)
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, rightMargin=42, leftMargin=42, topMargin=42, bottomMargin=42, title='销售准备资料')
    story = [Paragraph('销售准备资料', heading)]
    def para(text): return Paragraph(escape(str(text)).replace('\n','<br/>'), style)
    # Keep unfinished searches and empty headings out of saved practice materials.
    education = body.background.education_sections
    school_report = bool(education) or body.training_mode == 'follow_up'
    ready = [section for section in education
             if section.status == 'found' and section.synthesized and section.source and usable_summary(section.source.summary)]
    insights = body.background.insights
    if school_report:
        insights = [item for item in insights if usable_summary(item.summary) and item.title not in (
            '已找到的公开来源', '可直接查阅的公开资料', '待核实学校线索')]
    has_public = not school_report or bool(ready or insights)
    if has_public and body.background.checked_at:
        story.append(para('公开资料查询时间：' + body.background.checked_at))
    from app.services.sales_suggestions import fallback_suggestions
    p = body.profile
    story.append(Paragraph('对练速查', heading))
    story.append(para(f'{p.product} ｜ {p.target} ｜ 目标：{p.goal}'))
    cue = {'price_objection': p.price_concern, 'follow_up': p.current_progress or p.history_summary,
           'rejection': p.preferences}.get(body.training_mode, p.needs or p.preferences)
    if cue:
        story.append(para('已知线索：' + cue[:100] + ('…' if len(cue) > 100 else '')))
    focus = {
        'price_objection': '能复述客户的比较标准，并指出哪项费用还需要核实。',
        'rejection': '先征求继续沟通的许可。对方明确拒绝时礼貌结束，不再追问。',
        'follow_up': '确认上次沟通后的一项变化，并确认是否需要再次联系。',
    }.get(body.training_mode, '请客户举一个具体例子，复述需求并请对方确认，再讨论下一步。')
    from app.services.books import should_pause_contact
    if not should_pause_contact(p.model_dump()):
        story.append(para('练完自查：' + focus))
        story.append(para('根据对方回应选一句，等对方说完再追问。'))
        for item in fallback_suggestions(body):
            story.append(para(f"【{item['title']}】{item['speech']}"))
    story.append(Paragraph('一、用户确认的信息', heading))
    profile_values = body.profile.model_dump()
    display_labels = dict(LABELS)
    display_labels.update(target='沟通对象身份', organization='就读学校／校区', needs='学习情况与需求',
                          preferences='家长或学生顾虑', goal='本次沟通目标')
    display_keys = ['customer_name', 'target', 'student_name', 'grade', 'organization', 'subject', 'needs',
                    'enrolled_course', 'current_progress', 'enrollment_intent', 'preferences', 'history_summary',
                    'last_contact', 'next_step', 'product', 'goal', 'extras']
    display_keys = [key for key in display_keys if profile_values[key]]
    for key in display_keys:
        story.append(para(display_labels[key] + '：' + (profile_values[key] or '未填写')))
    if body.training_mode == 'price_objection':
        story.append(Paragraph('二、价格异议准备', heading))
        story.append(para('A 品牌：' + (body.profile.price_brand_a or '未填写')))
        story.append(para('B 品牌：' + (body.profile.price_brand_b or '未填写')))
        if body.profile.price_brand_c:
            story.append(para('C 品牌：' + body.profile.price_brand_c))
        story.append(para('价格比较方面：' + (body.profile.price_comparison_aspect or '未填写')))
        story.append(para('客户的具体价格顾虑：' + (body.profile.price_concern or '未填写')))
        story.append(para('先分别核对 A、B（以及 C）在同一产品/班型和同一价格比较方面上的公开价格，再比较；无法直接比较时不得强行计算差价。'))
        comparison = body.background.price_comparison or {}
        for entry in comparison.get('entries', []) if isinstance(comparison, dict) else []:
            if not isinstance(entry, dict):
                continue
            evidence = entry.get('evidence') if isinstance(entry.get('evidence'), list) else []
            story.append(para(f"{entry.get('slot', '')} 品牌｜{entry.get('brand', '')}"))
            if not evidence:
                story.append(para('未在检索摘要中找到明确金额，需手动核对或补充手动参考价。'))
            for item in evidence[:4]:
                if not isinstance(item, dict):
                    continue
                story.append(para('价格证据：' + str(item.get('price', '')) + '｜' + str(item.get('snippet', ''))))
                source_url = str(item.get('url', ''))
                if source_url:
                    story.append(Paragraph('<link href="' + escape(source_url, quote=True) + '" color="blue">来源：' + escape(str(item.get('title', '价格来源'))) + '</link>', style))
                else:
                    story.append(para('来源：' + str(item.get('title', '客户填写')) + '（未外部核验）'))
        market = comparison.get('market_reference') if isinstance(comparison, dict) else []
        if isinstance(market, list) and market:
            story.append(para('行业市场参考（不等于 A/B 官方报价）'))
            for item in market[:4]:
                if isinstance(item, dict):
                    story.append(para(str(item.get('price', '')) + '｜' + str(item.get('snippet', ''))))
        if isinstance(comparison, dict) and comparison.get('notice'):
            story.append(para(comparison['notice']))
        story.append(para('优先使用用户确认信息和下方带来源的公开资料；没有来源的报价、折扣、竞品价格和优惠必须标为待核实。'))
        story.append(para('可准备的角度：费用构成、总成本、适用方案、可验证案例、付款条件和下一步确认。'))
        story.append(para('本资料不会自动推荐降价，也不能把公开检索摘要当成客户预算或竞品报价。'))
    if has_public:
        story.append(Paragraph(('三' if body.training_mode == 'price_objection' else '二') + '、公开检索资料', heading))
    if has_public and (school_report or body.background.digest_version):
        if ready:
            story.append(para('学校与区域考情｜' + body.background.education_scope))
            for section in ready:
                label = f'{section.title}｜{section.scope}'
                story.append(para(label + ' · ' + section.source.summary))
                for source in [section.source, *section.references]:
                    link = '｜'.join(filter(None, (source.title, source.publisher, source.date)))
                    story.append(Paragraph('<link href="' + escape(str(source.url), quote=True) + '" color="blue">' + escape(link) + '</link>', style))
            story.append(para('以上内容由大模型根据公开检索资料概括。区域资料仅供参考，升学数据和政策请核对原文及适用年份。'))
        if body.background.overview and not school_report:
            story.append(para('机构背景｜' + body.background.overview.title))
            story.append(para(body.background.overview.summary))
            story.append(Paragraph('<link href="' + escape(str(body.background.overview.url), quote=True) + '" color="blue">查看机构背景来源</link>', style))
        elif body.background.basic_background and not school_report:
            story.append(para(body.background.basic_background))
        if not body.background.insights and not school_report:
            story.append(para('暂无可靠的整合结果，请查看下方核实说明。'))
        for i, item in enumerate(insights, 1):
            story.append(para(f'{i}. {item.title}'))
            story.append(para(item.summary))

            for source in item.sources:
                label = '｜'.join(filter(None, (source.title, source.date)))
                story.append(Paragraph('<link href="' + escape(str(source.url), quote=True) + '" color="blue">' + escape(label) + '</link>', style))
            story.append(Spacer(1, 8))
    elif has_public:
        rows = ([body.background.overview] if body.background.overview else []) + body.background.sources
        if not rows:
            story.append(para('本次检索暂无可引用的公开资料。' if body.background.search_key else '本次仅使用已填写的资料，尚未检索公开来源。'))
        for i, row in enumerate(rows, 1):
            story.append(para(f'{i}. {row.topic or "背景概况"}｜{row.title}'))
            story.append(para(row.summary))
            story.append(para(f'来源：{row.publisher or urlsplit(str(row.url)).hostname}｜发布日期：{row.date or "未提供"}'))
            story.append(Paragraph('<link href="' + escape(str(row.url), quote=True) + '" color="blue">查看来源原文</link>', style))
            story.append(Spacer(1,8))
    if not school_report:
        for gap in body.background.gaps:
            if any(word in gap for word in ('失败', '超时', '重试', '未完成', '不可用')):
                story.append(para(gap))
    if has_public:
        story.append(para('信息可能不准确或存在时效差异，请仔细甄别，并以来源原文及机构最新公布的信息为准。'))
    def footer(canvas, document):
        canvas.setFont(font,9); canvas.drawRightString(A4[0]-42,22,f'第 {document.page} 页')
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    return out.getvalue()
