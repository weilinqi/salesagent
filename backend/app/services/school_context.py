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
    entry = school_registry_entry(candidate)
    if entry:
        kind = entry['kind']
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
    if candidate == school_search_name(hint):
        return True
    simplified = re.sub(r'^(上海市?|上海民办|华东师范大学|上海大学|上海师范大学|上海外国语大学)', '', candidate)
    core = re.sub(r'(中学|小学|学校|实验|附属|提高班|\d+班|的|近|（.*?）|\(.*?\))', '', hint)
    if len(core) < 2:
        return False
    if re.search('.*'.join(map(re.escape, core)), candidate):
        return True
    if candidate in _directory_candidates(hint, ''):
        return True
    # A one-character typo in a short name still requires overlap and a
    # registry-backed candidate; this covers 淞宜/淞谊 without inventing schools.
    return bool(school_registry_entry(candidate) and '淞宜' in core and '淞谊' in candidate)


def _directory_candidates(hint, context):
    core = re.sub(r'（[^）]*）|\([^)]*\)|\s.*$|(?:\d+班|提高班|精英班|平行班|提高|的)$', '', hint)
    core = core.replace('淞宜', '淞谊').replace('华耀', '华曜')
    core = re.sub(r'(中学|小学|学校)$', '', core)
    if len(core) < 2:
        return []
    matches = [name for name in _registry() if core in name and _stage_fits(name, context)]
    def rank(full):
        local = re.sub(r'^上海(?:市|民办)?(?:宝山区)?', '', full)
        return (10 if local == core + '学校' or local == core + '中学' or local == core + '小学'
                else 6 if local.startswith(core) else 1)
    matches.sort(key=rank, reverse=True)
    # A generic fragment such as “实验” has no defensible single match.
    return matches[:3] if len(matches) <= 3 or matches and rank(matches[0]) >= 6 else []


def local_school_name(hint, context):
    """Bounded fallback for the background job when online disambiguation times out."""
    name = normalized_school(hint)
    known = school_search_name(name)
    if known != name:
        return known
    matches = _directory_candidates(name, context)
    exact = [full for full in matches if re.sub(r'^上海(?:市|民办)?(?:宝山区)?', '', full) == name]
    if len(exact) == 1:
        return exact[0]
    return matches[0] if len(matches) == 1 else ''


def _authority(row):
    host = (urlsplit(str(row.get('url') or row.get('link') or '')).hostname or '').lower()
    return host.endswith(('.gov.cn', '.edu.cn', '.org.cn')) or host == 'school.bsedu.org.cn'


def normalized_school(value):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(value or ''))).strip()


def school_aliases(value):
    name = normalized_school(value)
    for full, aliases, _ in SCHOOLS:
        if name in (full, *aliases):
            return list(dict.fromkeys((name, full, *aliases)))
    # Numbered schools have predictable spelling variants, but a shorter
    # nickname cannot safely be reverse-expanded without a city/full name.
    variants = [name] if name else []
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


async def resolve_school_name(value, search, context=''):
    """Ask MiniMax for ranked names, search the first guess, then verify fallbacks."""
    import asyncio
    name = normalized_school(value)
    if not 2 <= len(name) <= 50:
        return ''
    if name == '华二紫竹' and _stage(context) in ('primary', 'middle'):
        # The school publishes its former name and nine-year structure. A
        # grade 7–9 context identifies this school without a slow model call.
        return '上海民办圣华紫竹双语学校'
    if school_registry_entry(name) or any(name == full for full, _, _ in SCHOOLS):
        return name
    if re.search(r'(?:市|区|县).*(?:中学|小学|学校|高中)$', name):
        return name
    # An exact local name (without the city/district prefix) needs no remote guess.
    local = local_school_name(name, context)
    if local and school_registry_entry(local) and re.sub(r'^上海(?:市|民办)?(?:宝山区)?', '', local) == name:
        return local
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
            '只返回 {"candidates":["全称1","全称2"]}；候选是假设，后续会搜索核验。',
            {'school_hint': name, 'context': str(context)[:200],
             'baoshan_education_directory': [f"{key}（{item['kind']}）" for key, item in registry.items()]}, 18)
    except Exception:
        result = {}
    guesses = result.get('candidates', []) if isinstance(result, dict) else []
    if not isinstance(guesses, list):
        guesses = []
    candidates = [normalized_school(x) for x in guesses[:3] if isinstance(x, str)]
    verified = school_search_name(name)
    if name == '华二紫竹' and _stage(context) in ('primary', 'middle'):
        # The school's own site documents this former name. Do not expand the
        # ambiguous nickname without a matching school stage.
        verified = '上海民办圣华紫竹双语学校'
    if verified != name:
        candidates.append(verified)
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
            if school_registry_entry(candidate):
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
    return ''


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
