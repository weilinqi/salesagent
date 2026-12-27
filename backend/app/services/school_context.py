"""Education-first school aliases, without guessing a campus from a prefix."""
import json
from pathlib import Path
from functools import lru_cache
import re
import unicodedata
from urllib.parse import urlsplit

# The initial aliases are supplied by users; canonical names are cross-checked
# against school/education-authority pages. Expand exact names, never prefixes.
SCHOOLS = (
    ("上海民办圣华紫竹双语学校", ("上海民办华二紫竹双语学校", "华二紫竹双语学校", "圣华紫竹双语学校"),
     "https://www.shzzbs.com/"),
    ("上海市松江二中", ("松二", "松江二中", "松江第二中学"), "https://www.sjez.com/"),
    ("上海大学附属宝山外国语学校", ("上宝外", "上大宝外", "宝外"),
     "https://school.bsedu.org.cn/Sdbw/"),
    ("上海市上海中学", ("上中", "上海中学"), "https://www.shs.cn/"),
    ("上海市建平中学", ("建平", "建平中学"), "https://www.jianping.com.cn/"),
    ("华东师范大学第二附属中学松江分校", ("华二松江", "华二松江分校", "华东师大二附中松江分校"),
     "https://www.songjiang.gov.cn/xwzx/001001/20220928/7e87a1c6-fb6d-4169-bd12-853e69582aa2.html"),
    ("复旦大学附属中学", ("复旦附中", "复附"), "https://www.fdfz.cn/"),
    ("上海外国语大学附属外国语学校松江云间中学", ("上外云间", "上外云间中学"),
     "https://www.songjiang.gov.cn/shsj_main/cb9cdb33-4c60-4647-8ebf-a49ca09a367c/f77b4dc3-dafe-4050-8391-885ece303736/上海外国语大学附属外国语学校松江云间中学2024年决算公开.pdf"),
    ("上海民办至德实验学校", ("至德", "至德实验学校"),
     "https://xxgk.shbsq.gov.cn/article.html?infoid=eec9b5be-5dc8-455f-85f5-62e4567b2d36"),
    ("上海市实验学校", ("上实", "市实验"), "https://www.ses.pudong-edu.sh.cn/web/shsy/"),
    ("上海师范大学附属宝山实验学校", ("上师宝师", "上师宝实"),
     "https://xxgk.shbsq.gov.cn/article.html?infoid=eec9b5be-5dc8-455f-85f5-62e4567b2d36"),
    ("华东师范大学附属宝山宝杨实验学校", ("杨行中学", "华东师范大学附属杨行中学"),
     "https://xxgk.shbsq.gov.cn/department.html?infoid=34e1ffe1-f062-45fa-a3ec-9b0266ff1dec"),
    ("上海市宝山区淞谊实验学校", ("淞谊中学", "宝教院实验", "宝教院实验学校"),
     "https://www.shanghai.gov.cn/bsqywjy/20250423/497250a7552b43c59fca0a904b1eee82.html"),
    ("上海市宝山实验学校分校", ("新世纪", "宝钢新世纪", "宝钢新世纪学校"),
     "https://www.shanghai.gov.cn/bsqywjy/20250423/497250a7552b43c59fca0a904b1eee82.html"),
    ("上海民办华曜宝山实验学校", ("华二初", "华二宝山实验", "华耀"),
     "https://www.hybssy.com/Portal/Home/Detail?cateID=a0548705-a07b-4f4d-acb2-f7076b524e88&infoId=78561861-6f77-4deb-a79c-210727699916"),
)


@lru_cache(maxsize=1)
def _registry():
    try:
        data = json.loads(Path(__file__).with_name('baoshan_schools.json').read_text(encoding='utf-8'))
        return {item['name']: {**item, 'source': item.get('source') or data['source'],
                               'published': item.get('published') or data['published']}
                for item in data['schools'] if not item['kind'].startswith('历史')}
    except (OSError, ValueError, KeyError):
        return {}


