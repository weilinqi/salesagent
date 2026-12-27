"""五本书销售方法库：把《影响力》《提问销售法》《优势谈判》《客户成功》
《销售就是要转情商》整理成教培场景可直接使用的提问、回复和跟进建议。

调用链路：识别家长诉求和沟通阶段 → 选一本主要参考书，必要时补充其他方法
→ 核对机构已核实资料 → 生成建议。所有模板都不编造价格、优惠、师资或效果承诺。
"""
from __future__ import annotations

import re
from typing import Any

BOOKS: dict[str, dict[str, str]] = {
    "influence": {
        "title": "《影响力》",
        "when": "家长质疑教学质量、担心报名风险",
        "help": "找出家长需要核实的信息，建议提供真实可查的依据",
    },
    "question_selling": {
        "title": "《提问销售法》",
        "when": "微信初次咨询、家长回复简短",
        "help": "配合现有 SPIN 需求分析方法，每次给出一个自然的追问",
    },
    "negotiation": {
        "title": "《优势谈判》",
        "when": "家长比价、砍价、要求赠课",
        "help": "先核对课时和班型，再讨论价格差异与可选方案",
    },
    "customer_success": {
        "title": "《客户成功》",
        "when": "家长质疑学习效果、临近续费或适合转介绍",
        "help": "结合实际学习记录回顾进展，确定后续服务安排",
    },
    "emotional": {
        "title": "《销售就是要转情商》",
        "when": "家长焦虑、不耐烦、投诉或拒绝联系",
        "help": "调整语气和跟进频率，必要时暂停主动联系",
    },
}

BOOK_ORDER = ("influence", "question_selling", "negotiation", "customer_success", "emotional")

# 诉求信号 → 优先书籍（顺序即优先级）
_SIGNAL_BOOKS: tuple[tuple[str, str], ...] = (
    ("emotion", "emotional"),
    ("effect", "customer_success"),
    ("renewal", "customer_success"),
    ("trust", "influence"),
    ("price", "negotiation"),
    ("short_reply", "question_selling"),
    ("new_lead", "question_selling"),
)

_PATTERNS: dict[str, str] = {
    "price": r"太贵|贵了|贵|便宜|价格|价钱|费用|收费|多少钱|折扣|优惠|砍价|赠课|比价|别家|其他机构|对比|预算|学费|课时费|单价|降价|打折|划算",
    "trust": r"质疑|靠谱|正规|资质|办多久|跑路|骗|承诺|保证|风险|安全|教学质量|老师怎么样|师资|水平|退费|退款|合同|有没有效果|靠谱吗",
    "effect": r"没效果|没进步|没有进步|没用|白学|没有变化|提升不明显|看不到进步|没看到进步|成绩没|还是那样|没有提高|没提高",
    "renewal": r"老学员|续费|续班|到期|再报|继续学|下一期|转介绍|推荐给|续报|接着学",
    "emotion": r"焦虑|着急|生气|烦死了|烦人|投诉|别打|不要再|不需要了|不考虑了|不想聊|挂了|拒绝|失望|不耐烦|没时间|很忙|算了|别再|别联系|不要联系|不用联系|别来|不想再|不想被|别发|不感兴趣",
}

_REPLY: dict[str, dict[str, str]] = {
    "influence": {
        "reply": "理解您想把教学质量了解清楚。我先核实相关资料，再把能查证的部分发给您。",
        "question": "您最想先核实师资、课堂反馈，还是费用与退费规则？",
        "why": "家长担心报名风险时，先提供真实可查的依据，而不是口头保证。",
    },
    "question_selling": {
        "reply": "好的，我想先了解一下孩子最近的学习情况。",
        "question": "最近一次做作业时，孩子在哪一步遇到了困难？",
        "why": "家长回复简短时，先用一个自然的追问了解现状，不连续抛多个问题。",
    },
    "negotiation": {
        "reply": "您提到费用上有压力，我先帮您把课时、班型和服务内容核对清楚，再看看哪部分最需要调整。",
        "question": "您主要比较的是总费用，还是单次课的费用？",
        "why": "先核对课时和班型，再讨论价格差异与可选方案，避免直接让价。",
    },
    "customer_success": {
        "reply": "上了一段时间还没看到预期的进步，您有顾虑我能理解。我先核对学习记录，看看考试成绩和独立做题的情况。",
        "question": "您最希望先看到哪方面的变化：考试成绩，还是平时独立做题的情况？",
        "why": "家长质疑效果或临近续费时，结合实际学习记录回顾进展，再确定后续安排。",
    },
    "emotional": {
        "reply": "理解您现在的顾虑，我先不继续打扰。您关心的问题我整理清楚，您方便的时候再聊。",
        "question": "您最希望我先把哪一件事说明白？",
        "why": "对方有情绪或表示拒绝时先调整语气和频率，必要时暂停主动联系。",
    },
}

