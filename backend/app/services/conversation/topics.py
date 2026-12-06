"""对练话题卡：把访前准备的信息变成"该问什么"的清单。

设计要点：
1. 话题卡的 ``code`` 尽量复用对练槽位 key（如 ``student_grade``），
   这样对练中抽到该槽位时就能自动把话题划掉，不需要额外调模型；
2. 映射不上的存成 ``custom_xxx``，只能手动勾选；
3. 生成失败时用规则兜底，保证侧栏永远有东西可用。
"""

from __future__ import annotations

import json
import re
from typing import Any

# 允许直接对应的槽位（来自 deal_templates）
SLOT_KEYS = [
    "parent_role", "student_grade", "student_school", "weak_subjects", "target_subject",
    "current_score", "pain_point", "target_goal", "existing_tutoring", "decision_maker",
    "budget_range", "preferred_format", "schedule", "trial_intent",
    "school_type", "score_trend", "learning_habit", "campus_pref", "teacher_pref",
]

SPIN_STAGES = ("S", "P", "I", "N")
PRIORITIES = ("must", "should", "nice")


def _profile_line(label: str, value: Any) -> str:
    text = str(value or "").strip()
    return f"- {label}：{text}" if text else ""


def build_topic_prompt(profile: dict[str, Any], background: dict[str, Any] | None = None) -> str:
    """构造生成话题卡的提示词（只输出 JSON）。"""
    lines = [
        _profile_line("客户姓名", profile.get("customer_name")),
        _profile_line("对象身份", profile.get("target")),
        _profile_line("所属机构/学校", profile.get("organization")),
        _profile_line("推销产品", profile.get("product")),
        _profile_line("已知需求", profile.get("needs")),
        _profile_line("已知顾虑", profile.get("preferences")),
        _profile_line("本次目标", profile.get("goal")),
        _profile_line("补充信息", profile.get("extras")),
    ]
    facts = "\n".join(item for item in lines if item) or "- 暂无"

    background_text = ""
    if isinstance(background, dict):
        overview = background.get("overview") or {}
        summary = str(overview.get("summary") or background.get("basic_background") or "").strip()
        if summary:
            background_text = f"\n【外部背景（仅供参考，不得当作确定事实）】\n{summary[:300]}"

    return f"""你是销售教练。根据下面的客户资料，为一次销售对练准备 6~8 条「该问的问题」。

客户资料：
{facts}{background_text}

要求：
1. 只输出 JSON，格式为 {{"topics":[{{"code":"...","label":"...","stage":"S|P|I|N","priority":"must|should|nice","question":"...","why":"..."}}]}}
2. stage：S=现状、P=问题、I=影响、N=需求回报
3. priority：must=必须问，should=应该问，nice=可选
4. question 要能直接照着问，20 字以内，口语化
5. why 说明为什么问这个，15 字以内
6. code 见下面的允许值：能对上就用槽位名，对不上用 custom_ 开头自拟
   允许的槽位名：{", ".join(SLOT_KEYS)}
7. 不要编造客户没有的信息；外部背景只能用于设计问题，不能写进问题里当事实
"""


def parse_topics(raw: str) -> list[dict[str, Any]]:
    """从模型输出里解析话题卡，失败返回空列表。"""
    if not raw:
        return []
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return []
    try:
        payload = json.loads(match.group())
    except json.JSONDecodeError:
        return []
    items = payload.get("topics") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return []
    return normalize_topics(items)


def normalize_topics(items: list[Any]) -> list[dict[str, Any]]:
    """清洗模型输出：补默认值、去重、限制条数。"""
    result: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    for index, item in enumerate(items or []):
        if not isinstance(item, dict):
            continue
        question = str(item.get("question") or "").strip()
        if not question:
            continue
        code = str(item.get("code") or "").strip() or f"custom_{index}"
        if code not in SLOT_KEYS and not code.startswith("custom_"):
            code = f"custom_{code[:20] or index}"
        if code in seen_codes:
            continue
        seen_codes.add(code)
        stage = str(item.get("stage") or "P").strip().upper()[:1]
        priority = str(item.get("priority") or "should").strip().lower()
        result.append({
            "code": code,
            "label": str(item.get("label") or "").strip()[:20] or question[:12],
            "stage": stage if stage in SPIN_STAGES else "P",
            "priority": priority if priority in PRIORITIES else "should",
            "question": question[:60],
            "why": str(item.get("why") or "").strip()[:40],
            "sort_order": index,
        })
        if len(result) >= 10:
            break
    return result


def fallback_topics(profile: dict[str, Any]) -> list[dict[str, Any]]:
    """模型不可用时的规则兜底：按常见销售顺序给一组通用问题。"""
    organization = str(profile.get("organization") or "").strip()
    product = str(profile.get("product") or "").strip()
    base = [
        ("parent_role", "家长身份", "S", "should", "您是孩子爸爸还是妈妈？平时谁管学习？", "确认沟通对象"),
        ("student_grade", "孩子年级", "S", "must", "孩子现在几年级了？", "判断适合哪个班型"),
        ("student_school", "就读学校", "S", "must", "孩子在哪个学校？公办还是民办？", "了解学校进度"),
        ("weak_subjects", "薄弱科目", "P", "must", "孩子哪科最吃力？", "定位补课方向"),
        ("current_score", "当前成绩", "P", "must", "最近一次考试大概多少分？", "判断起点"),
        ("target_goal", "目标", "N", "should", "您希望这学期提到多少分？", "明确期望"),
        ("existing_tutoring", "是否已补", "P", "should", "之前在外面补过吗？效果怎么样？", "避免重复推荐"),
        ("decision_maker", "谁拍板", "N", "should", "报班这块主要是您定，还是要和家里商量？", "识别决策人"),
    ]
    topics = []
    for index, (code, label, stage, priority, question, why) in enumerate(base):
        topics.append({
            "code": code, "label": label, "stage": stage, "priority": priority,
            "question": question, "why": why, "sort_order": index,
        })
    if organization:
        topics[2]["question"] = f"孩子在{organization}？"
    if product:
        topics[5]["question"] = f"您希望孩子在{product}这块提到多少分？"
    return topics


PRIORITY_ORDER = {"must": 0, "should": 1, "nice": 2}
STAGE_ORDER = {"S": 0, "P": 1, "I": 2, "N": 3}


def sort_topics(topics: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        topics,
        key=lambda item: (
            PRIORITY_ORDER.get(str(item.get("priority")), 1),
            STAGE_ORDER.get(str(item.get("stage")), 1),
            int(item.get("sort_order") or 0),
        ),
    )
