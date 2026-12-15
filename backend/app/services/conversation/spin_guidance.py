"""Asynchronous SPIN coaching graph for an authenticated practice session."""
import json
import logging
import re
import asyncio
from datetime import datetime, timezone
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.services.llm import get_minimax_service

logger = logging.getLogger(__name__)

SEARCH_TOOL = [{
    "type": "function",
    "function": {
        "name": "search_knowledge",
        "description": "Only when the conversation needs verified school, course, price, policy, or reference-script facts, search the existing knowledge base. Never infer missing facts.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Concise topic-specific search query"},
                "category": {"type": "string", "enum": ["all", "script", "objection", "framework", "case"]},
                "top_k": {"type": "integer", "minimum": 1, "maximum": 4},
            },
            "required": ["query"],
        },
    },
}]


class GuidanceState(TypedDict, total=False):
    transcript: str
    phase: str
    training_mode: str
    price_context: dict[str, Any]
    round_number: int
    previous_guidance: dict[str, Any]
    draft: dict[str, Any]
    tool_call: dict[str, Any]
    references: list[dict[str, Any]]
    search_attempted: bool
    last_search_query: str
    known_facts: str
    preparation_background: list[dict[str, str]]


def _json_object(text: str) -> dict[str, Any]:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        raise ValueError("Guidance model returned no JSON")
    return json.loads(match.group())


def _customer_facing_script(value: Any, training_mode: str = "full") -> str:
    """Keep internal knowledge-search status out of the words shown to a customer."""
    script = str(value or "").strip()
    internal_terms = re.compile(
        r"知识库|资料(?:里|中|内)?(?:没|未|没有|暂未)(?:有|找到|查到|显示)?|"
        r"检索(?:结果|资料)?|搜索(?:结果|资料)?|未找到相关资料|查无资料|"
        r"(?:无法|不能|不可以)(?:给您|向您)?(?:编造|提供)|(?:暂时|目前)?查不到|"
        r"(?:确认|核实).{0,12}(?:后|再).{0,12}(?:回复|告知|告诉|发给您)|"
        r"第一时间(?:回复|告知|告诉您)|等我消息",
        flags=re.IGNORECASE,
    )
    if script and not internal_terms.search(script):
        return script[:160]
    if training_mode == "price_objection":
        return "这项课程费用是xxx元，包含xxx课时；上课时间是xxx，地点在xxx。您看这样的安排符合预期吗？"
    return "班型是xxx，课程费用是xxx元，包含xxx课时；上课时间是xxx，地点在xxx。您想先了解费用构成还是上课安排？"


