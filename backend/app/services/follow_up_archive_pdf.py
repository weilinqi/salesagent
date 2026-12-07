"""Customer follow-up archive PDF renderer.

The document deliberately only contains information that is already stored in
the customer table or in completed practice sessions.  This keeps an archive
useful for handover without presenting generated assumptions as history.
"""
from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.report_pdf import _register_chinese_font, _styles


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
    return [_paragraph(styles, f"• {value}") for value in (clean or fallback)]


def render_follow_up_archive_pdf(
    customer: dict[str, Any],
    sessions: list[dict[str, Any]],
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
        ]),
        Spacer(1, 0.35 * cm),
    ]

    if not has_history:
        profile = customer.get("profile") or {}
        focus = profile.get("needs") or customer.get("subject") or "客户的当前需求"
        public_terms = " ".join(filter(None, [profile.get("organization"), profile.get("grade"), profile.get("subject"), profile.get("product")])) or "相关课程"
        story += [
            _heading(styles, "本次回访建议"),
            *_bullets(styles, [
                f"先确认 {focus} 的最新变化，再约定一个具体的下一步时间。",
                "围绕客户表中的历史记录复述已知信息，避免重复询问。",
                "如有价格或竞品顾虑，先追问比较标准，再给出对应价值信息。",
            ], "请先补充客户当前进度后再开始回访。"),
            _heading(styles, "资料检索方向"),
            *_bullets(styles, [
                f"检索“{public_terms} 课程介绍”，核对课程安排和适用学段。",
                "查看机构公布的试听安排和收费说明，准备回答家长或学生的具体问题。",
                "仅引用可核验的公开来源；课程、价格和规则需以最新官方信息为准。",
            ], "暂无资料检索方向。"),
            _heading(styles, "可直接使用的回访气泡"),
            *_bullets(styles, [
                f"“上次您提到{focus}，现在最希望优先解决的是哪一部分？”",
                "“为了不占用您太多时间，我先确认两个关键点，再给您一个明确的下一步建议，可以吗？”",
                "“如果信息合适，我们今天能否先约定一个方便确认的时间？”",
            ], "暂无建议话术。"),
        ]
    else:
        all_strengths: list[Any] = []
        all_improvements: list[Any] = []
        all_suggestions: list[Any] = []
        all_sources: list[Any] = []
        all_bubbles: list[Any] = []
        for session in sessions:
            report = session.get("report") or {}
            summary = session.get("summary") or {}
            background = session.get("background") or {}
            all_strengths.extend(report.get("key_points") or summary.get("good_points") or [])
            all_improvements.extend(report.get("improvements") or summary.get("improvements") or [])
            all_suggestions.extend(summary.get("suggestions") or ([report.get("summary")] if report.get("summary") else []))
            all_bubbles.extend(session.get("bubbles") or [])
            for source in background.get("sources") or []:
                if isinstance(source, dict) and source.get("title"):
                    all_sources.append(source)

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
            _heading(styles, "资料搜索与参考来源"),
        ]
        if all_sources:
            for source in all_sources[:12]:
                title = source.get("title") or "未命名来源"
                summary = source.get("summary") or ""
                url = source.get("url") or ""
                story.append(_paragraph(styles, f"• {title}：{summary}{'（' + url + '）' if url else ''}"))
        else:
            story.append(_paragraph(styles, "暂无已保存的资料搜索来源；后续进入对练准备页检索后，系统会在新的纪要中汇总。"))
        story += [
            _heading(styles, "历史提示气泡"),
            *_bullets(styles, all_bubbles, [
                "“我先复述一下上次的重点，看看目前是否有新的变化？”",
                "“现在最需要优先确认的是时间、预算，还是方案匹配度？”",
                "“如果我把关键信息整理清楚，您方便约一个明确的下一步时间吗？”",
            ]),
        ]

    story += [Spacer(1, 0.4 * cm), Paragraph(f"由 SalesAgent 于 {datetime.now().strftime('%Y-%m-%d %H:%M')} 生成。", styles["small"])]
    doc.build(story)
    return buf.getvalue()