_STOP = re.compile(r"别再|别打|别联系|不要再|不要联系|不用联系|别发|不想聊|不需要了|不感兴趣|拒绝联系|不想被打扰")
_PROFILE_KEYS = ("needs", "preferences", "price_concern", "history_summary", "current_progress",
                 "enrollment_intent", "goal", "follow_up_expectation", "expectation", "extras")


def _context(profile):
    profile = profile or {}
    text = " ".join(str(profile.get(k) or "") for k in _PROFILE_KEYS).strip()
    if profile.get("enrolled_course") not in (None, "", "无", "未报名", "未知"):
        text += " 老学员"
    return text


def should_pause_contact(profile: dict[str, Any]) -> bool:
    """Suppress proactive scripts when the customer declines or is unavailable."""
    text = _context(profile)
    return bool(_STOP.search(text) or re.search("很忙|没时间", text))


def book_title(book_id: str) -> str:
    return BOOKS.get(book_id, {}).get("title", "销售方法")


def detect_signals(text: str, *, mode: str | None = None) -> list[str]:
    """识别家长原话里包含的诉求信号。"""
    raw = text or ""
    signals: list[str] = []
    for name, pattern in _PATTERNS.items():
        if re.search(pattern, raw):
            signals.append(name)
    stripped = raw.strip()
    if stripped and len(stripped) <= 12 and not re.search(r"[？?]", stripped) and not re.search(r"爸爸|妈妈|家长|学生|孩子", stripped):
        signals.append("short_reply")
    if not signals and stripped and re.search(r"刚咨询|想了解一下|第一次|初次|怎么收费|你们这", stripped):
        signals.append("new_lead")
    return signals


def select_books(text: str, *, mode: str | None = None, profile: dict[str, Any] | None = None) -> list[str]:
    current = set(detect_signals(text))
    known = set(detect_signals(_context(profile)))
    signals = current | known
    ordered = []
    if _STOP.search(text or "") or (not text and _STOP.search(_context(profile))):
        ordered.append("emotional")
    elif "effect" in current or ("renewal" in signals and mode == "follow_up"):
        ordered.append("customer_success")
    for group in (current, known):
        ordered.extend(book for signal, book in _SIGNAL_BOOKS
                       if signal in group and signal not in ("short_reply", "new_lead"))
    if "effect" in signals:
        ordered.insert(1, "emotional")
    if not ordered and mode == "follow_up" and (profile or {}).get("history_summary"):
        ordered.append("question_selling")
    if not ordered:
        ordered.append({"price_objection": "negotiation", "follow_up": "customer_success",
                        "rejection": "emotional"}.get(mode, "question_selling"))
    return list(dict.fromkeys(ordered))[:3]


