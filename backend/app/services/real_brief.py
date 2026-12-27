"""Evidence-linked industry briefs. Unavailable AI leaves a readable source list."""
import logging
import re
from datetime import datetime, timezone, timedelta

from app.services.news_fetcher import fetch_industry_news
from app.services.research_digest import ask_json

log = logging.getLogger(__name__)
_PROMPT = """你是销售团队的行业新闻编辑。输入是近期带日期的公开来源。
逐条用自己的话写简短事实摘要。教育培训优先提炼招生政策、考试时间和适用地区、年级，
只有明确提到变化时才说有变化。不得用新闻发布日期推断考试或政策日期。
只用同编号的标题和摘要。只有标题的条目不要拓展事实或编写摘要。
从有实质事实的条目中选择最多三条，分别给出一个销售员能直接问客户的具体问题，
关联客户可能需要核对的事项，不推断意向，不承诺结果，不将建议写作新闻事实。
不输出网址、空话或缺失提示。仅返回 JSON 对象
{"items":[{"id":0,"summary":"一句概括","question":"可选的客户问题？"}]}。"""


def _supported(value, evidence, limit):
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not 6 <= len(text) <= limit or re.search(r"https?://|暂无|无法核实|保录|保过|保证提分|[<>]", text):
        return ""
    figures = lambda s: set(re.findall(r"\d+(?:\.\d+)?%?", s.replace("％", "%")))
    return text if figures(text) <= figures(evidence) else ""


async def generate_real_brief(industry: str, keywords: str | None = None,
                              max_news: int = 8, hours: int = 48) -> dict:
    rows = await fetch_industry_news(industry, keywords, hours=hours, max_items=max_news)
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    items = [dict(row, summary="") for row in rows]
    evidence = {i: dict(id=i, title=row["title"], source=row["source"],
                        excerpt=row.get("raw_excerpt", "")[:500])
                for i, row in enumerate(rows) if row.get("raw_excerpt", "").strip()}
    takeaways = []
    if evidence:
        try:
            payload = await ask_json(_PROMPT, dict(industry=industry, sources=list(evidence.values())), timeout=18)
            answers = payload.get("items", [])
        except Exception as exc:
            log.warning("Brief synthesis unavailable (%s)", type(exc).__name__)
            answers = []
        for answer in answers if isinstance(answers, list) else []:
            i = answer.get("id") if isinstance(answer, dict) else None
            if type(i) is not int or i not in evidence or items[i]["summary"]:
                continue
            item = evidence[i]
            facts = item["title"] + " " + item["excerpt"]
            summary = _supported(answer.get("summary"), facts, 150)
            if not summary or summary in facts or item["excerpt"] in summary:
                continue
            items[i]["summary"] = summary
            question = _supported(answer.get("question"), facts, 90)
            if question and question.endswith(("？", "?")) and len(takeaways) < 3:
                takeaways.append(f"第 {i + 1} 条 · {question}")

    highlights = [item["summary"] for item in items if item["summary"]][:3]
    return dict(title=f"{industry} 行业动态（{today}）", industry=industry, keywords=keywords or "",
                summary="\n".join(highlights), items=items, key_takeaways=takeaways,
                news_count=len(items), brief_date=today)
