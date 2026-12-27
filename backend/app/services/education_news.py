"""Dated Shanghai education bulletins. Network requests use fixed official hosts."""
import asyncio
import time
from datetime import datetime, timezone, timedelta
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from app.services.search import search_batch, search_via_mcp

LOCAL = timezone(timedelta(hours=8))
PORTALS = {
    "教育部": "https://www.moe.gov.cn/jyb_xwfb/gzdt_gzdt/",
    "上海市教委": "https://edu.sh.gov.cn/xxgk2_zxxxgk/",
    "上海市教育考试院": "https://www.shmeea.edu.cn/page/08000/index.html",
}
DISTRICTS = dict(zip(
    "宝山 浦东 黄浦 徐汇 长宁 静安 普陀 虹口 杨浦 闵行 嘉定 金山 松江 青浦 奉贤 崇明".split(),
    "bsq pdxq hpq xhq cnq jaq ptq hkq ypq mhq jdq jsq sjq qpq fxq cmq".split(),
))
DATE = re.compile(r"(?<!\d)(20\d\d)[./年-]?(\d{1,2})[./月-]?(\d{1,2})(?!\d)")
TOPIC = re.compile(r"教育|学校|中学|小学|考试|考生|招生|学籍|入学|录取|中考|高考|校历|学生|课程|培训|幼儿园|教师|学区|学费|高校|报名|学业|学科|升学|教学|研考")


def _published(text):
    match = DATE.search(text or "")
    if not match:
        return None
    try:
        dt = datetime(*map(int, match.groups()), tzinfo=LOCAL)
    except ValueError:
        return None
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _item(source, title, link, date, excerpt=""):
    title = " ".join(title.split())
    if not date or len(title) < 6 or not TOPIC.search(title):
        return None
    return dict(title=title[:200], url=link, source=source, source_level="L1",
                published_at=date, raw_excerpt=excerpt[:500])


def parse_bulletins(source, url, html):
    soup = BeautifulSoup(html, "html.parser")
    items = []
    for anchor in soup.select("a[href]"):
        link = urljoin(url, anchor["href"])
        parts = urlsplit(link)
        if parts.scheme != "https" or parts.netloc != urlsplit(url).netloc:
            continue
        title = anchor.get("title") or anchor.get_text(" ", strip=True)
        # Use the date of this entry only. Never borrow dates from neighbouring links.
        row = anchor.find_parent(["li", "tr", "dd"])
        date = _published(parts.path)
        if not date and row and len(row.select("a[href]")) == 1:
            date = _published(row.get_text(" ", strip=True).replace(anchor.get_text(" ", strip=True), ""))
        item = _item(source, title, link, date)
        if item:
            items.append(item)
    return items


async def _official_page(client, source, url):
    response = await client.get(url, timeout=6)
    response.raise_for_status()
    return parse_bulletins(source, url, response.content.decode("utf-8", errors="replace"))


# The same public lookups can serve several subscribers and empty-result retries.
_INDEX_CACHE = {}


async def _indexed(source, domain, topic, today):
    # Only fixed public queries are sent to search, never a subscriber's free text.
    query = f"site:{domain} {topic} {today:%Y年%m月} 最新公告"
    cached = _INDEX_CACHE.get(query)
    if cached and time.monotonic() < cached[0]:
        return cached[1]
    rows = await search_via_mcp(query, 10)
    items = []
    for row in rows:
        link = row.get("url", "")
        parts = urlsplit(link)
        host = parts.hostname or ""
        if parts.scheme != "https" or not (host == domain or host.endswith("." + domain)):
            continue
        title = row.get("title", "")
        publisher = source
        if domain == "gov.cn":
            if not (host == "shanghai.gov.cn" or host.endswith(".shanghai.gov.cn")
                    or "上海" in title or "上海市" in row.get("snippet", "") or host.endswith(".shbsq.gov.cn")):
                continue
            if not any(d + "区" in title or d == "浦东" and "浦东新区" in title for d in DISTRICTS):
                continue
            if not re.search(r"教育局|招生|入学|中考|义务教育", title):
                continue
            publisher = "上海区级教育公告"
        date = _published(parts.path) or _published(row.get("date"))
        item = _item(publisher, title, link, date, row.get("snippet", ""))
        if item:
            items.append(item)
    if len(_INDEX_CACHE) >= 64:
        _INDEX_CACHE.pop(next(iter(_INDEX_CACHE)))
    _INDEX_CACHE[query] = (time.monotonic() + 3 * 3600, items)
    return items