def school_registry_entry(value):
    return _registry().get(normalized_school(value))


@lru_cache(maxsize=1)
def _public_records():
    """Dated or institution-published school facts outside the Baoshan directory."""
    return json.loads(Path(__file__).with_name('shanghai_school_sources.json').read_text('utf-8'))


def school_evidence(school, topic):
    if topic == '学校基本信息':
        return [dict(title=school + '办学信息', url=r['url'], snippet=r['profile'])
                for r in _public_records()['schools'] if r['name'] == school]
    if topic == '学生考勤制度':
        return [dict(title=school + '学生请假规定', url=r['url'], snippet=r['content'])
                for r in _public_records()['attendance'] if r['name'] == school]
    return []


def _public_names(hint, context):
    stage = _stage(context)
    if re.search(r'[六6]年级', context) and '小学' not in context:
        stage = 'middle'
    return [r['name'] for r in _public_records()['schools']
            if hint in (r['name'], *r['aliases']) and (not stage or stage in r['stages'])]


def _stage(context):
    context = normalized_school(context)
    # The first explicit student-stage mention wins. Callers put the grade and
    # student notes before course names, which may describe a future stage.
    mention = re.search(r'高[一二三123]|高中|(?:10|11|12|十|十一|十二)年级|'
                        r'初[一二三123]|初中|[789七八九]年级|小学|[1-6一二三四五六]年级', context)
    if mention:
        value = mention.group()
        if re.fullmatch(r'高[一二三123]|高中|(?:10|11|12|十|十一|十二)年级', value):
            return 'high'
        if re.fullmatch(r'初[一二三123]|初中|[789七八九]年级', value):
            return 'middle'
        return 'primary'
    if re.fullmatch(r'1[0-2]|[1-9]', context):
        return 'high' if int(context) >= 10 else 'middle' if int(context) >= 7 else 'primary'
    return ''


def _stage_fits(candidate, context):
    stage = _stage(context)
    if not stage:
        return True
    if candidate == '上海民办圣华紫竹双语学校':
        return stage in ('primary', 'middle')
    if not school_official_url(candidate) and _public_names(candidate, ''):
        return bool(_public_names(candidate, context))
    entry = school_registry_entry(candidate)
    if entry:
        kind = entry['kind']
        if re.search(r'[六6]年级', context) and '小学' not in context:
            return kind in ('初级中学', '完全中学', '九年一贯制学校', '十二年一贯制学校')
        if stage == 'high':
            return kind in ('高级中学', '完全中学', '十二年一贯制学校')
        if stage == 'middle':
            return kind in ('初级中学', '完全中学', '九年一贯制学校', '十二年一贯制学校')
        return kind in ('小学', '九年一贯制学校', '十二年一贯制学校')
    if stage == 'high' and '小学' in candidate:
        return False
    if stage != 'primary' and '小学' in candidate:
        return False
    return not (stage == 'primary' and '高级中学' in candidate)


def _hint_related(hint, candidate):
    if hint == '华二紫竹' and candidate == '上海民办圣华紫竹双语学校':
        return True
    if candidate == school_search_name(hint) or candidate in _public_names(hint, ''):
        return True
    if candidate in _directory_candidates(hint, ''):
        return True
    core = re.sub(r'(中学|小学|学校|实验|附属|提高班|\d+班|的|近|（.*?）|\(.*?\))', '', hint)
    if len(core) < 2:
        return False
    if re.search('.*'.join(map(re.escape, core)), candidate):
        return True
    if hint == '上大' and candidate == '上海大学附属中学':
        return True
    # A one-character typo in a short name still requires overlap and a
    # registry-backed candidate; this covers 淞宜/淞谊 without inventing schools.
    return bool(school_registry_entry(candidate) and '淞宜' in core and '淞谊' in candidate)