def suggestion(text: str, *, mode: str | None = None, profile: dict[str, Any] | None = None) -> dict[str, Any]:
    """给出一句可复制的回复、一个下一步追问、方法出处和理由。"""
    books = select_books(text, mode=mode, profile=profile)
    primary = books[0]
    entry = BOOKS[primary]
    reply = _REPLY[primary].copy()
    signals = detect_signals(text)
    if primary == "customer_success" and "effect" not in signals and "effect" not in detect_signals(_context(profile)):
        reply.update(reply="我想和您一起回顾一下孩子最近的学习情况，再商量接下来的安排。",
                     question="最近孩子在哪方面的变化最明显？")
        if "转介绍" in text or "推荐给" in text:
            reply.update(reply="谢谢您的认可，我先确认哪些课程信息可以分享。", question="您希望了解哪些课程安排？")
    if primary == "negotiation" and re.search(r"总价|总费用|单价|单次课|单课时", text):
        reply["question"] = "对方的课时长度和班型分别是怎样的？"
    if primary == "influence" and re.search(r"退费|退款", text):
        reply.update(reply="我先核对适用的合同条款，再和您确认退费规则。",
                     question="您最想了解办理条件，还是费用如何计算？")
    if primary == "customer_success" and "price" in signals:
        reply["why"] = "先回应失望并核实学习记录，再对照课时、班型和服务比较费用。"
    if primary == "emotional":
        reply["reply"] = "听起来这件事让您很困扰，我先听您说。"
        if _STOP.search(text):
            reply.update(reply="好的，收到，我会停止主动联系您。", question="", why="尊重拒绝，记录意愿并暂停主动联系。")
        elif re.search("很忙|没时间", text):
            reply.update(reply="好的，您先忙，我先不打扰了。", question="")
    return {
        "book_id": primary,
        "book_title": entry["title"],
        "book_help": entry["help"],
        "method": entry["help"],
        "reply": reply["reply"],
        "question": reply["question"],
        "why": reply["why"],
        "reason": reply["why"],
        "alternatives": [book_title(item) for item in books[1:]],
        "signals": signals,
    }


def preparation_outline(profile: dict[str, Any] | None, mode: str = "full") -> dict[str, Any]:
    """对练准备的方法提纲：开场白 + 优先追问 + 方法出处。"""
    profile = profile or {}
    blob = _context(profile)
    info = suggestion(blob, mode=mode, profile=profile)
    if mode == "follow_up" and not set(info["signals"]) & {"renewal", "effect"}:
        info = suggestion(blob)
    name = str(profile.get("customer_name") or profile.get("target") or "家长").strip() or "家长"
    student = str(profile.get("student_name") or "孩子").strip() or "孩子"
    subject = str(profile.get("subject") or "").strip()
    opening = f"{name}您好，我是这边的课程顾问。想先了解一下{student}"
    opening += f"在{subject}的学习情况，" if subject else "最近的学习情况，"
    opening += "听听您的看法。"
    if mode == "follow_up" and info["question"]:
        opening = f"{name}您好，想接着上次的沟通，听听{student}最近在{subject or '学习'}方面的情况。"
    if not info["question"]:
        opening = info["reply"]
    return {
        "book_id": info["book_id"],
        "book_title": info["book_title"],
        "why": info["why"],
        "reply": info["reply"],
        "question": info["question"],
        "reason": info["reason"],
        "alternatives": info["alternatives"],
        "opening": opening,
        "signals": info["signals"],
    }


def method_line(profile: dict[str, Any] | None, mode: str = "full") -> str:
    """给 LLM 提示词用的一段方法说明。"""
    outline = preparation_outline({**(profile or {}), "customer_name": "家长", "student_name": "孩子"}, mode)
    return (
        f"【方法参考】优先参考{outline['book_title']}：{outline['why']}"
        f"（开场：{outline['opening']}；追问：{outline['question']}）"
    )


def guidance_context(text: str, *, mode: str = "full", profile: dict[str, Any] | None = None) -> dict[str, Any]:
    """实时指导用的方法上下文（提示词片段 + 兜底建议）。"""
    info = suggestion(text, mode=mode, profile=profile)
    block = (
        f"【方法选择】识别到诉求：{'、'.join(info['signals']) or '一般咨询'}；"
        f"优先参考 {info['book_title']}：{info['why']}；"
        f"参考回复：{info['reply']}；参考追问：{info['question']}"
    )
    return {"method": info, "prompt_block": block}