async def _education_channel(client):
    response = await client.get("https://www.chinanews.com/edu/", timeout=6)
    response.raise_for_status()
    soup = BeautifulSoup(response.content.decode("utf-8", errors="replace"), "html.parser")
    rows = []
    for a in soup.select("a[href]"):
        link = urljoin(str(response.url), a["href"])
        parts = urlsplit(link)
        if parts.scheme != "https" or parts.netloc not in ("www.chinanews.com", "www.chinanews.com.cn"):
            continue
        title = (a.select_one(".p1") or a).get_text(" ", strip=True)
        item = _item("中新网教育", title, link, _published(parts.path))
        if item:
            item["source_level"] = "L2"
            rows.append(item)
    return rows


async def _add_excerpt(client, item):
    """Only follow whitelisted plaintext article URLs. Keep the link if extraction fails."""
    parts = urlsplit(item["url"])
    trusted = {urlsplit(url).netloc for url in PORTALS.values()}
    trusted.update(("www.shanghai.gov.cn", "www.chinanews.com", "www.chinanews.com.cn"))
    if (item.get("raw_excerpt") or parts.scheme != "https" or parts.netloc not in trusted
            or not parts.path.lower().endswith((".htm", ".html", ".shtml"))):
        return
    try:
        async with client.stream("GET", item["url"], timeout=5, follow_redirects=False) as response:
            response.raise_for_status()
            if "html" not in response.headers.get("content-type", "").lower():
                return
            content = bytearray()
            async for block in response.aiter_bytes():
                content.extend(block)
                if len(content) > 1500000:
                    return
        soup = BeautifulSoup(content.decode("utf-8", errors="replace"), "html.parser")
        main = soup.select_one("article, .TRS_Editor, #ivs_content, #content, .content, .left_zw, .article-content")
        if main:
            paragraphs = [p.get_text(" ", strip=True) for p in main.select("p")]
            item["raw_excerpt"] = " ".join(p for p in paragraphs if len(p) >= 15)[:500]
    except Exception:
        return


async def education_news(client, keywords, hours):
    today = datetime.now(LOCAL)
    selected = [d for d in DISTRICTS if d in keywords] or ["宝山"]
    pages = dict(PORTALS)
    for district in selected:
        code = DISTRICTS[district]
        pages[district + " · 上海市政府"] = f"https://www.shanghai.gov.cn/{code}ywjy/index.html"
    results = await asyncio.gather(*(_official_page(client, source, url)
                                     for source, url in pages.items()), return_exceptions=True)
    items = [item for group in results if isinstance(group, list) for item in group]
    cutoff = (today - timedelta(hours=hours)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not any(item["published_at"] >= cutoff for item in items):
        lookups = [(source, urlsplit(url).hostname.removeprefix("www."), source + " 教育 通知")
                   for source, url in PORTALS.items()]
        lookups.append(("上海区级教育公告", "gov.cn", "上海市 " + " ".join(selected) + " 区教育局 招生 政策"))
        async with search_batch():
            indexed = await asyncio.gather(*(_indexed(*args, today) for args in lookups),
                                           return_exceptions=True)
        items.extend(item for group in indexed if isinstance(group, list) for item in group)
    try:
        items.extend(await _education_channel(client))
    except Exception:
        pass  # A single unavailable channel must not discard the other sources.
    recent = {v["url"]: dict(v) for v in items if v["published_at"] >= cutoff}
    candidates = sorted(recent.values(), key=lambda v: (v["source_level"] == "L1", v["published_at"]),
                        reverse=True)
    await asyncio.gather(*(_add_excerpt(client, item) for item in candidates[:8]))
    return candidates