def _coach_prompt(state: GuidanceState) -> list[dict[str, str]]:
    references = state.get("references") or []
    previous = state.get("previous_guidance") or {}
    previous_summary = {
        key: previous.get(key)
        for key in ("phase", "focus", "parent_facts", "unknowns", "next_step", "reminder", "script")
        if previous.get(key)
    }
    facts = "\n".join(
        f"- [{item['source']}] {item['text'][:500]}" for item in references[:4]
    ) or "尚无检索资料"
    training_mode = state.get("training_mode", "full")
    price_context = state.get("price_context") or {}
    preparation_background = state.get("preparation_background") or []
    price_mode_rules = (
        "当前是价格异议处理专项。已知事实优先记录客户明确说出的价格顾虑、预算限制、比较对象、价值关注和决策条件。"
        "价格顾虑是主线；比较对象和价格比较方面只在需要解释价格差异时使用，不要求客户每一轮都重复 A/B 比较。"
        "待了解优先列出尚未确认的价格顾虑原因、预算差距、费用构成、决策人、优惠条件或下一步承诺。"
        "下一步和话术应先帮助销售确认价格顾虑的真实原因，再讨论价值、方案、总成本或条件；不得直接建议降价，不得编造报价、竞品价格和优惠。"
        "如果已提供价格比较资料，需要比较时保持同一 A/B/C 品牌和同一价格比较方面，不要把单课时价格与总价混为一谈。"
        if training_mode == "price_objection" else ""
    )
    return [
        {"role": "system", "content": (
            "你是教培机构招生顾问的SPIN实时教练。根据对话中的身份区分家长和学生。每完成一轮招生顾问与沟通对象的来回，都必须根据最新一轮重新评估并更新侧栏。"
            "仅把对方明确说出的内容列为已知；未知信息放入待了解。不要把推测写成事实。"
            "用准备资料和已问话题避免重复提问。parent_facts 只记录家长或学生在对话里明确表达的事实。"
            "顾问的目标、拟推荐的课程和只问过但尚未得到回答的问题，都不能写成对方的陈述。"
            "对方明确更正年级、学校或学习情况时，采用最新回答。有歧义时提醒顾问澄清。"
            "将本轮对方新提供的信息加入已知事实，并从待了解中移除已回答项。即使本轮没有新事实，也要结合销售员刚才的提问或回应，调整焦点、下一步和提醒，不能原样重复上一轮。"
            "请为对方表达的真实顾虑给一个短、具体、可立即照做的提醒；没有明显问题就给正向下一步。"
            "话术必须首先直接回应对方最近一句话提出的问题或顾虑，结合上下文和开练前信息使用已确认的班型、需求、时间等，不能把客户已确认的信息再次问一遍，也不能转去重复安排无关事项。"
            "不要习惯性建议‘先核实/确认后再回复/整理好发给您’，也不要反复承诺稍后回复。只有当前对话明确进入预约、等待结果或客户要求回访时，才提出后续确认。"
            "确实缺少推进当前问题所必需的信息时，直接问一个具体问题，说明要确认什么，例如‘您周六上午方便到xxx校区试听吗？’；涉及费用、时段、地点、课时等具体值而现有信息没有提供时，在可直接使用的话术中用‘xxx’占位，不用泛泛地说还要确认。"
            "script是销售顾问可以直接对客户说的话，必须自然、口语化并推动下一步。知识库检索状态只供顾问内部判断，绝不能在script中提到知识库、资料、检索、搜索、系统查不到或未找到相关内容。"
            "script要具体回应当前问题并给出可执行的下一步；已有依据就用已知值，没有提供具体值就用‘xxx’占位（如‘费用是xxx元’‘周六xxx点在xxx校区试听’），让销售顾问能替换后直接使用。"
            "禁止对客户说‘无法编造’‘暂时查不到’‘需要确认后才能告知’等推脱或暴露内部资料状态的话；也不要为了填充占位符编造真实数据、安排或承诺。"
            "如果对话明确涉及具体学校、课程、价格、校区、退费/请假规则，或需要引用话术依据，"
            "先调用 search_knowledge 检索；普通寒暄和一般沟通不检索。若与上次资料主题相同，沿用已有资料，不要重复检索；只有主题发生变化或此前资料明显不适用时才再次检索。拿到工具结果后再输出。"
            "涉及事实时只能引用检索结果；无结果时在references/not_found等内部字段体现，script里对应未知的具体数据使用‘xxx’占位，绝不能把检索状态写进面向客户的话术。"
            "开练前检索概括用于理解场景，不能作为客户已确认的事实或机构承诺；涉及课程、价格和政策的信息需要引用时，必须先检索知识库核实。"
            + price_mode_rules +
            "最终只输出JSON：{phase, focus, parent_facts:[...], unknowns:[...], next_step, reminder, script, references:[{source,text}], not_found}。"
            "focus/next_step/reminder/script简短且针对本轮。parent_facts和unknowns必须反映完整近期对话，不得丢弃仍有效的已知事实。references只能来自工具结果或传入的上一轮已核实资料。phase取Situation/Problem/Implication/Need-payoff之一。"
        )},
        {"role": "user", "content": f"这是第 {state.get('round_number', 0)} 轮完整对话。\n当前训练模式：{training_mode}\n当前阶段：{state.get('phase', 'discovery')}\n价格比较资料：{json.dumps(price_context, ensure_ascii=False) if price_context else '无'}\n开练前背景资料：{json.dumps(preparation_background, ensure_ascii=False) if preparation_background else '无'}\n上一轮侧栏：{json.dumps(previous_summary, ensure_ascii=False)}\n上次检索主题：{state.get('last_search_query') or '无'}\n\n{state.get('known_facts') or '【已知事实】暂无'}\n\n最近对话：\n{state['transcript']}\n已核实资料：\n{facts}"},
    ]


