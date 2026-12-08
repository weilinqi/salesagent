"""Education-first school aliases, without guessing a campus from a prefix."""
import re
import unicodedata
from urllib.parse import urlsplit

# The initial aliases are supplied by users; canonical names are cross-checked
# against school/education-authority pages. Expand exact names, never prefixes.
SCHOOLS = (
    ("上海市松江二中", ("松二", "松江二中", "松江第二中学"), "https://www.sjez.com/"),
    ("上海市上海中学", ("上中", "上海中学"), "https://www.shs.cn/"),
    ("上海市建平中学", ("建平", "建平中学"), "https://www.jianping.com.cn/"),
    ("华东师范大学第二附属中学松江分校", ("华二松江", "华二松江分校", "华东师大二附中松江分校"),
     "https://www.songjiang.gov.cn/xwzx/001001/20220928/7e87a1c6-fb6d-4169-bd12-853e69582aa2.html"),
    ("复旦大学附属中学", ("复旦附中", "复附"), "https://www.fdfz.cn/"),
)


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


async def resolve_school_name(value, search):
    """Resolve other abbreviations only from explicit authority alias evidence."""
    name = normalized_school(value)
    known = school_search_name(name)
    if known != name or is_school(name) or not 2 <= len(name) <= 12:
        return known
    try:
        import asyncio
        rows = await asyncio.wait_for(search(f'"{name}" 学校 简称 全称 教育局', 6), timeout=10)
    except Exception:
        return name
    candidates = set()
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        host = (urlsplit(str(row.get('url') or row.get('link') or '')).hostname or '').lower()
        if not (host.endswith('.gov.cn') or host.endswith('.edu.cn') or host.endswith('.sjedu.cn')):
            continue
        text = normalized_school(str(row.get('title', '')) + '。' + str(row.get('snippet', '')))
        pattern = r'([\u4e00-\u9fffA-Za-z0-9]{4,50}(?:中学|小学|学校|高中))[（(，,](?:下文|以下)?简称[“"「]?' + re.escape(name) + r'(?:[”"」）)，,。]|$)'
        match = re.search(pattern, text)
        if match:
            candidates.add(match.group(1))
    return next(iter(candidates)) if len(candidates) == 1 else name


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
