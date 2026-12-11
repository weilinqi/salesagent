"""对练能力评分：把一场对练的原始信号折算成 6 个维度的分数。

设计原则：
1. **确定性**：纯计算，不调用模型，刷新画像不花钱；
2. **可解释**：每个维度都能说清"为什么是这个分"；
3. **可替换**：维度定义集中在 ``DIMENSIONS``，以后增删只改这里；
4. **展示 1-10、存储 0-100**：原始分保留精度，展示时换算。
"""

from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# 维度定义（唯一真源，前端按接口返回渲染）
# ---------------------------------------------------------------------------

DIMENSIONS: list[dict[str, Any]] = [
    {
        "key": "opening",
        "label": "开场破冰",
        "weight": 0.15,
        "description": "自报家门、说明来意、确认对方身份",
    },
    {
        "key": "discovery",
        "label": "需求挖掘",
        "weight": 0.20,
        "description": "问出年级、学校、薄弱科目、成绩等关键信息",
    },
    {
        "key": "presentation",
        "label": "产品呈现",
        "weight": 0.15,
        "description": "讲清课程、师资、班型，并对应家长的需求",
    },
    {
        "key": "objection",
        "label": "异议处理",
        "weight": 0.20,
        "description": "家长提出顾虑后正面回应，而不是回避",
    },
    {
        "key": "closing",
        "label": "促成成交",
        "weight": 0.20,
        "description": "发出试听邀约、推动报名等具体动作",
    },
    {
        "key": "rapport",
        "label": "关系建立",
        "weight": 0.10,
        "description": "称呼得体、有共情，让家长愿意继续聊",
    },
]

DIMENSION_KEYS = [item["key"] for item in DIMENSIONS]
LABELS = {item["key"]: item["label"] for item in DIMENSIONS}


# ---------------------------------------------------------------------------
# 分数换算
# ---------------------------------------------------------------------------


def to_ten(score: float) -> int:
    """0-100 的原始分 → 展示用 1-10 分（最低 1，避免显示 0 打击人）。"""
    try:
        value = float(score or 0)
    except (TypeError, ValueError):
        return 1
    if value <= 0:
        return 1
    return max(1, min(10, int(round(value / 10.0))))


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, float(value)))


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------------------
# 主计算
# ---------------------------------------------------------------------------


def report_percentages(situation, problem, implication, need_payoff) -> tuple[float, ...]:
    """Current SPIN reports store four marks out of ten. Older percentage reports use one scale for all four."""
    marks = tuple(_num(mark) for mark in (situation, problem, implication, need_payoff))
    factor = 10 if max(marks) <= 10 else 1
    return tuple(_clamp(mark * factor) for mark in marks)


def compute_scores(
    *,
    situation: float = 0,
    problem: float = 0,
    implication: float = 0,
    need_payoff: float = 0,
    coverage_pct: float = 0,
    course_introduced: bool = False,
    objection_raised: bool = False,
    trial_agreed: bool = False,
    deal_result: str | None = None,
) -> dict[str, float]:
    """把报告四维分 + 推进状态折算成 6 个维度（0-100）。

    报告的四个分数本身是 SPIN 四步的得分，直接对应关系不强，
    所以这里用加权组合 + 关键动作加成，而不是简单改名。
    """
    s, p, i, n = _num(situation), _num(problem), _num(implication), _num(need_payoff)

    scores = {
        "opening": s,
        "discovery": (s + p) / 2,
        "presentation": p,
        "objection": (p + i) / 2 if objection_raised else p * 0.8,
        "closing": (i + n) / 2,
        "rapport": (s + n) / 2,
    }

    # 关键动作加成 / 扣分（每项最多 ±15 分，避免规则压过对话质量）
    if coverage_pct:
        scores["discovery"] = scores["discovery"] * 0.75 + _num(coverage_pct) * 0.25
    if course_introduced:
        scores["presentation"] = scores["presentation"] + 10
    if objection_raised:
        scores["objection"] = scores["objection"] + 5
    if trial_agreed:
        scores["closing"] = scores["closing"] + 15
    if deal_result == "won":
        scores["closing"] = scores["closing"] + 10
    elif deal_result in ("lost_explicit", "lost_soft"):
        scores["closing"] = scores["closing"] - 5

    return {key: round(_clamp(value), 1) for key, value in scores.items()}


# ---------------------------------------------------------------------------
# 文案：每项一句"为什么"，以及最强项/待提升
# ---------------------------------------------------------------------------

_EXPLAIN: dict[str, tuple[str, str, str]] = {
    # key: (低分说明, 中分说明, 高分说明)
    "opening": (
        "开场比较突然，没说清自己是谁、为什么来",
        "开场基本完整，但称呼或来意还可以更清楚",
        "开场自然，一句话说清来意，家长愿意接话",
    ),
    "discovery": (
        "关键信息问得太少，聊了半天还不了解孩子情况",
        "问到了部分关键信息，但还有几项没问到",
        "关键信息问得比较全，能支撑后面的推荐",
    ),
    "presentation": (
        "没有讲清课程、师资或班型，家长不知道你卖什么",
        "讲了课程，但和孩子的具体问题挂得不够紧",
        "介绍得具体，且和家长说的痛点对上了",
    ),
    "objection": (
        "家长提了顾虑，但没有正面回应",
        "有回应，但更多是解释，缺少共情",
        "先接住情绪再给方案，异议处理比较稳",
    ),
    "closing": (
        "全程没有发出试听或报名的邀约",
        "有推动，但不够明确，家长没有明确答复",
        "邀约明确，家长给出了明确答复",
    ),
    "rapport": (
        "语气偏推销，称呼和共情都比较少",
        "沟通正常，但缺少让家长放松的表达",
        "称呼到位、有共情，家长愿意多说",
    ),
}

_STRENGTH_PREFIX = {
    "opening": "开场自然",
    "discovery": "会问问题",
    "presentation": "讲得清楚",
    "objection": "接得住顾虑",
    "closing": "敢推动",
    "rapport": "让人放松",
}

_WEAKNESS_PREFIX = {
    "opening": "开场偏生硬",
    "discovery": "问得不够深",
    "presentation": "讲得偏泛",
    "objection": "容易回避顾虑",
    "closing": "不敢推进",
    "rapport": "共情偏少",
}


def explain(key: str, score: float) -> str:
    low, mid, high = _EXPLAIN.get(key, ("", "", ""))
    if score >= 75:
        return high
    if score >= 50:
        return mid
    return low


def describe(key: str, score: float, *, strength: bool) -> str:
    """最强项/待提升的一句话描述（模板版，不调模型）。"""
    table = _STRENGTH_PREFIX if strength else _WEAKNESS_PREFIX
    prefix = table.get(key, LABELS.get(key, key))
    detail = explain(key, score)
    return f"{prefix}：{detail}"


def pick_extremes(scores: dict[str, float]) -> tuple[str, str]:
    """返回（最强项 key，待提升 key）。分数全 0 时给固定兜底。"""
    if not scores or not any(scores.values()):
        return "opening", "closing"
    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    return ordered[0][0], ordered[-1][0]
