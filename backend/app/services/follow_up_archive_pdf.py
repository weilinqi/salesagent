"""Customer follow-up archive PDF renderer.

The document deliberately only contains information that is already stored in
the customer table or in completed practice sessions.  This keeps an archive
useful for handover without presenting generated assumptions as history.
"""
from __future__ import annotations

import io
import re
from datetime import datetime
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import urlsplit

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.education_research import usable_summary
from app.services.report_pdf import _register_chinese_font, _styles


MAX_ARCHIVE_SOURCES = 4
MAX_SOURCE_SUMMARY_CHARS = 170
GENERIC_SOURCE_TERMS = {
    "客户", "家长", "学生", "学校", "机构", "课程", "教育", "学习", "培训", "服务", "方案",
    "资料", "信息", "沟通", "回访", "需求", "最新", "公开", "相关", "内容",
}
SUBJECT_OR_STAGE_TERMS = (
    "语文", "数学", "英语", "物理", "化学", "生物", "历史", "地理", "政治", "科学",
    "小学", "初中", "高中", "高一", "高二", "高三", "中考", "高考", "小升初",
)


def _text(value: Any) -> str:
    return str(value or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")


def _heading(styles: dict, value: str):
    return Paragraph(value, styles["h2"])


def _paragraph(styles: dict, value: Any):
    return Paragraph(_text(value) or "—", styles["body"])


def _key_value_table(styles: dict, values: list[tuple[str, Any]]) -> Table:
    font = _register_chinese_font()
    rows = [
        [Paragraph(f"<b>{_text(label)}</b>", styles["small"]), _paragraph(styles, value)]
        for label, value in values
        if value not in (None, "")
    ] or [[Paragraph("<b>客户信息</b>", styles["small"]), _paragraph(styles, "暂无可展示信息")]]
    table = Table(rows, colWidths=[3.2 * cm, 13.2 * cm], repeatRows=0)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EFF6FF")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#DCE6F2")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTNAME", (0, 0), (-1, -1), font),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return table


def _bullets(styles: dict, values: list[Any], empty: str | list[Any]) -> list:
    clean = [str(value).strip() for value in values if str(value or "").strip()]
    fallback = empty if isinstance(empty, list) else [empty]
    return [_paragraph(styles, f"- {value}") for value in (clean or fallback)]


