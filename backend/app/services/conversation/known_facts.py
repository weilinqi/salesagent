"""把「对练前已知的信息」和「对话中已确认的信息」汇总成一段提示。

解决的问题：
- 侧栏指导会重复问对练前已经填写过的内容（如年级、学校、学科）；
- 对练中的家长会说出与人设设定矛盾的答案。

因此两侧（家长人设 / 实时指导）都需要同一份「已知事实」，并明确要求：
不得重复询问、不得自相矛盾。
"""

from __future__ import annotations

from typing import Any

# 准备档案里值得写进「已知事实」的字段与中文名
PREP_LABELS: tuple[tuple[str, str], ...] = (
    ("customer_name", "沟通联系人"),
    ("student_name", "学生姓名"),
    ("target", "沟通对象"),
    ("grade", "年级"),
    ("subject", "学科"),
    ("organization", "学校/机构"),
    ("industry", "行业"),
    ("scale", "规模"),
    ("product", "拟推荐课程"),
    ("enrolled_course", "已报课程"),
    ("enrollment_intent", "报名/续班意向"),
    ("needs", "学习需求"),
    ("current_progress", "当前进度"),
    ("history_summary", "历史沟通"),
    ("last_contact", "上次联系"),
    ("next_step", "下一步安排"),
    ("preferences", "顾虑"),
    ("price_brand_a", "我方品牌"),
    ("price_brand_b", "对比品牌"),
    ("price_brand_c", "其他对比品牌"),
    ("price_comparison_aspect", "价格比较方面"),
    ("price_concern", "价格顾虑"),
    ("goal", "招生顾问的练习目标"),
    ("follow_up_expectation", "回访预期"),
    ("extras", "补充信息"),
)

UNKNOWN_VALUES = {"", "未知", "不清楚", "不知道", "待补充", "待了解"}

RULE_LINE = (
    "规则：以上已知信息不得再当作待确认项重复询问；"
    "如果对话内容与已知信息冲突，以对方最新明确确认的情况为准，有歧义时询问变化。"
)


def _clean(value: Any, limit: int = 120) -> str:
    text = str(value or "").strip()
    return "" if text in UNKNOWN_VALUES else text[:limit]


def _slot_entries(deal_state: dict[str, Any] | None) -> list[tuple[str, str, str, Any]]:
    """从对练推进状态里取出已填槽位，返回 (key, label, value, round)。"""
    if not isinstance(deal_state, dict):
        return []
    slots = deal_state.get("slots") or {}
    if not isinstance(slots, dict):
        return []

    from app.services.conversation.deal_templates import get_template

    template = get_template(deal_state.get("template_id"))
    labels = {slot["key"]: slot["label"] for slot in template["slots"]}

    rows: list[tuple[str, str, str, Any]] = []
    for key, entry in slots.items():
        if isinstance(entry, dict) and entry.get("source") == "preparation":
            continue
        value = _clean(entry.get("value") if isinstance(entry, dict) else entry)
        if not value:
            continue
        round_number = entry.get("round") if isinstance(entry, dict) else None
        rows.append((key, labels.get(key, key), value, round_number))
    return rows


def build_known_facts(
    *,
    preparation: dict[str, Any] | None,
    deal_state: dict[str, Any] | None = None,
    ledger_text: str = "",
) -> str:
    """返回一段可直接拼进提示词的「已知事实」文本；没有信息时返回空串。"""
    lines: list[str] = []

    prep = dict(preparation) if isinstance(preparation, dict) else {}
    if prep.get("school"):
        prep["organization"] = prep["school"]
    prep_rows = [(label, _clean(prep.get(key), 1000)) for key, label in PREP_LABELS]
    prep_rows = [(label, value) for label, value in prep_rows if value]
    if prep_rows:
        lines.append("【对练前准备资料】")
        lines.extend(f"- {label}：{value}" for label, value in prep_rows)

    slot_rows = _slot_entries(deal_state)
    if slot_rows:
        lines.append("【对话中已确认】")
        for _key, label, value, round_number in slot_rows:
            suffix = f"（第 {round_number} 轮）" if round_number else ""
            lines.append(f"- {label}：{value}{suffix}")

    if ledger_text.strip():
        lines.append("【已问过的话题】")
        lines.append(ledger_text.strip()[:1200])

    if not lines:
        return ""

    lines.append(RULE_LINE)
    return "\n".join(lines)