async def _analyze(state: GuidanceState) -> dict[str, Any]:
    response = await get_minimax_service().chat(
        _coach_prompt(state), model="MiniMax-M3", temperature=0.2, max_tokens=700,
        tools=SEARCH_TOOL if not state.get("search_attempted") else None,
    )
    try:
        result = json.loads(response)
    except (TypeError, json.JSONDecodeError):
        result = {}
    if result.get("type") == "function_call":
        calls = result.get("tool_calls") or []
        if calls:
            return {"tool_call": calls[0]}
    return {"draft": _json_object(response), "tool_call": {}}


async def _search(state: GuidanceState) -> dict[str, Any]:
    call = state.get("tool_call") or {}
    function = call.get("function", {})
    if function.get("name") != "search_knowledge":
        return {"search_attempted": True, "references": [], "tool_call": {}}
    query = ""
    try:
        raw_args = function.get("arguments") or {}
        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        if not isinstance(args, dict):
            args = {}
        query = str(args.get("query", ""))[:240]
        from app.services.knowledge.tools import execute_search_knowledge
        raw = await asyncio.to_thread(
            execute_search_knowledge, query,
            str(args.get("category", "all")), min(max(int(args.get("top_k", 3)), 1), 4),
        )
        parsed = json.loads(raw)
        rows = parsed.get("results", []) if isinstance(parsed, dict) else []
        refs = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            content = row.get("text") or row.get("excerpt") or row.get("content") or ""
            if isinstance(content, list):
                content = "\n".join(str(part) for part in content if part)
            if content:
                refs.append({
                    "source": str(row.get("source") or row.get("document") or "知识库资料"),
                    "text": str(content),
                })
        refs = refs[:4]
        return {"references": refs, "search_attempted": True, "last_search_query": query, "tool_call": {}}
    except Exception:
        logger.exception("SPIN guidance knowledge search failed")
        return {"references": [], "search_attempted": True, "search_error": True,
                "last_search_query": query, "tool_call": {}}


def _route(state: GuidanceState) -> str:
    return "search" if state.get("tool_call") and not state.get("search_attempted") else "finish"


_builder = StateGraph(GuidanceState)
_builder.add_node("analyze", _analyze)
_builder.add_node("search", _search)
_builder.add_edge(START, "analyze")
_builder.add_conditional_edges("analyze", _route, {"search": "search", "finish": END})
_builder.add_edge("search", "analyze")
_graph = _builder.compile()