def review_turns(history: list[dict[str, Any]], limit: int = 3) -> list[dict[str, Any]]:
    """复盘：找出销售员可以说得更好的关键回合，并匹配书籍方法。"""
    turns: list[dict[str, Any]] = []
    parent = ""
    number = 0
    for message in history or []:
        role = str(message.get("role") or "")
        content = str(message.get("content") or "").strip()
        if role in ("ai", "assistant"):
            parent = content
        if role not in ("user", "human") or not content:
            continue
        number += 1
        advice = ""
        book_id = ""
        if _STOP.search(parent) and re.search(r"[？?]|再考虑|再联系|加微信|再打", content):
            advice = "家长已表示拒绝，停止追问并记录意愿。"
            book_id = "emotional"
        elif re.search(r"保证|肯定能|包过|一定能|百分百|稳提", content) and not re.search(r"不能|无法|不保证|不承诺", content):
            advice = "刚才的表述过于绝对，改用可观察的学习目标，避免保证结果。"
            book_id = "influence"
        elif re.search(r"打折|优惠|便宜点|送课|降价|打个折|减免|送您|打.折", content) and not re.search(r"核实|核对|待确认|不能|无法|不承诺", content):
            advice = "先核对课时和班型再谈价格差异，不直接承诺折扣或赠课。"
            book_id = "negotiation"
        elif (content.count("？") + content.count("?")) > 1:
            advice = "刚才连续问了多个问题，下一轮只问一个，等对方说完。"
            book_id = "question_selling"
        elif re.search(r"太贵|价格|多少钱", content) and not re.search(r"比较|总费用|单次|课时|班型", content):
            advice = "先确认对方比较的是总费用还是单次课费用，再解释价值。"
            book_id = "negotiation"
        elif "effect" in detect_signals(parent) and not re.search(r"学习记录|反馈|作业|成绩|进步|变化|核实|理解", content):
            advice = "先回应效果顾虑，核实学习记录后再讨论下一步。"
            book_id = "customer_success"
        if not advice:
            continue
        example = _REPLY[book_id]
        if book_id == "emotional":
            example = suggestion(parent)
        elif book_id == "negotiation" and "effect" in detect_signals(parent):
            advice = "先回应效果顾虑并核实学习记录，再比较课时和班型，避免过早让价。"
            example = _REPLY["customer_success"]
        turns.append({
            "round": number,
            "parent": mask_personal(parent)[:300],
            "replacement": example["reply"] + example["question"],
            "original": mask_personal(content)[:120],
            "advice": advice,
            "book_id": book_id,
            "book_title": book_title(book_id),
        })
        if len(turns) >= limit:
            break
    return turns


def review_summary(history, customer_context):
    """优先展示贴近本场训练目标的回合，保留实际轮次。"""
    profile = (customer_context or {}).get("preparation") or {}
    mode = (customer_context or {}).get("training_mode", "full")
    goal = mask_personal(profile.get("follow_up_expectation") or profile.get("goal") or "")
    books = select_books(goal, mode=mode, profile=profile)
    turns = review_turns(history, limit=len(history))
    turns.sort(key=lambda turn: turn["book_id"] not in books)
    for turn in turns[:3]:
        turn["goal"] = goal[:120]
    return {"method_turns": turns[:3],
            "recommended_books": list(dict.fromkeys(turn["book_title"] for turn in turns))}


def follow_up_advice(profile: dict[str, Any] | str) -> dict[str, Any]:
    """客户管理：根据跟进记录给出下次联系建议和参考书。"""
    text = profile if isinstance(profile, str) else _context(profile)
    is_renewal = "renewal" in detect_signals(text)
    info = suggestion(text, mode="follow_up" if is_renewal else None)
    next_action = (
        "先核实孩子最近的学习反馈和变化，再记录家长续费意愿，约定下一次确认时间。"
        if is_renewal else
        "核实家长当前顾虑，记录家长明确意愿，并约定下一次联系的具体时间。"
    )
    next_contact = "按家长同意的时间和渠道跟进，未约定时先征得同意。"
    if "emotion" in info["signals"] or "effect" in info["signals"]:
        next_action = "先倾听并记录不满，确认处理方式。" + next_action
    if not info["question"]:
        next_action = "记录家长意愿，不再追问。"
        next_contact = "暂停主动联系，等待家长主动沟通。"
    return {
        "book_id": info["book_id"],
        "book_title": info["book_title"],
        "is_renewal": is_renewal,
        "next_action": next_action,
        "next_contact": next_contact,
        "reason": info["why"],
        "reply": info["reply"],
        "question": info["question"],
    }