def _plain(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _source_title_key(source: dict[str, Any]) -> str:
    """A comparison key that ignores punctuation, dates and common suffixes."""
    title = _plain(source.get("title")).casefold()
    title = re.sub(r"(?:\d{4}年?|20\d{2}[\-/]?)", "", title)
    title = re.sub(r"[\W_]+", "", title)
    return title.replace("更新版", "").replace("最新版", "").replace("官方", "")


def _source_url_key(source: dict[str, Any]) -> str:
    url = _plain(source.get("url"))
    if not url:
        return ""
    parsed = urlsplit(url)
    return f"{parsed.netloc.casefold()}{parsed.path.rstrip('/').casefold()}"


def _source_reference(source: dict[str, Any]) -> str:
    publisher = _plain(source.get("publisher"))
    if publisher:
        return publisher
    url = _plain(source.get("url"))
    return urlsplit(url).netloc.removeprefix("www.") if url else "公开资料"


def _compact_summary(value: Any, limit: int = MAX_SOURCE_SUMMARY_CHARS) -> str:
    text = _plain(value)
    if not text:
        return ""
    first_sentence = re.split(r"(?<=[。！？；])\s*|\n+", text, maxsplit=1)[0].strip()
    candidate = first_sentence or text
    return candidate if len(candidate) <= limit else f"{candidate[:limit - 1].rstrip()}…"


def _context_keywords(customer: dict[str, Any], sessions: list[dict[str, Any]]) -> list[str]:
    """Extract only useful, customer-specific search terms for source ranking."""
    profile = customer.get("profile") or {}
    values = [
        customer.get("subject"), profile.get("organization"), profile.get("needs"),
        profile.get("history_summary"), profile.get("current_progress"),
        profile.get("follow_up_expectation"),
    ]
    for session in sessions:
        item = session.get("profile") or {}
        values.extend((item.get("product"), item.get("target"), item.get("history_summary"),
                       item.get("current_progress"), item.get("follow_up_expectation"), item.get("goal")))

    seen: set[str] = set()
    keywords: list[str] = []
    for raw in values:
        for term in re.split(r"[、，,；;。.!！？?？/／|｜\n]+", _plain(raw)):
            term = term.strip()
            if 2 <= len(term) <= 28 and term not in GENERIC_SOURCE_TERMS and term not in seen:
                seen.add(term)
                keywords.append(term)
        compact = _plain(raw)
        for term in SUBJECT_OR_STAGE_TERMS:
            if term in compact and term not in seen:
                seen.add(term)
                keywords.append(term)
    return keywords


def _is_generic_curriculum_source(source: dict[str, Any]) -> bool:
    title = _source_title_key(source)
    return any(marker in title for marker in ("课程标准", "教学大纲", "课程大纲", "百度百科", "百科"))


def _source_cluster_key(source: dict[str, Any]) -> str:
    """Group versions of the same page and generic standards by subject."""
    url_key = _source_url_key(source)
    if url_key:
        return f"url:{url_key}"
    title_key = _source_title_key(source)
    if _is_generic_curriculum_source(source):
        subject = next((term for term in SUBJECT_OR_STAGE_TERMS if term in title_key), "通用")
        return f"curriculum:{subject}"
    return f"title:{title_key}"


def _similar_source(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if _source_cluster_key(left) == _source_cluster_key(right):
        return True
    left_title, right_title = _source_title_key(left), _source_title_key(right)
    # Syndicated pages can have different URLs. Only merge close titles, so
    # separate topics sharing a broad subject are not collapsed together.
    return bool(left_title and right_title) and (
        left_title == right_title or (
            min(len(left_title), len(right_title)) >= 8
            and SequenceMatcher(None, left_title, right_title).ratio() >= 0.85
        )
    )


def _source_relevance(source: dict[str, Any], keywords: list[str]) -> int:
    title = " ".join((_plain(source.get("title")), _plain(source.get("topic")))).casefold()
    summary = _plain(source.get("summary")).casefold()
    score = 0
    for term in keywords:
        normalized = term.casefold()
        if normalized in title:
            score += 3
        elif normalized in summary:
            score += 1
    # Broad curriculum pages are useful only as a last resort; they should not
    # crowd out material that matches the customer's specific stage or need.
    if _is_generic_curriculum_source(source):
        score -= 3
    return score


def _select_relevant_sources(
    customer: dict[str, Any], sessions: list[dict[str, Any]], sources: list[dict[str, Any]],
    allow_unmatched: bool = False,
) -> list[dict[str, Any]]:
    """Keep a concise, de-duplicated and customer-relevant source list.

    Search results are often near-duplicates or broad curriculum pages. The
    PDF is a follow-up aid, so it keeps at most four grouped sources and only
    displays a short summary rather than a scraped full document.
    """
    keywords = _context_keywords(customer, sessions)
    grouped: list[list[dict[str, Any]]] = []
    for source in sources:
        if not isinstance(source, dict) or not _plain(source.get("title")):
            continue
        group = next((items for items in grouped if _similar_source(items[0], source)), None)
        if group is None:
            grouped.append([source])
        else:
            group.append(source)

    candidates: list[dict[str, Any]] = []
    for group in grouped:
        ranked = sorted(group, key=lambda item: _source_relevance(item, keywords), reverse=True)
        best = ranked[0]
        score = _source_relevance(best, keywords)
        summaries: list[str] = []
        for item in ranked:
            summary = _plain(item.get("summary")) if item.get("synthesized") else _compact_summary(item.get("summary"))
            if summary and not any(SequenceMatcher(None, summary, saved).ratio() >= 0.8 for saved in summaries):
                summaries.append(summary)
        summary_text = "；".join(item.rstrip("。；") for item in summaries[:2])
        if len(summary_text) > MAX_SOURCE_SUMMARY_CHARS:
            summary_text = summary_text[:MAX_SOURCE_SUMMARY_CHARS - 1].rstrip() + "…"
        candidates.append({
            "title": _plain(best.get("title")),
            "summary": summary_text,
            "reference": _source_reference(best),
            "merged_count": len(group),
            "score": score,
        })

    candidates.sort(key=lambda item: (item["score"], item["merged_count"], len(item["summary"])), reverse=True)
    has_specific_match = any(item["score"] >= 3 for item in candidates)
    filtered = [item for item in candidates if item["score"] >= (2 if has_specific_match else 1)]
    # A saved search may use a short customer alias (for example "上宝外")
    # while official source titles use the full school name. Never turn an
    # existing search into "no results" merely because those names differ.
    if not filtered and allow_unmatched:
        filtered = candidates
    return filtered[:MAX_ARCHIVE_SOURCES]


def has_practice_exchange(messages: list[dict[str, Any]]) -> bool:
    """A greeting, cancelled startup or error notice is not a practice exchange."""
    salesperson_spoke = False
    for message in messages:
        text = _plain(message.get("content"))
        if not text or text.startswith(("[系统", "【系统", "你好，请稍等", "抱歉，我现在无法回答")):
            continue
        if re.sub(r"[^\w]", "", text) in {"你好", "您好", "喂", "测试", "谢谢", "再见", "好的", "嗯", "啊"}:
            continue
        role = message.get("role")
        if role in ("user", "human"):
            salesperson_spoke = True
        elif role in ("ai", "assistant") and salesperson_spoke:
            return True
    return False


def render_follow_up_archive_pdf(
    customer: dict[str, Any],
    sessions: list[dict[str, Any]],
    preparations: list[dict[str, Any]] | None = None,
) -> bytes:
    """Render one consolidated PDF for a customer table record.

    Completed sessions create a historical ``回访纪要``.  A customer without
    completed sessions receives a clearly labelled ``回访建议`` with reusable
    information-search prompts and call bubbles instead of fictional history.
    """
    styles = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, rightMargin=1.7 * cm, leftMargin=1.7 * cm,
        topMargin=1.5 * cm, bottomMargin=1.5 * cm,
        title="客户回访纪要" if sessions else "客户回访建议",
    )
    has_history = bool(sessions)
    name = customer.get("name") or "未命名客户"
    customer_profile = customer.get("profile") or {}
    material_contexts = [*(preparations or []), *sessions]
    all_sources: list[dict[str, Any]] = []
    for item in material_contexts:
        background = item.get("background") or {}
        if background.get("education_sections"):
            # Use the same topic and model synthesis as the preparation PDF. Raw
            # sources can include discarded snippets and provisional links.
            for section in background["education_sections"]:
                if not isinstance(section, dict) or section.get("status") != "found" or not section.get("synthesized"):
                    continue
                source = section.get("source")
                if isinstance(source, dict) and usable_summary(source.get("summary")):
                    refs = [source, *(section.get("references") or [])]
                    publishers = dict.fromkeys(_source_reference(ref) for ref in refs if isinstance(ref, dict))
                    all_sources.append(dict(source, synthesized=True, publisher="、".join(publishers),
                                            title=f"{section.get('title')}｜{section.get('scope')}"))
            for insight in background.get("insights") or []:
                if (isinstance(insight, dict) and usable_summary(insight.get("summary"))
                        and insight.get("title") not in ("待核实学校线索", "已找到的公开来源", "可直接查阅的公开资料")):
                    refs = insight.get("sources") or []
                    if refs and isinstance(refs[0], dict):
                        all_sources.append(dict(refs[0], synthesized=True, title=insight.get("title"),
                                                summary=insight["summary"]))
            continue
        candidates = list(background.get("sources") or [])
        if isinstance(background.get("overview"), dict):
            candidates.insert(0, background["overview"])
        for insight in background.get("insights") or []:
            if isinstance(insight, dict):
                candidates.extend(insight.get("sources") or [])
        all_sources.extend(source for source in candidates if isinstance(source, dict) and source.get("title"))
    all_bubbles = list(dict.fromkeys(str(bubble).strip() for item in material_contexts
                                   for bubble in item.get("bubbles", []) if str(bubble).strip()))
    relevant_sources = _select_relevant_sources(customer, material_contexts, all_sources, allow_unmatched=bool(all_sources))
    story = [
        Paragraph("客户回访纪要" if has_history else "客户回访建议", styles["title"]),
        Paragraph(
            f"客户：{_text(name)}　·　" + (f"已整合 {len(sessions)} 次完成对练" if has_history else "尚无完成的回访对练记录"),
            styles["subtitle"],
        ),
        _heading(styles, "客户基础信息"),
        _key_value_table(styles, [
            ("来源表格", customer.get("table_name")),
            ("客户姓名", name),
            ("客户等级", customer.get("grade")),
            ("联系电话", customer.get("phone")),
            ("学生年级", (customer.get("profile") or {}).get("grade")),
            ("关注学科／需求", customer.get("subject")),
            ("客户学校", customer_profile.get("school")),
            ("关联机构", customer_profile.get("organization")),
            ("已有沟通记录", customer_profile.get("history_summary")),
            ("当前跟进进度", customer_profile.get("current_progress")),
        ]),
        Spacer(1, 0.35 * cm),
    ]

    if not has_history:
        profile = customer_profile
        focus = profile.get("needs") or customer.get("subject") or "客户的当前需求"
        story += [
            _heading(styles, "本次回访建议"),
            *_bullets(styles, [
                f"先确认 {focus} 的最新变化，再约定一个具体的下一步时间。",
                "围绕客户表中的历史记录复述已知信息，避免重复询问。",
                "如有价格或竞品顾虑，先追问比较标准，再给出对应价值信息。",
            ], "请先补充客户当前进度后再开始回访。"),
        ]
    else:
        all_strengths: list[Any] = []
        all_improvements: list[Any] = []
        all_suggestions: list[Any] = []
        for session in sessions:
            report = session.get("report") or {}
            summary = session.get("summary") or {}
            all_strengths.extend(report.get("key_points") or summary.get("good_points") or [])
            all_improvements.extend(report.get("improvements") or summary.get("improvements") or [])
            all_suggestions.extend(summary.get("suggestions") or ([report.get("summary")] if report.get("summary") else []))
        story += [_heading(styles, "历史回访要点")]
        for index, session in enumerate(sessions, 1):
            ended_at = session.get("ended_at")
            ended = ended_at.strftime("%Y-%m-%d %H:%M") if isinstance(ended_at, datetime) else "完成时间未记录"
            profile = session.get("profile") or {}
            report = session.get("report") or {}
            summary = report.get("summary") or ""
            story += [
                Paragraph(f"<b>第 {index} 次回访对练</b>　{_text(ended)}", styles["body"]),
                _key_value_table(styles, [
                    ("对练目标", profile.get("goal") or profile.get("follow_up_expectation")),
                    ("当时进度", profile.get("current_progress")),
                    ("训练总结", summary),
                ]),
                Spacer(1, 0.2 * cm),
            ]
        story += [
            _heading(styles, "做得好的部分"), *_bullets(styles, all_strengths, "暂无已保存的正向评价。"),
            _heading(styles, "下次重点与建议"), *_bullets(styles, all_improvements + all_suggestions, "暂无已保存的改进建议。"),
        ]

    # Preparation snapshots may contain research and scripts, never evaluations.
    if relevant_sources:
        story.append(_heading(styles, "资料搜索与参考来源"))
        for source in relevant_sources:
            merged = f"（合并 {source['merged_count']} 条相近资料）" if source["merged_count"] > 1 else ""
            reference = f"（来源：{source['reference']}）" if source["reference"] else ""
            story.append(_paragraph(styles, f"- {source['title']}{merged}：{source['summary'] or '已保存的相关检索来源。'}{reference}"))
    focus = customer_profile.get("needs") or customer.get("subject") or "之前沟通的需求"
    story += [
        _heading(styles, "回访气泡与话术建议"),
        _paragraph(styles, "以下内容供销售员参考，不代表客户曾说过或已经同意。"),
        *_bullets(styles, all_bubbles[:8], [
            f"“上次您提到{focus}，现在最希望优先解决的是哪一部分？”",
            "“为了不占用您太多时间，我先确认两个关键点，再给您一个明确的下一步建议，可以吗？”",
            "“如果信息合适，我们今天能否先约定一个方便确认的时间？”",
        ]),
    ]

    story += [Spacer(1, 0.4 * cm), Paragraph(f"由 SalesAgent 于 {datetime.now().strftime('%Y-%m-%d %H:%M')} 生成。", styles["small"])]
    doc.build(story)
    return buf.getvalue()