def _normalize(result: dict[str, Any], training_mode: str = "full") -> dict[str, Any]:
    draft = result.get("draft") or {}
    refs = result.get("references") or []
    facts = draft.get("parent_facts") if isinstance(draft.get("parent_facts"), list) else []
    unknowns = draft.get("unknowns") if isinstance(draft.get("unknowns"), list) else []
    clean_refs = [{"source": str(ref.get("source", "知识库资料")), "text": str(ref.get("text", ""))[:600]}
                  for ref in refs if isinstance(ref, dict) and ref.get("text")]
    price_mode = training_mode == "price_objection"
    return {
        "phase": str(draft.get("phase") or "Situation")[:24],
        "focus": str(draft.get("focus") or ("确认客户在和什么相比以及真实价格差距" if price_mode else "继续倾听对方的学习需求"))[:100],
        "parent_facts": [str(item)[:100] for item in facts[:6]],
        "unknowns": [str(item)[:100] for item in unknowns[:6]],
        "next_step": str(draft.get("next_step") or ("先确认客户说贵是比较预算、竞品还是价值不清楚" if price_mode else "用开放问题了解对方最关心的目标"))[:120],
        "reminder": str(draft.get("reminder") or ("不要直接降价或虚构优惠，先问清和什么相比、怎么收费" if price_mode else "先回应对方的顾虑，再追问具体影响"))[:120],
        "script": _customer_facing_script(
            draft.get("script") or ("您说价格偏高，主要是和预算比，还是和其他方案比？" if price_mode else "这学期最希望在哪方面看到进步？"),
            training_mode,
        ),
        "references": clean_refs,
        "not_found": bool(result.get("search_attempted")) and not clean_refs,
        "searched": bool(result.get("search_attempted")),
        "search_error": bool(result.get("search_error")),
        "round_number": int(result.get("round_number") or 0),
        "last_search_query": result.get("last_search_query", ""),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


async def update_guidance(session_id: str, context: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """Run a bounded tool-calling LangGraph agent and publish to the active socket."""
    from app.websocket.manager import manager, session_manager

    try:
        previous = getattr(manager, "_spin_guidance", {}).get(session_id, {})
        context = context if context is not None else (session_manager.get_context(session_id) or [])
        recent = context[-20:]
        round_number = sum(1 for row in context if row.get("role") == "user")
        info = session_manager.get_session_info(session_id) or {}
        phase = info.get("current_phase") or "discovery"
        training_mode = (info.get("customer_context") or {}).get("training_mode", "full")
        preparation = (info.get("customer_context") or {}).get("preparation") or {}
        raw_background = (info.get("customer_context") or {}).get("preparation_background") or {}
        preparation_background = []
        if isinstance(raw_background, dict):
            if raw_background.get("overview"):
                overview = raw_background["overview"]
                if isinstance(overview, dict):
                    preparation_background.append({
                        "title": str(overview.get("title") or raw_background.get("organization") or "机构背景")[:100],
                        "summary": str(overview.get("summary") or "")[:500],
                        "caveat": "公开背景材料，仅供了解场景",
                    })
            elif raw_background.get("basic_background"):
                preparation_background.append({
                    "title": str(raw_background.get("organization") or "背景资料")[:100],
                    "summary": str(raw_background["basic_background"])[:500],
                    "caveat": "开练前填写的背景资料",
                })
            preparation_background = [
                {
                    "title": str(item.get("title") or "")[:100],
                    "summary": str(item.get("summary") or "")[:500],
                    "caveat": str(item.get("caveat") or "")[:300],
                }
                for item in (preparation_background + (raw_background.get("insights") or []))[:6]
                if isinstance(item, dict)
            ]
        price_context = {
            key: preparation.get(key, "")
            for key in ("price_brand_a", "price_brand_b", "price_brand_c", "price_comparison_aspect", "price_concern")
            if preparation.get(key)
        }
        customer_label = str(preparation.get("target") or "客户")[:60]
        transcript = "\n".join(
            f"{customer_label if row.get('role') in ('ai', 'assistant') else '销售'}：{str(row.get('content') or '')[:420]}"
            for row in recent if row.get("role") in ("user", "ai", "assistant")
        )[-6000:]

        # 已知事实：对练前的准备信息 + 对练中已确认的槽位 + 已问过的话题
        from app.services.conversation import known_facts as known_facts_rules

        deal_state = None
        try:
            from app.services.conversation.deal_graph import load_state
            deal_state = load_state(session_id)
        except Exception:
            deal_state = None
        ledger_text = ""
        try:
            from app.services.conversation import dialogue_ledger
            ledger = dialogue_ledger.build_ledger(context)
            ledger_text = dialogue_ledger.render_ledger(
                ledger,
                customer_facts=dialogue_ledger.facts_from_deal_state(deal_state),
            )
        except Exception:
            ledger_text = ""
        known_facts_text = known_facts_rules.build_known_facts(
            preparation=preparation, deal_state=deal_state, ledger_text=ledger_text,
        )

        result = await _graph.ainvoke({
                                        "transcript": transcript,
                                        "phase": phase,
                                        "training_mode": training_mode,
                                        "price_context": price_context,
                                        "round_number": round_number,
                                        "previous_guidance": previous,
                                        "references": previous.get("references", []),
                                        "last_search_query": previous.get("last_search_query", ""),
                                        "known_facts": known_facts_text,
                                        "preparation_background": preparation_background,
                                    },
                                      config={"recursion_limit": 5})
        guidance = _normalize(result, training_mode)
        latest_reply = next((row for row in reversed(context)
                             if row.get("role") in ("ai", "assistant")), {})
        guidance["reply_id"] = latest_reply.get("id", "")
        guidance["reply_content"] = str(latest_reply.get("content") or "")[:240]
        if known_facts_text:
            guidance["known_facts"] = known_facts_text
        states = getattr(manager, "_spin_guidance", None)
        if states is None:
            manager._spin_guidance = states = {}
        states[session_id] = guidance
        await manager.send_message(session_id, {"type": "spin_guidance", "data": guidance})
        return guidance
    except Exception:
        logger.exception("SPIN guidance update failed for session")
        return None