# 画像弱项 → 推荐书籍与专项练习
_DIMENSION_BOOKS = {
    "discovery": ("question_selling", "重点练习《提问销售法》的一次一个自然追问。"),
    "objection": ("negotiation", "重点练习《优势谈判》的核对课时班型后再谈差异。"),
    "closing": ("customer_success", "重点练习《客户成功》的学习记录回顾与下一步安排。"),
    "presentation": ("influence", "重点练习《影响力》的可查依据呈现。"),
    "opening": ("question_selling", "重点练习《提问销售法》的开场追问。"),
    "rapport": ("emotional", "重点练习《销售就是要转情商》的先回应情绪再推进。"),
}


def profile_recommendation(weakest: str) -> dict[str, Any]:
    book_id, tip = _DIMENSION_BOOKS.get(weakest, ("question_selling", "重点练习《提问销售法》的一次一个自然追问。"))
    return {"book_id": book_id, "book_title": book_title(book_id), "practice_tip": tip}


def practice_trend(histories, weakest):
    """按场次计数，避免把同一场的多次失误算成反复出现。历史按时间倒序。"""
    from collections import Counter
    sessions = [{turn["book_id"] for turn in review_turns(rows, limit=len(rows))}
                for rows in histories if any(row["role"] == "user" for row in rows)]
    counts = Counter(book for session in sessions for book in sorted(session))
    result = profile_recommendation(weakest)
    if counts and max(counts.values()) >= 2:
        top = counts.most_common(1)[0][0]
        result = next(profile_recommendation(key) for key, (book, _) in _DIMENSION_BOOKS.items() if book == top)
    book = result["book_id"]
    return {**result, "affected": counts[book], "samples": len(sessions),
            "recent": [book in session for session in sessions[:5]]}


# ---------- 隐私：脱敏与“粘贴对话默认不联网” ----------

_PII_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"((?:customer_name|student_name|客户姓名|学生姓名|家长姓名|姓名)[\"']?\s*[:：]\s*[\"']?)[\u4e00-\u9fffA-Za-z·]{2,20}"), r"\1[姓名已脱敏]"),
    (re.compile(r"(?<!\d)1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)"), "[手机号已脱敏]"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[邮箱已脱敏]"),
    (re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"), "[证件号已脱敏]"),
    (re.compile(r"(微信|WeChat|wechat|VX|vx|WX|wx)\s*[:：]?\s*[A-Za-z][-_A-Za-z0-9]{5,19}"), r"\1：[已脱敏]"),
)
_SPEAKER = re.compile(r"^(家长|妈妈|爸爸|父亲|母亲|客户|销售|顾问|老师|学生|孩子|我)\s*[:：]")


def mask_personal(text: str) -> str:
    """调用外部模型/联网搜索前对手机号、邮箱、证件号、微信号脱敏。"""
    result = text or ""
    for pattern, replacement in _PII_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def looks_like_pasted_dialogue(text: str) -> bool:
    """判断输入是否是粘贴的家长对话（默认不进入联网搜索）。"""
    stripped = (text or "").strip()
    if not stripped:
        return False
    lines = [line.strip() for line in stripped.splitlines() if line.strip()]
    hits = sum(1 for line in lines if _SPEAKER.match(line))
    if hits or mask_personal(stripped) != stripped:
        return True
    if set(detect_signals(stripped)) & {"effect", "emotion"}:
        return True
    if re.search(r"我家|我们家|你们|家长说|孩子|我说|别家|没看到进步|别再|不联系|您|[“”]|[\r\n]", stripped):
        return True
    return False


def masked_messages(messages):
    """保留工具调用和消息结构，不修改本地会话。"""
    return [{**row, "content": mask_personal(row["content"])}
            if isinstance(row.get("content"), str) else row for row in messages]