def _directory_candidates(hint, context):
    if hint in ('宝山学校', '上海学校'):
        return []
    core = re.sub(r'（[^）]*）|\([^)]*\)|\s.*$|(?:\d+班|提高班|精英班|平行班|提高|的)$', '', hint)
    core = core.replace('淞宜', '淞谊').replace('华耀', '华曜')
    core = {'松宜': '淞谊', '松浦': '淞浦', '智德': '至德', '志德': '至德',
            '宝阳实验': '宝杨实验', '高竟一中': '高境第一中学', '海滨二中': '海滨第二中学',
            '宝山高静分校': '宝山实验学校高境分校', '月浦新民实验': '新民实验学校',
            '宝教院': '宝山区教育学院附属中学', '上大附中': '上海大学附属中学',
            '顾村科技': '顾村科技园学校', '宝山第一中心': '宝山区第一中心小学',
            '宝山双语': '附属宝山双语学校', '宝山教育学会学校': '教育学会宝山实验学校',
            '宝华二': '第二附属中学宝山校区', '宝山上师大实验': '上海师范大学附属宝山实验学校',
            '宝实验': '宝山实验学校', '宝山世外': '宝山区世外学校', '求真北': '求真中学北校',
            '同洲': '同洲模范学校', '宝山实验分校': '宝山实验学校分校',
            '宝华曜': '华曜宝山实验学校', '吴淞高中': '吴淞中学', '罗店高中': '附属宝山罗店中学',
            '罗店中学': '附属宝山罗店中学'}.get(core, core)
    if core == '上大' and _stage(context) == 'high':
        core = '上海大学附属中学'
    if core == '华曜' and _stage(context) == 'high':
        core = '宝山华曜高级中学'
    core = re.sub(r'(中学|小学|学校)$', '', core)
    if len(core) < 2:
        return []
    matches = [name for name in _registry() if core in name and _stage_fits(name, context)]
    def rank(full):
        local = re.sub(r'^上海(?:市|民办)?(?:宝山区)?', '', full)
        return (12 if local == core else 10 if local == core + '学校' or local == core + '中学' or local == core + '小学'
                else 6 if local.startswith(core) else 1)
    matches.sort(key=rank, reverse=True)
    # A generic fragment such as “实验” has no defensible single match.
    return matches[:3] if len(matches) <= 3 or matches and rank(matches[0]) >= 6 else []


def local_school_name(hint, context):
    """Bounded fallback for the background job when online disambiguation times out."""
    name = normalized_school(hint)
    if name == '华二紫竹' and _stage(context) in ('primary', 'middle'):
        return '上海民办圣华紫竹双语学校'
    if name in ('华耀', '华曜') and _stage(context) == 'high':
        return '上海市宝山华曜高级中学'
    known = school_search_name(name)
    if known != name or school_registry_entry(name) or school_official_url(name):
        return known
    public = _public_names(name, context)
    if len(public) == 1:
        return public[0]
    matches = _directory_candidates(name, context)
    if name in ('宝实验', '宝山实验') and '上海市宝山实验学校' in matches:
        return '上海市宝山实验学校'
    exact = [full for full in matches if re.sub(r'^上海(?:市|民办)?(?:宝山区)?', '', full) == name]
    if len(exact) == 1:
        return exact[0]
    if len(matches) == 1:
        return matches[0]
    return name if re.fullmatch(r'[\u4e00-\u9fff]{2,35}(?:中学|小学|学校|高中)', name) else ''


def school_needs_confirmation(hint, school, context):
    if not school or hint == school or school_search_name(hint) == school:
        return False
    if hint in ('宝实验', '宝山实验', '罗店中学') and local_school_name(hint, context) == school:
        return False
    return (len(_directory_candidates(hint, context)) > 1 or
            hint in ('上大附属', '上师附属', '宝山上师大', '顾村学校', '大宁学校',
                     '松宜', '松浦', '智德', '志德', '宝山高静分校', '高竟一中', '宝华耀') or
            hint == '上大' and _stage(context) != 'high')


def _authority(row):
    host = (urlsplit(str(row.get('url') or row.get('link') or '')).hostname or '').lower()
    return host.endswith(('.gov.cn', '.edu.cn', '.org.cn')) or host == 'school.bsedu.org.cn'


