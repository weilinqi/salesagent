"""对练话题卡：把访前准备的信息变成"该问什么"的清单。

设计要点：
1. 话题卡的 ``code`` 尽量复用对练槽位 key（如 ``student_grade``），
   这样对练中抽到该槽位时就能自动把话题划掉，不需要额外调模型；
2. 映射不上的存成 ``custom_xxx``，只能手动勾选；
3. 生成失败时用规则兜底，保证侧栏永远有东西可用。
"""

from __future__ import annotations

import asyncio
import json
import logging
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
        _profile_line("训练模式", profile.get("training_mode")),
        _profile_line("客户姓名", profile.get("customer_name")),
        _profile_line("对象身份", profile.get("target")),
        _profile_line("学生年级", profile.get("grade")),
        _profile_line("学科", profile.get("subject")),
        _profile_line("已报课程", profile.get("enrolled_course")),
        _profile_line("报名或续班意向", profile.get("enrollment_intent")),
        _profile_line("历史沟通", profile.get("history_summary")),
        _profile_line("已约定的下一步", profile.get("next_step")),
        _profile_line("所属机构/学校", profile.get("school") or profile.get("organization")),
        _profile_line("推销产品", profile.get("product")),
        _profile_line("行业", profile.get("industry")),
        _profile_line("客户规模", profile.get("scale")),
        _profile_line("价格顾虑", profile.get("price_concern")),
        _profile_line("当前进度", profile.get("current_progress")),
        _profile_line("已知需求", profile.get("needs")),
        _profile_line("已知顾虑", profile.get("preferences")),
        _profile_line("本次目标", profile.get("goal")),
        _profile_line("补充信息", profile.get("extras")),
    ]
    facts = "\n".join(item for item in lines if item) or "- 暂无"
    from app.services.books import method_line
    method_hint = method_line(profile, str(profile.get("training_mode") or "full"))

    background_text = ""
    if isinstance(background, dict):
        overview = background.get("overview") or {}
        summary = str(overview.get("summary") or background.get("basic_background") or "").strip()
        if summary:
            background_text = f"\n【外部背景（仅供参考，不得当作确定事实）】\n{summary[:300]}"

    return f"""你是销售教练。根据下面的客户资料，为一次销售对练准备 6~8 条「该问的问题」。

客户资料：
{facts}{background_text}
{method_hint}

要求：
1. 只输出 JSON，格式为 {{"topics":[{{"code":"...","label":"...","stage":"S|P|I|N","priority":"must|should|nice","question":"...","why":"..."}}]}}
2. 四个阶段各至少一题。stage：S=现状、P=问题、I=影响、N=需求回报
3. priority：must=必须问，should=应该问，nice=可选
4. question 要能直接照着问，20 字以内，口语化
5. why 说明为什么问这个，15 字以内
6. code 见下面的允许值：能对上就用槽位名，对不上用 custom_ 开头自拟
   允许的槽位名：{", ".join(SLOT_KEYS)}
7. 针对已知年级、学科和报名状态设计跟进问题，避免重复询问已填写的事实。不要编造客户没有的信息；外部背景只能用于设计问题，不能写进问题里当事实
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


def question_key(question: str) -> str:
    return re.sub(r"[\W_]+", "", (question or "")[:60]).casefold()


def normalize_topics(items: list[Any]) -> list[dict[str, Any]]:
    """清洗模型输出：补默认值、去重、限制条数。"""
    result: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    seen_questions: set[str] = set()
    for index, item in enumerate(items or []):
        if not isinstance(item, dict):
            continue
        question = str(item.get("question") or "").strip()
        if not question:
            continue
        code = str(item.get("code") or "").strip() or f"custom_{index}"
        if code not in SLOT_KEYS and not code.startswith("custom_"):
            code = f"custom_{code[:20] or index}"
        code = code[:40]
        key = question_key(question)
        if not key or code in seen_codes or key in seen_questions:
            continue
        seen_codes.add(code)
        seen_questions.add(key)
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
    organization = str(profile.get("school") or profile.get("organization") or "").strip()
    product = str(profile.get("product") or "").strip()
    context = ' '.join(str(profile.get(key) or '') for key in ('product', 'target', 'organization'))
    education = bool(profile.get('grade') or profile.get('school') or profile.get('industry') == '教育培训'
                     or any(word in context for word in ('家长', '学生', '学员', '爸爸', '妈妈', '中学', '小学', '网课', '补习', '高考', '补课')))
    if not education:
        return normalize_topics([
            {"code": code, "label": label, "stage": stage, "priority": priority, "question": question, "why": why}
            for code, label, stage, priority, question, why in [
                ("custom_current", "现有做法", "S", "must", "这件事您目前是怎么处理的？", "了解当前做法"),
                ("pain_point", "主要困难", "P", "must", "哪个环节最让您费心？", "确认具体痛点"),
                ("custom_impact", "实际影响", "I", "must", "这个困难对时间或成本有什么影响？", "了解影响程度"),
                ("target_goal", "预期价值", "N", "must", f"如果{product[:16] or '新方案'}能帮上忙，您最希望改善什么？", "明确成功标准"),
                ("decision_maker", "参与决策", "S", "should", "还有哪些人会参与评估方案？", "了解决策过程"),
                ("custom_next", "验证价值", "N", "should", "怎样验证效果，能帮您决定下一步？", "确认下一步"),
            ]
        ])
    base = [
        ("parent_role", "家长身份", "S", "should", "平时是谁和孩子一起安排课后学习？", "确认沟通对象"),
        ("student_grade", "孩子年级", "S", "must", "孩子现在几年级了？", "判断适合哪个班型"),
        ("student_school", "就读学校", "S", "must", "孩子在哪个学校？公办还是民办？", "了解学校进度"),
        ("weak_subjects", "薄弱科目", "P", "must", "孩子哪科最吃力？", "定位补课方向"),
        ("current_score", "当前成绩", "P", "must", "最近一次考试大概多少分？", "判断起点"),
        ("target_goal", "目标", "N", "should", "您希望这学期提到多少分？", "明确期望"),
        ("custom_impact", "困难影响", "I", "must", "这门课的困难对其他学习安排有什么影响？", "明确困难的影响"),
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
        organization = organization[:35]
        topics[2].update(code="custom_class_pace", label="课堂节奏", question=f"孩子在{organization}的课堂学习节奏怎么样？")
    if product:
        product = product[:35]
        topics[5]["question"] = f"如果考虑{product}，您最希望看到孩子哪方面的变化？"
    if profile.get('grade'):
        topics[1].update(code='custom_learning_focus', label='当前学习重点',
                         question=f"在{profile['grade'][:20]}这个阶段，目前最想先解决什么？", why='了解当前优先事项')
    if profile.get('subject'):
        topics[3]['question'] = f"{profile['subject'][:20]}最近哪个环节最吃力？"
    if profile.get('enrolled_course') in ('无', '暂无', '未报名', '未报课'):
        topics[7]['question'] = '目前课后的学习安排里，哪些最有帮助？'
    elif profile.get('enrolled_course'):
        topics[7]['question'] = '已报的课里，哪些安排最有帮助？'
    if '英语' in (profile.get('subject') or product):
        grade = str(profile.get('grade') or '')[:12]
        if grade in {str(n) for n in range(1, 13)}:
            grade = '一 二 三 四 五 六 七 八 九 十 十一 十二'.split()[int(grade)-1] + '年级'
        topics[1].update(code='custom_english_routine', label='练习安排',
                         question=f'{grade}这学期，孩子平时怎么安排英语练习？')
        topics[3].update(code='custom_english_example', label='具体困难',
                         question='最近一次英语作业里，哪一道题让孩子停下来最久？')
        topics[6]['question'] = '遇到这样的题，孩子通常要花多少时间才能继续往下做？'
        topics[5]['question'] = '您希望孩子接下来能独立完成哪种英语任务？'
    context_role = str(profile.get('target') or '')
    if re.search(r'学生|学员|高中生|初中生|小学生', context_role) and not re.search(r'家长|父|母|爸|妈', context_role):
        topics[0].update(code='custom_study_routine', label='学习安排', question='你平时怎么安排课后的学习时间？')
        for item in topics:
            item['question'] = item['question'].replace('您希望孩子', '你希望自己').replace('看到孩子', '看到自己').replace('孩子', '你').replace('您', '你')
    return topics


def _drop_known(topics: list[dict], profile: dict) -> list[dict]:
    from app.services.conversation.deal_state import known_slot_keys
    known = known_slot_keys(profile)
    return [item for item in topics if item.get("code") not in known]


async def prepare_topics(profile: dict, background: dict | None = None) -> list[dict]:
    from app.services.llm import get_minimax_service

    generated = []
    try:
        service = get_minimax_service()
        if getattr(service, "api_key", ""):
            raw = await asyncio.wait_for(service.chat(
                [{"role": "system", "content": "你是销售教练，只输出 JSON。"},
                 {"role": "user", "content": build_topic_prompt(profile, background)}],
                model="MiniMax-M3", temperature=0.3, max_tokens=900,
            ), timeout=7)
            generated = parse_topics(raw)
    except Exception as error:
        logging.getLogger(__name__).warning("Topic generation failed: %s", type(error).__name__)
    fallback = fallback_topics(profile)
    mode = profile.get('training_mode')
    prompts = {
        'follow_up': ('custom_followup', '本次回访', '从上次聊过以后，哪些情况有了变化？'),
        'rejection': ('custom_hesitation', '了解顾虑', '您目前选择暂缓，最主要的考虑是什么？'),
        'price_objection': ('custom_price_gap', '价格顾虑', '就这项费用，哪部分最需要我解释清楚？'),
    }
    if mode in prompts:
        code, label, question = prompts[mode]
        fallback.insert(0, dict(code=code, label=label, question=question, stage='S',
                                priority='must', why='围绕本次专项练习展开', sort_order=-1))
    fallback = _drop_known(fallback, profile)
    generated = _drop_known(generated, profile)
    if not generated:
        return sort_topics(fallback)
    # Keep one question per stage before filling the remaining slots.
    result = []
    used_codes = {item["code"] for item in generated}
    for stage in SPIN_STAGES:
        first = next((topic for topic in generated if topic["stage"] == stage), None)
        if first is None:
            candidate = next((topic for topic in fallback if topic["stage"] == stage), None)
            if not candidate:
                continue
            first = candidate.copy()
            if first["code"] in used_codes:
                first["code"] = f"fallback_{stage}"
        result.append(first)
    used = {item["code"] for item in result}
    result.extend(item for item in generated if item["code"] not in used)
    return sort_topics(normalize_topics(result))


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