def normalized_school(value):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(value or ''))).strip()


@lru_cache(maxsize=256)
def local_spelling(name):
    """Only shorten a directory name when it still identifies one school."""
    if not school_registry_entry(name):
        return ''
    short = re.sub(r'^上海市(?:宝山区)?', '', name)
    if len(short) >= 4 and short != name and sum(short in full for full in _registry()) == 1:
        return short
    return ''


def clean_school_hint(value):
    """A CRM school cell can contain a call outcome, an address or a denial."""
    name = normalized_school(value).strip(':：,，、。')
    name = re.sub(r'^录音(?:有)?问(?:了)?', '', name)
    name = re.sub(r'(?:初[一二三123]|高[一二三123]|[一二三四五六七八九1-9]年级)$', '', name)
    if (not name or re.search(r'没.*问|忘记|录音|没听清|未问|未提|不知|不详|没有|不是|不在|不清楚|'
                               r'待确认|待核|待补|未知|老师|微信|电话|附近|那边|方向|读书|^住|对口|'
                               r'公办$|普高$|公校$|菜中|音问|哪|什么|目标|应该|如果|好一点|^私立小学$|^重点$|^市重$|^中心校$|^闸北学校$|'
                               r'^(?:宝山|静安)(?:区|高中|初中)?$|\d{6}', name)):
        return ''
    return name


@lru_cache(maxsize=1)
def _school_terms():
    terms = {name for name in _registry() if '幼' not in name}
    terms.update(term for row in _public_records()['schools'] for term in (row['name'], *row['aliases']))
    terms.update(local_spelling(full) for full in _registry() if '幼' not in full)
    terms.update(alias for full, aliases, _ in SCHOOLS for alias in (full, *aliases))
    terms.update('杨泰实验 杨泰 月浦实验 顾村实验 求真 宝山实验 求真北 交华 共富实验 杨行中心 行知实验 '
                 '行知外国语 淞谊 华曜 华耀 宝山世外 宝教院 吴淞实验 宝杨实验 宝山双语 上大附中'.split())
    return re.compile('|'.join(map(re.escape, sorted(filter(None, terms), key=lambda v: (-len(v), v)))))


def school_in_notes(text):
    """Only infer a single school from statements about the student's school."""
    names = set()
    for part in re.split(r'[，,。；;！？?!\n]', str(text or '')):
        part = part.strip()
        if not part or re.search(r'是不是|是否|不在|不是|附近|住在|对口|资源|工作室|我们这边|我们有|我们是|想考|目标|想上|保稳|想摇号|是保|交大附中、|的孩子来|的小朋友过来', part):
            continue
        hint = extract_school(part)
        if re.search(r'哪|什么|目标|想去|如果|应该', hint):
            hint = ''
        match = re.search(r'(?:就读于?|学校[：:]|孩子在|学生在|儿子在|女儿在|转入|考入)\s*'
                          r'([\u4e00-\u9fff]{2,36}?(?:中学|小学|学校|高中|[一二三四五六七八九十]中))', part)
        if match:
            hint = match[1]
        if not hint:
            for found in _school_terms().finditer(part):
                before, after = part[:found.start()], part[found.end():]
                if re.search(r'^(?:老师|教师|资源|校区|附校|附属|分校|过来|培训)', after):
                    continue
                if (re.search(r'就读于?$|孩子在$|朋友在$|学校是?$|说是$|^(\d{4})?$|[初高][一二三]是?$|孩子[也就]?是$', before)
                        or re.match(r'的(?:$|年级|孩子|学生)|读书|上学|平行班|实验班|[初高][一二三]', after)):
                    hint = found[0]
                    break
        if not hint:
            match = re.fullmatch(r'([\u4e00-\u9fff]{2,30}(?:中学|小学|学校))(?:[初高][一二三]|[一二三四五六七八九]年级)?', part)
            if match and not re.search(r'家长|目前|孩子|所在|咨询|考虑|想去|上课|我们|介绍|到校|知道|问|了解|准备|那个|哪个|什么', part):
                hint = match[1]
        hint = clean_school_hint(hint)
        if re.fullmatch(r'[\u4e00-\u9fff]{2,36}', hint) and not re.search(r'家长|妈妈|爸爸|先生|女士|老师|学生|小朋友', hint):
            names.add(hint)
    return next(iter(names)) if len(names) == 1 else ''


def school_aliases(value):
    name = normalized_school(value)
    for full, aliases, _ in SCHOOLS:
        if name in (full, *aliases):
            return list(dict.fromkeys((name, full, *aliases)))
    # Numbered schools have predictable spelling variants, but a shorter
    # nickname cannot safely be reverse-expanded without a city/full name.
    variants = [name] if name else []
    if short := local_spelling(name):
        variants.append(short)
    if re.search(r'中学|小学|学校|高中|[一二三四五六七八九十]中$', name):
        variants.append(re.sub(r'第([一二三四五六七八九十]+)中学', r'\1中', name))
        if name.startswith('上海市'):
            variants.append(name[3:])
    return list(dict.fromkeys(variants))


def school_search_name(value):
    name = normalized_school(value)
    return next((full for full, aliases, _ in SCHOOLS if name in (full, *aliases)), name)


def school_official_url(value):
    name = normalized_school(value)
    return next((url for full, aliases, url in SCHOOLS if name in (full, *aliases)), '')


def is_school(value):
    name = normalized_school(value)
    return any(name in (full, *aliases) for full, aliases, _ in SCHOOLS) or bool(re.search(r'学校|中学|小学|大学|高中|[一二三四五六七八九十]中$', name))


def school_result_matches(name, corpus):
    """Require school context and the requested entity, not a namesake firm."""
    text = normalized_school(corpus)
    if any(term in text for term in ('工商注册', '统一社会信用代码', '股票代码', '公司简介', '主营业务', '证券行情')):
        return False
    if not any(term in text for term in ('学校', '中学', '小学', '高中', '初中', '教育局', '教委', '师生', '校长', '招生')):
        return False
    aliases = school_aliases(name)
    # Once a school has been resolved, a bare two-character nickname is
    # insufficient evidence: it also appears in unrelated schools/firms.
    if any(name == full for full, _, _ in SCHOOLS):
        aliases = [name, *(alias for alias in aliases if len(alias) >= 4 and
            re.search(r"中学|学校|[一二三四五六七八九十]中$", alias))]
    # Preserve explicit branch qualifiers even when the parent name occurs.
    qualifiers = re.findall(r'(?:松江|浦东|青浦|徐汇|静安|临港|国际部|西校|北校|南校|实验)', normalized_school(name))
    if any(term not in text for term in qualifiers):
        return False
    for alias in aliases:
        for match in re.finditer(re.escape(alias), text):
            if alias != name and school_registry_entry(name) and name not in text:
                # A local spelling must not pick up a namesake in another city/district.
                prefix = text[max(0, match.start()-12):match.start()]
                if prefix.endswith(('市', '区', '县')) and not prefix.endswith(('上海市', '宝山区')):
                    continue
            following = text[match.end():match.end() + 12]
            # A school abbreviation immediately naming a company is not a
            # school result, even if that company sells education software.
            if re.match(r'(?:科技|实业|软件|贸易|有限|集团|公司|附属|附校|分校|国际|实验|东校|西校|南校|北校|松江|青浦|浦东|徐汇)', following):
                continue
            return True
    return False


def _source_school_names(title):
    """Take school names from a source title, never from a model guess alone."""
    names = []
    for part in re.split(r'[|｜—\-]', str(title or '')):
        part = normalized_school(part)
        part = re.sub(r'^(?:首页|学校概况|学校简介|关于我们)[:：]?', '', part)
        for match in re.finditer(r'[\u4e00-\u9fff]{2,40}?(?:学校|中学|小学|高中)', part):
            names.append(match.group())
    return list(dict.fromkeys(names))


async def resolve_school_name(value, search, context='', *, variants=None):
    """Ask MiniMax for ranked names, search the first guess, then verify fallbacks."""
    import asyncio
    name = normalized_school(value)
    if not 2 <= len(name) <= 50:
        return ''
    # Always ask for the canonical name and alternative spellings, including
    # when the input already looks complete. Authoritative matches take priority.
    local = local_school_name(name, context)
    registry = _registry()
    try:
        from app.services.research_digest import ask_json
        result = await ask_json(
            '你是中国教培行业的学校名称识别助手。先根据简称、年级和地区猜测最可能的正式学校全称，'
            '按概率从高到低返回最多3个候选。输入可能含错字、旧名、班级或地点；要识别学校本体。'
            '优先选给定教育局学校名录里的现存学校，年级须与办学学段一致。'
            '结合完整语境判断学段：初三或9年级通常是初中，高一或10年级是高中。'
            '“华二紫竹”有初中双语学校与高中校区两个可能；初中语境对应原上海民办华二紫竹双语学校，现名上海民办圣华紫竹双语学校。'
            '同名分校不确定时选本校。无法判断是否是学校时返回空列表。'
            '输入已是全称时仍核对名称，同时给出搜索该校资料时常见的简写，保留校区、学段限定。'
            '只返回 {"candidates":["全称1","全称2"],"aliases":["可检索简写"]}，候选是假设，后续会搜索核验。',
            {'school_hint': name, 'context': str(context)[:200],
             'baoshan_education_directory': [f"{key}（{item['kind']}）" for key, item in registry.items()]}, timeout=4)
    except Exception:
        result = {}
    if not isinstance(result, dict):
        result = {}
    if variants is not None and isinstance(result.get('aliases'), list):
        variants.extend(normalized_school(v) for v in result['aliases'][:3] if isinstance(v, str))
    if name in ('华耀', '华曜') and _stage(context) == 'high':
        return local
    if name in ('宝山学校', '上海学校', '宝山中心校'):
        return ''
    if name == '华二紫竹' and _stage(context) in ('primary', 'middle'):
        return local
    if school_registry_entry(name) or (school_official_url(name) and school_search_name(name) == name):
        return name
    if re.search(r'(?:市|区|县).*(?:中学|小学|学校|高中)$', name):
        return name
    if local and school_registry_entry(local) and (local_spelling(local) == name or
            (name == '罗店中学' and local.endswith(name)) or
            (name.endswith(('分校', '校区', '北校', '南校')) and _directory_candidates(name, context) == [local])):
        return local
    guesses = result.get('candidates', [])
    if not isinstance(guesses, list):
        guesses = []
    candidates = [normalized_school(x) for x in guesses[:3] if isinstance(x, str)]
    verified = school_search_name(name)
    if verified != name:
        candidates.append(verified)
    candidates.extend(_public_names(name, context))
    candidates.extend(_directory_candidates(name, context))
    candidates = [candidate for candidate in dict.fromkeys(candidates)
                  if 4 <= len(candidate) <= 70 and candidate != name and
                  re.search(r'中学|小学|学校|高中|大学|[一二三四五六七八九十]中$|中心校$', candidate)]
    search_slots = asyncio.Semaphore(3)

    async def search_candidate(candidate):
        try:
            async with search_slots:
                return await asyncio.wait_for(
                    search(f'"{candidate}" 学校 官网 教育局 公众号', 8), timeout=12)
        except Exception:
            return []

    # Search candidates together while retaining the model's priority order
    # for deciding which verified school name to accept.
    searches = {candidate: asyncio.create_task(search_candidate(candidate)) for candidate in candidates}
    try:
        for candidate in candidates:
            if name == '华二紫竹' and not _stage(context):
                continue
            fits = _stage_fits(candidate, context) and _hint_related(name, candidate)
            rows = await searches[candidate]
            # Search the model's first guess, then reject it when a documented
            # old-name relationship identifies a different current school.
            if not fits or verified != name and candidate != verified:
                continue
            for row in rows if isinstance(rows, list) else []:
                if not isinstance(row, dict):
                    continue
                official = (urlsplit(school_official_url(candidate)).hostname or '').lower()
                host = (urlsplit(str(row.get('url') or row.get('link') or '')).hostname or '').lower()
                if not _authority(row) and not (official and host == official):
                    continue
                title = str(row.get('title') or '')
                corpus = normalized_school(title + '。' + str(row.get('snippet') or ''))
                if candidate in corpus and school_result_matches(candidate, corpus):
                    return candidate
                # Search may reveal the school's official spelling or newer name.
                for part in re.split(r'[|｜—-]', title):
                    formal = normalized_school(part)
                    if (4 <= len(formal) <= 70 and formal.endswith(('学校', '中学', '小学', '高中'))
                            and _hint_related(name, formal) and _stage_fits(formal, context)
                            and school_result_matches(formal, corpus)):
                        return formal
            # The dated education authority directory itself is usable evidence
            # when the search provider returns nothing or omits that exact school.
            if candidate == verified and verified != name:
                return candidate
            if school_registry_entry(candidate) or candidate in _public_names(name, context):
                return candidate
    finally:
        for task in searches.values():
            if not task.done():
                task.cancel()
        await asyncio.gather(*searches.values(), return_exceptions=True)
    # Model candidates may miss an old name or a local school. Search the
    # supplied wording across public registries, school sites, and open web.
    # Social/Baidu results are discovery leads; a formal name still needs an
    # education authority, school/education domain, or known official site.
    queries = (
        f'"{name}" 学校 全称 更名 教育局 site:gov.cn',
        f'"{name}" 学校 简介 校区 site:edu.cn',
        f'"{name}" 学校 登记 site:moe.gov.cn',
        f'"{name}" 学校 官网 公众号 百度百科',
    )
    async def discover(query):
        try:
            return await asyncio.wait_for(search(query, 8), timeout=12)
        except Exception:
            return []
    for rows in await asyncio.gather(*(discover(query) for query in queries)):
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            url = str(row.get('url') or row.get('link') or '')
            host = (urlsplit(url).hostname or '').lower()
            title = str(row.get('title') or '')
            corpus = normalized_school(title + '。' + str(row.get('snippet') or ''))
            for formal in _source_school_names(title):
                official = (urlsplit(school_official_url(formal)).hostname or '').lower()
                if not (_authority(row) or official and host == official):
                    continue
                if (formal != name and _hint_related(name, formal) and _stage_fits(formal, context)
                        and school_result_matches(formal, corpus)
                        and not (name == '华二紫竹' and not _stage(context))):
                    return formal
    # A supplied complete school name is already a usable search anchor.
    # Do not substitute a guessed campus when no source confirms it.
    return name if re.fullmatch(r'[\u4e00-\u9fff]{2,35}(?:中学|小学|学校|高中)', name) else ''


def extract_school(text):
    """Recover explicit school labels or narrow customer/child study phrases."""
    text = str(text or '')
    match = re.search(r'(?:^|[\n；;，,])\s*(?:客户学校|就读学校|所在学校|毕业学校|学校)\s*[:：]\s*([^\n；;，,。]+)', text)
    if match and match.group(1).strip():
        return match.group(1).strip()[:200]
    match = re.search(r'(?:孩子|儿子|女儿|学生|客户)(?:目前|现在)?(?:就读于?|在)([^\n；;，,。]{2,50}?)(?:就读|读书|上学|读[高初一二三四五六七八九十]|的[高初一二三四五六七八九十])', text)
    if match:
        return match.group(1).strip()[:200]
    match = re.search(r'就读于([^\n；;，,。]{2,50}?)(?:的|[，,；;。\n]|$)', text)
    return match.group(1).strip()[:200] if match else ''
