"""
Practice API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from typing import Optional, List
from uuid import UUID, uuid4
from pathlib import Path
from datetime import datetime, timezone
import asyncio
import time

from app.config import settings
from app.database import get_db
from app.core.security import get_current_user, get_current_user_optional
from app.models.user import User
from app.models.practice import (
    Scenario, PracticeSession, AIClientRole,
    PracticeMessage, PracticeSummary, PracticeReport, PracticeTopic, PracticeFinalEvaluation, PracticeTimer,
)
from app.services.books import review_summary
from app.services.conversation.topics import prepare_topics, question_key
from app.schemas.practice import (
    ScenarioCreate,
    ScenarioUpdate,
    ScenarioResponse,
    ScenarioListResponse,
    SessionCreate,
    SessionResponse,
    SessionCreateResponse,
    MessageResponse,
    SessionListItem,
    SessionListResponse,
    DashboardStats,
    HistoryStats,
    HistoryStatsResponse,
    AIClientRoleCreate,
    AIClientRoleResponse
)

class EndSessionRequest(BaseModel):
    """结束会话时可显式指定结单结果。

    result 取值：won / trial / lost_explicit / lost_soft / incomplete。
    不传则由后端按最后的对练推进状态自动推断。
    """
    result: Optional[str] = None


class MilestoneCompleteRequest(BaseModel):
    """里程碑结果：试听 satisfied/neutral/unsatisfied；测评 matched/gap/weak。"""
    outcome: str


async def require_practice_access(request: Request, db: Session = Depends(get_db),
                                  current_user: User = Depends(get_current_user)):
    """Every practice route requires login; session routes require ownership."""
    session_id = request.path_params.get("session_id")
    if session_id:
        session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
        if session is None or session.user_id != current_user.id:
            raise HTTPException(status_code=404, detail="会话不存在")
    if request.method in {"POST", "PUT", "DELETE", "PATCH"} and any(
        part in request.url.path for part in ("/scenarios", "/roles")
    ):
        if current_user.role not in {"admin", "pm", "fae"} and not current_user.is_superuser:
            raise HTTPException(status_code=403, detail="需要场景管理权限")


router = APIRouter(prefix="/practice", tags=["话术对练"],
                   dependencies=[Depends(require_practice_access)])


# ============== Scenario Endpoints ==============

@router.get("/scenarios", response_model=ScenarioListResponse)
async def get_scenarios(
    category: Optional[str] = None,
    sub_category: Optional[str] = None,
    type: Optional[str] = None,
    is_builtin: Optional[bool] = None,
    db: Session = Depends(get_db)
):
    """
    获取场景列表

    - 支持按行业分类、产品线分类、场景类型筛选
    - 内置场景优先展示
    """
    query = db.query(Scenario).filter(Scenario.status == "approved")

    if category:
        query = query.filter(Scenario.category == category)
    if sub_category:
        query = query.filter(Scenario.sub_category == sub_category)
    if type:
        query = query.filter(Scenario.type == type)
    if is_builtin is not None:
        query = query.filter(Scenario.is_builtin == is_builtin)

    scenarios = query.order_by(Scenario.is_builtin.desc(), Scenario.created_at.desc()).all()

    return ScenarioListResponse(
        data=[ScenarioResponse.model_validate(s) for s in scenarios],
        total=len(scenarios)
    )


@router.get("/scenarios/{scenario_id}", response_model=ScenarioResponse)
async def get_scenario(scenario_id: UUID, db: Session = Depends(get_db)):
    """获取单个场景详情"""
    scenario = db.query(Scenario).filter(Scenario.id == str(scenario_id)).first()
    if not scenario:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="场景不存在"
        )
    return scenario


@router.post("/scenarios", response_model=ScenarioResponse, status_code=status.HTTP_201_CREATED)
async def create_scenario(
    scenario: ScenarioCreate,
    db: Session = Depends(get_db)
):
    """创建新场景（管理员/PM/FAE）"""
    db_scenario = Scenario(**scenario.model_dump())
    db.add(db_scenario)
    db.commit()
    db.refresh(db_scenario)
    return db_scenario


@router.put("/scenarios/{scenario_id}", response_model=ScenarioResponse)
async def update_scenario(
    scenario_id: UUID,
    scenario_update: ScenarioUpdate,
    db: Session = Depends(get_db)
):
    """更新场景"""
    db_scenario = db.query(Scenario).filter(Scenario.id == str(scenario_id)).first()
    if not db_scenario:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="场景不存在"
        )

    update_data = scenario_update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(db_scenario, key, value)

    db.commit()
    db.refresh(db_scenario)
    return db_scenario


@router.delete("/scenarios/{scenario_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_scenario(scenario_id: UUID, db: Session = Depends(get_db)):
    """删除场景（仅非内置场景）"""
    db_scenario = db.query(Scenario).filter(Scenario.id == str(scenario_id)).first()
    if not db_scenario:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="场景不存在"
        )

    if db_scenario.is_builtin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="内置场景不能删除"
        )

    db.delete(db_scenario)
    db.commit()


# ============== Session Endpoints ==============

@router.post("/sessions", response_model=SessionCreateResponse)
async def create_session(
    session_data: SessionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    创建对练会话

    - 验证场景存在
    - 初始化会话
    - 生成WebSocket URL
    - 触发AI客户首句话
    """
    # Verify scenario exists
    scenario = db.query(Scenario).filter(
        Scenario.id == str(session_data.scenario_id),
        Scenario.status == "approved"
    ).first()

    if not scenario:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="场景不存在或未审核通过"
        )

    mode = (session_data.customer_context or {}).get('training_mode', 'full')
    if mode not in ('full', 'rejection', 'price_objection', 'follow_up'):
        raise HTTPException(status_code=422, detail='未知训练模块')
    prepared = (session_data.customer_context or {}).get("preparation")
    if prepared is not None:
        try:
            profile = PreparationProfile(**prepared)
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="对象信息格式不正确")
        if not profile.ready:
            raise HTTPException(status_code=422, detail="请补充产品或服务、对象身份和练习目标")
        if mode == 'price_objection' and not profile.price_ready:
            raise HTTPException(status_code=422, detail="价格模式请补充 A/B 品牌、价格比较方面和客户的具体价格顾虑")
        session_data.customer_context["preparation"] = profile.model_dump()
        session_data.customer_context["preparation_material_on_demand"] = True

    # Create practice session
    # Use default anonymous user if not provided
    effective_user_id = current_user.id
    db_session = PracticeSession(
        scenario_id=str(session_data.scenario_id),
        user_id=effective_user_id,
        role_config=session_data.role_config.model_dump(),
        customer_context=session_data.customer_context,
        investigation_result=session_data.investigation_result,
        user_context=session_data.user_context,
        status="active"
    )
    db.add(db_session)
    if session_data.prepared_topics:
        db.flush()
        _add_topics(db, db_session.id, [topic.model_dump() for topic in session_data.prepared_topics])
    db.commit()
    db.refresh(db_session)

    # Generate personalized first message based on SPIN context
    if session_data.customer_context:
        industry = session_data.customer_context.get("industry", "")
        pain_points = session_data.customer_context.get("pain_points", [])
        pain_text = "；".join(pain_points[:3]) if pain_points else ""
        first_message = f"您好！关于{industry}行业的{pain_text}问题，我们可以详细聊聊。"
    elif session_data.investigation_result:
        # Fallback to investigation result
        name = session_data.investigation_result.get("name", scenario.name)
        title = session_data.investigation_result.get("title", "")
        company = session_data.investigation_result.get("company", "")
        first_message = f"您好，我是{name}，{title}@{company}。请问有什么可以帮助您的？"
    else:
        first_message = f"您好，我是{scenario.name}场景的AI客户。请问您想了解什么？"

    return SessionCreateResponse(
        session_id=db_session.id,
        websocket_url=f"/ws/practice/{db_session.id}",
        first_message=first_message
    )


@router.get("/sessions/{session_id}", response_model=SessionResponse)
async def get_session(session_id: UUID, db: Session = Depends(get_db)):
    """获取会话详情"""
    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="会话不存在"
        )

    response = SessionResponse.model_validate(session)
    response.role_config = {key: value for key, value in (session.role_config or {}).items() if key != '__persona'}
    response.persona = (session.role_config or {}).get('__persona')
    return response


@router.get('/sessions/{session_id}/messages', response_model=List[MessageResponse])
async def get_session_messages(session_id: UUID, db: Session = Depends(get_db)):
    """Owned conversation history; settings are available from session detail."""
    return (db.query(PracticeMessage)
            .filter(PracticeMessage.session_id == str(session_id))
            .order_by(PracticeMessage.created_at, PracticeMessage.id).all())


@router.get('/sessions/{session_id}/messages/{message_id}/audio')
async def get_session_message_audio(session_id: UUID, message_id: UUID, db: Session = Depends(get_db)):
    """Stream a saved voice recording only to the owner of its practice session."""
    message = (db.query(PracticeMessage)
               .filter(PracticeMessage.id == str(message_id),
                       PracticeMessage.session_id == str(session_id)).first())
    if message is None or not message.audio_url:
        raise HTTPException(status_code=404, detail='语音文件不存在')
    relative = Path(message.audio_url)
    if relative.is_absolute() or '..' in relative.parts:
        raise HTTPException(status_code=404, detail='语音文件不存在')
    root = Path(settings.PRACTICE_AUDIO_DIR).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file() or path.is_symlink():
        raise HTTPException(status_code=404, detail='语音文件不存在')
    media_type = {
        '.webm': 'audio/webm', '.ogg': 'audio/ogg', '.wav': 'audio/wav',
        '.mp3': 'audio/mpeg', '.m4a': 'audio/mp4',
    }.get(path.suffix.lower(), 'application/octet-stream')
    return FileResponse(path, media_type=media_type,
                        headers={'Cache-Control': 'private, no-store'})


@router.get("/sessions/{session_id}/deal-state")
async def get_deal_state(session_id: UUID, db: Session = Depends(get_db)):
    """读取对练推进状态：阶段、槽位、覆盖率、缺口、结单结果。

    会话进行中读内存快照，历史会话回退到 practice_deal_states 表。
    """
    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")

    from app.services.conversation import deal_graph, deal_state

    state = deal_graph.load_state(str(session_id))
    prepared = (session.customer_context or {}).get('preparation') or {}
    if state is None:
        state = deal_state.new_state(deal_state.infer_template_from_context(prepared.get('grade'), prepared.get('product')))
    return deal_state.build_progress_payload({**state, "slots": deal_state.seed_slots_from_preparation(state.get("slots"), prepared)})


@router.post("/sessions/{session_id}/milestones/{milestone_id}/complete")
async def complete_milestone_endpoint(session_id: UUID, milestone_id: str,
                                      payload: MilestoneCompleteRequest,
                                      db: Session = Depends(get_db)):
    """学员确认"试听/测评已完成"并选择结果 → 时间线推进，AI 家长进入下一幕。"""
    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")

    from app.services.conversation import deal_graph

    try:
        return await deal_graph.complete_milestone(str(session_id), milestone_id, payload.outcome)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None


@router.post("/sessions/{session_id}/milestones/{milestone_id}/reopen")
async def reopen_milestone_endpoint(session_id: UUID, milestone_id: str,
                                    db: Session = Depends(get_db)):
    """撤销完成状态（点错了改期重来）。"""
    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")

    from app.services.conversation import deal_graph

    try:
        return await deal_graph.reopen_milestone(str(session_id), milestone_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None


class TimerReport(BaseModel):
    """前端上报的累计计时（秒）。暂停时间不计入 seconds。"""
    seconds: int = 0
    paused_seconds: int = 0


def _timer_seconds(db: Session, session_ids: list[str]) -> dict[str, int]:
    if not session_ids:
        return {}
    return {row.session_id: int(row.seconds or 0) for row in db.query(PracticeTimer).filter(
        PracticeTimer.session_id.in_(session_ids)).all()}


@router.get("/sessions/{session_id}/timer")
async def get_practice_timer(session_id: UUID, db: Session = Depends(get_db)):
    """读取该会话已累计的练习秒数（重新进入对话时用来续上计时）。"""
    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")

    timer = db.query(PracticeTimer).filter(PracticeTimer.session_id == str(session_id)).first()
    return {
        "session_id": str(session_id),
        "seconds": int((timer.seconds if timer else 0) or 0),
        "paused_seconds": int((timer.paused_seconds if timer else 0) or 0),
    }


@router.post("/sessions/{session_id}/timer")
async def report_practice_timer(session_id: UUID, payload: TimerReport,
                               db: Session = Depends(get_db)):
    """上报对话页实际停留秒数。

    前端每 30 秒上报一次，取「历史最大值」而不是累加，
    这样重复上报、页面刷新都不会把时长算重。
    """
    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")

    seconds = max(0, min(int(payload.seconds or 0), 86400))
    paused = max(0, min(int(payload.paused_seconds or 0), 86400))

    timer = db.query(PracticeTimer).filter(PracticeTimer.session_id == str(session_id)).first()
    if timer is None:
        timer = PracticeTimer(session_id=str(session_id), seconds=seconds, paused_seconds=paused)
        db.add(timer)
    else:
        timer.seconds = max(int(timer.seconds or 0), seconds)
        timer.paused_seconds = max(int(timer.paused_seconds or 0), paused)
    db.commit()
    return {"session_id": str(session_id), "seconds": int(timer.seconds or 0)}


class TopicAnsweredRequest(BaseModel):
    """手动勾选话题卡是否已问到。"""
    answered: bool = True


def _topic_payload(topic, slot_filled: bool = False) -> dict:
    return {
        "id": topic.id,
        "code": topic.code,
        "label": topic.label,
        "stage": topic.stage,
        "priority": topic.priority,
        "question": topic.question,
        "why": topic.why,
        "answered": bool(topic.answered or slot_filled),
    }


def _filled_slot_codes(db: Session, session: PracticeSession) -> set:
    """对练中已抽到的槽位，用来把话题卡自动划掉。"""
    from app.models.practice import PracticeDealState

    from app.services.conversation.deal_state import seed_slots_from_preparation, is_filled
    state = db.get(PracticeDealState, session.id)
    preparation = (session.customer_context or {}).get('preparation') or {}
    slots = seed_slots_from_preparation(state.slots if state else {}, preparation)
    return {code for code in slots if is_filled(slots, code)}


def _add_topics(db: Session, session_id, topics):
    for index, item in enumerate(topics):
        db.add(PracticeTopic(
            session_id=str(session_id), sort_order=index, code=item["code"], label=item["label"],
            stage=item["stage"], priority=item["priority"], question=item["question"], why=item["why"],
        ))


def _session_topics(db: Session, session_id):
    return (
        db.query(PracticeTopic)
        .filter(PracticeTopic.session_id == str(session_id))
        .order_by(PracticeTopic.sort_order)
        .all()
    )


def _checklist(rows, filled: set) -> dict:
    groups = {}
    for row in rows:
        groups.setdefault(question_key(row.question), []).append(row)
    topics = []
    for group in groups.values():
        representative = next((row for row in group if row.code in filled), group[0])
        answered = representative.code in filled or any(row.answered for row in group)
        topics.append(_topic_payload(representative, answered))
    return {"topics": topics, "total": len(topics)}


@router.get("/sessions/{session_id}/topics")
async def list_topics(session_id: UUID, db: Session = Depends(get_db)):
    """侧栏「我的问题清单」：话题卡 + 是否已问到。"""
    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    from app.services import books as book_methods
    filled = _filled_slot_codes(db, session)
    rows = _session_topics(db, session_id)
    context = session.customer_context or {}
    method = book_methods.preparation_outline(
        context.get("preparation") or {}, context.get("training_mode", "full"))
    return {**_checklist(rows, filled), "method": method}


@router.post("/sessions/{session_id}/topics/generate")
async def generate_topics_endpoint(session_id: UUID, db: Session = Depends(get_db)):
    """根据访前准备生成话题卡；已生成过则直接返回。"""
    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")

    from app.services import books as book_methods
    context = session.customer_context or {}
    method = book_methods.preparation_outline(
        context.get("preparation") or {}, context.get("training_mode", "full"))
    existing = _session_topics(db, session_id)
    if existing:
        filled = _filled_slot_codes(db, session)
        return {**_checklist(existing, filled), "generated": False, "method": method}

    profile = context.get("preparation") or {}
    background = context.get("preparation_background")

    generated = await prepare_topics({**profile, "training_mode": context.get("training_mode", "full")}, background)
    # Serialize the final existence check with other writers (including on SQLite).
    db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).update(
        {PracticeSession.status: PracticeSession.status}, synchronize_session=False)
    if _session_topics(db, session_id):
        return {**await list_topics(session_id, db), "generated": False}
    _add_topics(db, session_id, generated)
    db.commit()

    rows = _session_topics(db, session_id)
    return {**_checklist(rows, _filled_slot_codes(db, session)), "generated": True, "method": method}


@router.patch("/topics/{topic_id}")
async def update_topic_answered(topic_id: UUID, payload: TopicAnsweredRequest,
                                db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """手动勾选/取消话题卡。"""
    topic = (db.query(PracticeTopic).join(PracticeSession, PracticeTopic.session_id == PracticeSession.id)
             .filter(PracticeTopic.id == str(topic_id), PracticeSession.user_id == current_user.id).first())
    if topic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="话题不存在")
    key = question_key(topic.question)
    for row in _session_topics(db, topic.session_id):
        if question_key(row.question) == key:
            row.answered = payload.answered
    db.commit()
    return _topic_payload(topic)


@router.post("/sessions/{session_id}/end")
async def end_session(session_id: UUID, payload: EndSessionRequest | None = None,
                      db: Session = Depends(get_db)):
    """结束对练会话"""
    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="会话不存在"
        )

    if session.status == "completed":
        return _percentage_scores(await get_session_summary(session_id, db))

    session.status = "completed"
    session.ended_at = datetime.utcnow()
    db.commit()

    # 结算结单结果（成交/约试听/明确拒绝/考虑中/提前终止）并落库
    try:
        import asyncio
        from app.services.conversation.deal_graph import finalize as finalize_deal
        await asyncio.to_thread(finalize_deal, str(session_id), payload.result if payload else None)
    except Exception:
        import logging
        logging.getLogger(__name__).warning("deal finalize failed", exc_info=True)

    return _percentage_scores(await get_session_summary(session_id, db))


def _percentage_scores(summary):
    """The end-session and PDF formats use percentages; the review uses 4 × 10."""
    return {
        **summary,
        "overall_score": round(summary["overall_score"] * 2.5, 1),
        **{f"{stage}_score": summary[f"{stage}_score"] * 10
           for stage in ("situation", "problem", "implication", "need_payoff")},
    }


# ============== AI Client Role Endpoints ==============

@router.get("/roles", response_model=List[AIClientRoleResponse])
async def get_roles(db: Session = Depends(get_db)):
    """获取AI客户角色列表"""
    roles = db.query(AIClientRole).all()
    return roles


@router.post("/roles", response_model=AIClientRoleResponse, status_code=status.HTTP_201_CREATED)
async def create_role(role: AIClientRoleCreate, db: Session = Depends(get_db)):
    """创建AI客户角色配置"""
    db_role = AIClientRole(**role.model_dump())
    db.add(db_role)
    db.commit()
    db.refresh(db_role)
    return db_role


@router.get("/roles/{role_id}", response_model=AIClientRoleResponse)
async def get_role(role_id: UUID, db: Session = Depends(get_db)):
    """获取单个角色详情"""
    role = db.query(AIClientRole).filter(AIClientRole.id == role_id).first()
    if not role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="角色不存在"
        )
    return role


# ============== Phase Summary Endpoints ==============


def _parse_evaluation_json(raw: str) -> dict:
    """
    解析 LLM 返回的评价 JSON。
    LLM 有时会包在 ```json ... ``` 代码块里，有时夹杂前后文字。
    本函数尽量宽容地抽取 JSON 对象。
    """
    import json, re
    if not raw:
        return {}
    s = raw.strip()
    # 1) 优先尝试直接 parse
    try:
        return json.loads(s)
    except Exception:
        pass
    # 2) 提取 ```json ... ``` 块
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            pass
    # 3) 找第一个 { 到最后一个 } 之间
    start = s.find("{")
    end = s.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(s[start:end+1])
        except Exception:
            pass
    return {}


def _aggregate_knowledge_refs(context, session_id: str = None):
    """Collect unique knowledge_refs entries.

    Two sources of references:
    1. The in-memory context entries with role="knowledge_refs" (legacy).
    2. The side-channel dict on the connection manager (`_knowledge_refs`).
       The LLM API rejects the "knowledge_refs" role so we can no longer
       put these into the LLM context itself; instead they're stashed
       on the manager. We read from there when session_id is provided.

    We dedupe by (source, chapter, section, excerpt prefix) so the report
    doesn't repeat the same reference multiple times.
    """
    seen = set()
    aggregated = []

    # 1) New side-channel: manager._knowledge_refs[session_id]
    if session_id:
        try:
            from app.websocket.manager import manager as _manager
            side = getattr(_manager, '_knowledge_refs', None) or {}
            for ref in side.get(session_id, []) or []:
                key = (
                    ref.get("source"),
                    ref.get("chapter"),
                    ref.get("section"),
                    (ref.get("excerpt") or "")[:60],
                )
                if key in seen:
                    continue
                seen.add(key)
                aggregated.append(ref)
        except Exception:
            pass

    # 2) Legacy: in-context role=knowledge_refs entries
    for msg in context or []:
        if msg.get("role") != "knowledge_refs":
            continue
        for ref in msg.get("content") or []:
            key = (
                ref.get("source"),
                ref.get("chapter"),
                ref.get("section"),
                (ref.get("excerpt") or "")[:60],
            )
            if key in seen:
                continue
            seen.add(key)
            aggregated.append(ref)
    return aggregated

@router.post("/sessions/{session_id}/phases/{phase}/summary")
async def get_phase_summary(
    session_id: UUID,
    phase: str,
    db: Session = Depends(get_db)
):
    """
    获取指定阶段的AI总结

    - phase: opening | discovery | needs | proposal | closing
    - 基于该阶段的消息生成AI总结
    """
    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="会话不存在"
        )

    # Get conversation context from session manager
    from app.websocket.manager import session_manager
    context = session_manager.get_context(str(session_id))

    # 如果 session 已结束（WS 断开），从 DB 持久化的 messages 重建 context
    if not context:
        db_messages = (
            db.query(PracticeMessage)
            .filter(PracticeMessage.session_id == str(session_id))
            .order_by(PracticeMessage.created_at)
            .all()
        )
        context = [
            {"role": m.role, "content": m.content} for m in db_messages
        ]

    # Fallback to database if session manager has no context
    if not context:
        db_messages = db.query(PracticeMessage).filter(
            PracticeMessage.session_id == str(session_id)
        ).order_by(PracticeMessage.created_at).all()

        if db_messages:
            context = [
                {"role": msg.role, "content": msg.content, "timestamp": msg.created_at.isoformat()}
                for msg in db_messages
            ]
            # Also populate session manager with database context
            for msg in db_messages:
                session_manager.add_message(str(session_id), msg.role, msg.content)

    if not context:
        return {
            "session_id": str(session_id),
            "overall_score": 0,
            "situation_score": 0,
            "problem_score": 0,
            "implication_score": 0,
            "need_payoff_score": 0,
            "key_strengths": [],
            "areas_for_improvement": [],
            "next_practice_focus": "暂无对话记录"
        }

    # Map "ai" to "assistant" for MiniMax API
    context = [{**msg, "role": "assistant"} if msg.get("role") == "ai" else msg for msg in context]

    # Call handler to generate SPIN evaluation
    from app.services.conversation.handler import get_conversation_handler
    handler = get_conversation_handler()

    # Get customer type from session
    role_config = session.role_config or {}
    personality = role_config.get("personality", "decisive")
    personality_map = {
        "rational": "analytical",
        "emotional": "expressive",
        "hesitant": "amiable",
        "decisive": "assertive"
    }
    customer_type = personality_map.get(personality, "assertive")

    # Generate evaluation using knowledge base
    evaluation = await handler.evaluate_conversation(
        context, customer_type, (session.customer_context or {}).get('training_mode', 'full')
    )

    # 解析 LLM JSON（统一用 _parse_evaluation_json 处理 markdown/裸 JSON 各种格式）
    eval_data = _parse_evaluation_json(evaluation)
    situation_score = (eval_data.get('situation_score') or 0) * 10
    problem_score = (eval_data.get('problem_score') or 0) * 10
    implication_score = (eval_data.get('implication_score') or 0) * 10
    need_payoff_score = (eval_data.get('need_payoff_score') or 0) * 10
    good_points = eval_data.get('key_strengths') or []
    improvements = eval_data.get('areas_for_improvement') or []
    suggestions = eval_data.get('next_practice_focus') or []
    if isinstance(good_points, str):
        good_points = [good_points]
    if isinstance(improvements, str):
        improvements = [improvements]
    if isinstance(suggestions, str):
        suggestions = [suggestions]

    overall_score = (situation_score + problem_score + implication_score + need_payoff_score) / 4

    # Aggregate knowledge_refs from the conversation context (per AI turn).
    # Deduplicate by source+chapter+section so the report doesn't list the
    # same reference multiple times.
    seen_keys = set()
    aggregated_refs = []
    for msg in context:
        if msg.get("role") != "knowledge_refs":
            continue
        for ref in msg.get("content", []):
            key = (ref.get("source"), ref.get("chapter"), ref.get("section"), ref.get("excerpt", "")[:60])
            if key in seen_keys:
                continue
            seen_keys.add(key)
            aggregated_refs.append(ref)

    # Get phase label
    phase_labels = {
        "opening": "开场破冰",
        "discovery": "需求挖掘",
        "needs": "方案呈现",
        "proposal": "促成成交",
        "closing": "复盘总结"
    }

    return {
        "session_id": str(session_id),
        "phase": phase,
        "phase_label": phase_labels.get(phase, phase),
        "overall_score": round(overall_score, 1),
        "situation_score": situation_score,
        "problem_score": problem_score,
        "implication_score": implication_score,
        "need_payoff_score": need_payoff_score,
        "good_points": good_points,
        "improvements": improvements,
        "suggestions": suggestions,
        "knowledge_refs": aggregated_refs,
        **review_summary(context, session.customer_context),
    }


@router.get("/sessions/{session_id}/summary")
async def get_session_summary(
    session_id: UUID,
    db: Session = Depends(get_db)
):
    """
    获取会话的整体总结 - 基于SPIN评价
    """
    saved = db.get(PracticeFinalEvaluation, str(session_id))
    if saved:
        return saved.feedback

    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="会话不存在"
        )

    # Get conversation context from session manager
    from app.websocket.manager import session_manager
    context = session_manager.get_context(str(session_id))

    # 如果 session 已结束（WS 断开），从 DB 持久化的 messages 重建 context
    if not context:
        db_messages = (
            db.query(PracticeMessage)
            .filter(PracticeMessage.session_id == str(session_id))
            .order_by(PracticeMessage.created_at)
            .all()
        )
        context = [
            {"role": m.role, "content": m.content} for m in db_messages
        ]

    if not context:
        return {
            "session_id": str(session_id),
            "overall_score": 0,
            "situation_score": 0,
            "problem_score": 0,
            "implication_score": 0,
            "need_payoff_score": 0,
            "key_strengths": [],
            "areas_for_improvement": [],
            "next_practice_focus": "暂无对话记录"
        }

    # Map "ai" to "assistant" for MiniMax API
    context = [{**msg, "role": "assistant"} if msg.get("role") == "ai" else msg for msg in context]

    # Call handler to generate SPIN evaluation
    from app.services.conversation.handler import get_conversation_handler
    handler = get_conversation_handler()

    # Get customer type from session
    role_config = session.role_config or {}
    personality = role_config.get("personality", "decisive")
    personality_map = {
        "rational": "analytical",
        "emotional": "expressive",
        "hesitant": "amiable",
        "decisive": "assertive"
    }
    customer_type = personality_map.get(personality, "assertive")

    # Generate evaluation
    evaluation = await handler.evaluate_conversation(
        context, customer_type, (session.customer_context or {}).get('training_mode', 'full')
    )

    # 解析 LLM 返回的 JSON（强约束：handler 端 prompt 已固定 schema）
    parsed = _parse_evaluation_json(evaluation)

    situation_score = parsed.get("situation_score", 0) or 0
    problem_score = parsed.get("problem_score", 0) or 0
    implication_score = parsed.get("implication_score", 0) or 0
    need_payoff_score = parsed.get("need_payoff_score", 0) or 0
    overall_score = parsed.get("overall_score") or (
        situation_score + problem_score + implication_score + need_payoff_score
    )

    # 把 LLM 真实输出装到返回 dict
    result = {
        "session_id": str(session_id),
        "overall_score": float(overall_score) if overall_score else 0.0,
        "situation_score": float(situation_score) if situation_score else 0.0,
        "problem_score": float(problem_score) if problem_score else 0.0,
        "implication_score": float(implication_score) if implication_score else 0.0,
        "need_payoff_score": float(need_payoff_score) if need_payoff_score else 0.0,
        "key_strengths": parsed.get("key_strengths") or [],
        "areas_for_improvement": parsed.get("areas_for_improvement") or [],
        "next_practice_focus": parsed.get("next_practice_focus") or "",
        "knowledge_refs": _aggregate_knowledge_refs(context, str(session_id)),
        **review_summary(context, session.customer_context),
    }

    # 把 4 维 * 5 字段（quote/analysis/reference/suggestion/score）拼到顶层
    for stage in ("situation", "problem", "implication", "need_payoff"):
        for field in ("quote", "analysis", "reference", "suggestion"):
            key = f"{stage}_{field}"
            val = parsed.get(key)
            if val:
                result[key] = val
                result.setdefault(stage, {})[field] = val

    # 持久化报告
    try:
        from app.models.practice import PracticeReport
        report = db.query(PracticeReport).filter(
            PracticeReport.session_id == str(session_id)
        ).order_by(PracticeReport.created_at.desc()).first()
        if not report:
            report = PracticeReport(
                session_id=str(session_id),
                communication_score=float(situation_score or 0),
                persuasion_score=float(problem_score or 0),
                closing_score=float(implication_score or 0),
                spin_score=float(need_payoff_score or 0),
            )
            db.add(report)
        else:
            report.communication_score = float(situation_score or 0)
            report.persuasion_score = float(problem_score or 0)
            report.closing_score = float(implication_score or 0)
            report.spin_score = float(need_payoff_score or 0)
        report.key_points = parsed.get("key_strengths") or []
        report.improvements = parsed.get("areas_for_improvement") or []
        report.summary = (parsed.get("next_practice_focus") or "")[:1000]
        if session.status == "completed" and parsed:
            db.add(PracticeFinalEvaluation(session_id=str(session_id), feedback=result))
        db.commit()
    except Exception as e:
        print(f"[REPORT] save failed: {e}")
        db.rollback()
        saved = db.get(PracticeFinalEvaluation, str(session_id))
        if saved:
            return saved.feedback

    return result


@router.get("/sessions/{session_id}/report/pdf")
async def export_report_pdf(
    session_id: UUID,
    db: Session = Depends(get_db)
):
    """Render the full session report as a PDF and return it as a download."""
    from fastapi.responses import Response
    from app.services.report_pdf import render_report_pdf

    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="会话不存在"
        )

    summary = _percentage_scores(await get_session_summary(session_id, db))
    summary["scenario_name"] = session.scenario.name if session.scenario else ""
    summary["role_config"] = session.role_config or {}
    summary["raw_evaluation"] = "\n".join(
        f"{label}：{summary[stage]['analysis']}"
        for stage, label in (("situation", "现状"), ("problem", "问题"), ("implication", "影响"), ("need_payoff", "价值"))
        if summary.get(stage, {}).get("analysis")
    )

    pdf_bytes = render_report_pdf(summary)
    filename = f"salesagent-report-{session_id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(pdf_bytes)),
        },
    )


def _session_scores(db: Session, session_ids) -> dict[str, float]:
    """One percentage per session, preferring its final review over interim summaries."""
    from app.services.analytics.scores import report_percentages
    if not session_ids:
        return {}
    scores = {}
    for summary in db.query(PracticeSummary).filter(PracticeSummary.session_id.in_(session_ids)).order_by(PracticeSummary.created_at):
        value = (summary.scores or {}).get("overall_score")
        if isinstance(value, (int, float)):
            scores[summary.session_id] = value
    for report in db.query(PracticeReport).filter(PracticeReport.session_id.in_(session_ids)).order_by(PracticeReport.created_at):
        marks = report_percentages(report.communication_score, report.persuasion_score, report.closing_score, report.spin_score)
        scores[report.session_id] = round(sum(marks) / 4, 1)
    for final in db.query(PracticeFinalEvaluation).filter(PracticeFinalEvaluation.session_id.in_(session_ids)):
        total = (final.feedback or {}).get("overall_score")
        if isinstance(total, (int, float)):
            scores[final.session_id] = round(total * 2.5, 1)
    return scores


# ============== Session List Endpoints ==============
# NOTE: Using /sessions-list to avoid route conflict with /{session_id}

@router.get("/sessions-list", response_model=SessionListResponse)
async def list_sessions(
    page: int = 1,
    page_size: int = 20,
    status: Optional[str] = None,
    scenario_type: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    获取会话列表（分页）

    - 支持按状态、场景类型筛选
    - 关联场景信息
    - 默认只返回当前用户的会话；admin 可传 ?all=true 看全局
    """
    query = db.query(PracticeSession)
    query = query.filter(PracticeSession.user_id == current_user.id)

    if status:
        query = query.filter(PracticeSession.status == status)
    if scenario_type:
        query = query.join(Scenario).filter(Scenario.type == scenario_type)

    total = query.count()
    sessions = query.order_by(PracticeSession.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()

    # Build session list with scenario info + real aggregates
    session_items = []
    scores = _session_scores(db, [s.id for s in sessions])
    timer_seconds = _timer_seconds(db, [s.id for s in sessions])
    for s in sessions:
        scenario = db.query(Scenario).filter(Scenario.id == str(s.scenario_id)).first()
        score = scores.get(s.id)
        # Real message count
        message_count = (
            db.query(PracticeMessage)
            .filter(PracticeMessage.session_id == s.id)
            .count()
        )
        duration_minutes = timer_seconds.get(s.id, 0) // 60
        session_items.append(SessionListItem(
            id=s.id,
            scenario_id=s.scenario_id,
            scenario_name=scenario.name if scenario else None,
            scenario_type=scenario.type if scenario else None,
            user_id=s.user_id,
            role_config=s.role_config or {},
            status=s.status,
            current_phase=s.current_phase,
            score=score,
            message_count=message_count,
            duration_minutes=duration_minutes,
            created_at=s.created_at,
            ended_at=s.ended_at
        ))

    return SessionListResponse(
        data=session_items,
        total=total,
        page=page,
        page_size=page_size
    )


# ============== Dashboard Stats Endpoints ==============

@router.get("/dashboard/stats", response_model=DashboardStats)
async def get_dashboard_stats(
    user_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    获取仪表盘统计数据（真实聚合）

    - 从 PracticeSummary.overall_score / Report 子分 真实聚合
    - improvement_rate 比较最近 7 天 vs 上一周
    - streak_days 计算连续练习天数
    """
    from datetime import datetime, timedelta

    # 优先 current_user.id（鉴权路径），其次 query 参数（兼容旧调用）
    effective_user_id = current_user.id

    query = db.query(PracticeSession)
    if effective_user_id:
        query = query.filter(PracticeSession.user_id == effective_user_id)

    total_sessions = query.count()

    # Total time
    sessions_for_time = query.all()
    timer_seconds = _timer_seconds(db, [s.id for s in sessions_for_time])
    total_time_seconds = sum(timer_seconds.values())
    total_time_minutes = total_time_seconds // 60

    # Real avg score from PracticeSummary.overall_score
    completed_session_ids = [
        s.id for s in query.filter(PracticeSession.status == "completed").all()
    ]
    scores = _session_scores(db, completed_session_ids)
    real_scores = list(scores.values())
    avg_score = round(sum(real_scores) / len(real_scores), 1) if real_scores else None

    # This week (last 7 days)
    now = datetime.utcnow()
    week_ago = now - timedelta(days=7)
    this_week_query = query.filter(PracticeSession.created_at >= week_ago)
    this_week_sessions = this_week_query.count()
    this_week_time_seconds = sum(timer_seconds.get(s.id, 0) for s in this_week_query.all())
    this_week_time = this_week_time_seconds // 60

    this_week_scores = [scores[s.id] for s in this_week_query.all() if s.id in scores]
    this_week_score = round(sum(this_week_scores) / len(this_week_scores), 1) if this_week_scores else avg_score

    # Improvement rate: last 7 days avg vs previous 7 days avg
    two_weeks_ago = now - timedelta(days=14)
    prev_week_query = query.filter(
        PracticeSession.created_at >= two_weeks_ago,
        PracticeSession.created_at < week_ago,
    )
    prev_week_session_ids = [s.id for s in prev_week_query.all()]
    prev_week_scores = [scores[sid] for sid in prev_week_session_ids if sid in scores]
    prev_week_avg = sum(prev_week_scores) / len(prev_week_scores) if prev_week_scores else None
    if prev_week_avg and prev_week_avg > 0 and this_week_scores:
        improvement_rate = round((sum(this_week_scores) / len(this_week_scores) - prev_week_avg) / prev_week_avg * 100, 1)
    else:
        improvement_rate = 0.0

    # Streak days: 连续练习天数
    streak_days = 0
    all_dates = sorted(
        {s.created_at.date() for s in query.all() if s.created_at},
        reverse=True,
    )
    expected = now.date()
    for d in all_dates:
        if d == expected:
            streak_days += 1
            expected = expected - timedelta(days=1)
        elif d < expected:
            break

    return DashboardStats(
        total_sessions=total_sessions,
        total_time_minutes=total_time_minutes,
        total_time_seconds=total_time_seconds,
        avg_score=avg_score,
        improvement_rate=improvement_rate,
        this_week_sessions=this_week_sessions,
        this_week_time=this_week_time,
        this_week_time_seconds=this_week_time_seconds,
        this_week_score=this_week_score,
        streak_days=streak_days
    )


# ============== History Stats Endpoints ==============

@router.get("/history/stats", response_model=HistoryStatsResponse)
async def get_history_stats(
    user_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    获取历史统计数据（真实聚合）

    - 30/90 天窗口用真实时间过滤
    - avg_score 从 PracticeSummary.overall_score 真实计算
    - messages 从 PracticeMessage 表真实 count
    """
    from datetime import datetime, timedelta

    effective_user_id = current_user.id

    base_query = db.query(PracticeSession)
    if effective_user_id:
        base_query = base_query.filter(PracticeSession.user_id == effective_user_id)

    now = datetime.utcnow()

    def _compute(window_start: datetime) -> HistoryStats:
        window_query = base_query.filter(PracticeSession.created_at >= window_start)
        sessions = window_query.all()
        completed = [s for s in sessions if s.status == "completed"]
        session_ids = [s.id for s in sessions]

        # 真实消息数
        messages = 0
        if session_ids:
            messages = (
                db.query(PracticeMessage)
                .filter(PracticeMessage.session_id.in_(session_ids))
                .count()
            )

        # 真实时长
        duration = sum(_timer_seconds(db, session_ids).values()) // 60

        # 真实平均分
        scores = list(_session_scores(db, [s.id for s in completed]).values())
        avg = round(sum(scores) / len(scores), 1) if scores else None

        return HistoryStats(
            sessions=len(sessions),
            completed=len(completed),
            duration_minutes=duration,
            messages=messages,
            avg_score=avg,
        )

    last_30_stats = _compute(now - timedelta(days=30))
    last_90_stats = _compute(now - timedelta(days=90))

    return HistoryStatsResponse(
        last_30_days=last_30_stats,
        last_90_days=last_90_stats
    )


# Guided preparation shares the existing authenticated practice router.
from app.services.preparation import (PreparationRequest, BackgroundRequest,
    collect_information, lookup_background, PreparationProfile)

@router.post("/preparation/collect")
async def prepare_customer(body: PreparationRequest):
    return await collect_information(body.profile, body.message, body.training_mode)

@router.post("/preparation/background")
async def prepare_background(body: BackgroundRequest):
    return await _prepare_background_result(body)


async def _prepare_background_result(body: BackgroundRequest, progress=None):
    from app.services.sales_material import public_search_key, research
    needs = body.subject if body.public_only else body.needs
    target = body.grade if body.public_only else body.target
    options = {'school': body.school.strip(), 'admissions': body.public_only}
    if progress is not None:
        options['progress'] = progress
        if body.public_only:
            def publish(preview):
                key = public_search_key(body.organization, body.product, body.subject, body.grade,
                    body.training_mode, body.price_brand_a, body.price_brand_b, body.price_brand_c,
                    body.price_comparison_aspect, body.school, body.context)
                sections = preview.get('education_sections') or []
                pending = sum(s.get('status') == 'pending' for s in sections)
                percent = 30 + int(50 * (len(sections) - pending) / len(sections)) if sections else 92
                stage = '资料陆续返回，正在补充其余方向' if pending else '已找到公开来源，正在整理摘要'
                progress(percent, stage, {**preview, 'search_key': key})
            options['on_sources'] = publish
    if body.context.strip():
        options['school_context'] = body.context.strip()
    try:
        result = await research(
            body.organization.strip(), body.product.strip(), needs.strip(), target.strip(),
            body.training_mode, body.price_brand_a.strip(), body.price_brand_b.strip(),
            body.price_brand_c.strip(), body.price_comparison_aspect.strip(), **options,
        )
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning('Background research failed: %s', type(exc).__name__)
        result = _fallback_background_result(body)
        if progress is not None:
            progress(98, '正在提供通用公开资料')
    if body.public_only:
        result["search_key"] = public_search_key(body.organization, body.product, body.subject, body.grade,
            body.training_mode, body.price_brand_a, body.price_brand_b, body.price_brand_c, body.price_comparison_aspect,
            body.school, body.context)
    return result


def _fallback_background_result(body: BackgroundRequest):
    from app.services.sales_material import fallback_research, public_search_key
    needs = body.subject if body.public_only else body.needs
    target = body.grade if body.public_only else body.target
    result = fallback_research(body.organization.strip(), body.product.strip(), needs.strip(),
        target.strip(), body.school.strip(), body.context.strip())
    if body.public_only:
        result['search_key'] = public_search_key(body.organization, body.product, body.subject,
            body.grade, body.training_mode, body.price_brand_a, body.price_brand_b,
            body.price_brand_c, body.price_comparison_aspect, body.school, body.context)
    return result


_BACKGROUND_JOBS: dict[str, dict] = {}


@router.post("/preparation/background/jobs")
async def start_background_job(body: BackgroundRequest):
    now = time.monotonic()
    for key, old in list(_BACKGROUND_JOBS.items()):
        if now - old['created_at'] > 900:
            _BACKGROUND_JOBS.pop(key, None)
    job_id = str(uuid4())
    job = {'created_at': now, 'status': 'running', 'progress': 0, 'stage': '准备搜索'}
    _BACKGROUND_JOBS[job_id] = job

    def update(percent, stage, preview=None):
        job['progress'] = max(job['progress'], min(99, int(percent)))
        job['stage'] = stage
        if preview:
            job['result'] = preview

    async def run():
        try:
            job['result'] = await asyncio.wait_for(_prepare_background_result(body, update), timeout=18)
            job.update(status='completed', progress=100, stage='搜索完成')
        except asyncio.CancelledError:
            job.update(status='failed', stage='搜索任务已中断')
            raise
        except asyncio.TimeoutError:
            job['result'] = job.get('result') or _fallback_background_result(body)
            job.update(status='completed', progress=100, stage='检索超时，已保留可用资料')
        except Exception:
            job['result'] = _fallback_background_result(body)
            job.update(status='completed', progress=100, stage='已提供通用资料')

    asyncio.create_task(run())
    return {'job_id': job_id, 'progress': 0, 'stage': '准备搜索'}


@router.get("/preparation/background/jobs/{job_id}")
async def get_background_job(job_id: UUID):
    job = _BACKGROUND_JOBS.get(str(job_id))
    if not job:
        raise HTTPException(status_code=404, detail='搜索任务不存在或已过期')
    return {key: value for key, value in job.items() if key != 'created_at'}


@router.post("/preparation/preview")
async def preview_customer(body: PreparationRequest):
    from app.services.preparation_extraction import extract_explicit_information
    values = body.profile.model_dump()
    for key, value in extract_explicit_information(body.message).items():
        if key in values and not values[key]:
            values[key] = value
    if body.training_mode != 'follow_up':
        values['school'] = ''
    return {"profile": PreparationProfile(**values).model_dump()}


from app.services.sales_material import MaterialRequest, render_material, background_matches

@router.post("/preparation/method")
def preparation_method(body: MaterialRequest):
    from app.services import books
    profile = body.profile.model_dump()
    outline = books.preparation_outline(profile, body.training_mode)
    if body.training_mode == "follow_up":
        outline["contact"] = books.follow_up_advice(profile)
    return outline


@router.post("/preparation/topics")
async def preview_topics(body: MaterialRequest):
    if not background_matches(body):
        raise HTTPException(status_code=422, detail="请更新与当前资料相符的公开检索结果。")
    from app.services import books as book_methods
    profile = {**body.profile.model_dump(), "training_mode": body.training_mode}
    return {"topics": await prepare_topics(profile, body.background.model_dump()),
            "method": book_methods.preparation_outline(profile, body.training_mode)}


@router.post('/preparation/material.pdf')
def preparation_material(body: MaterialRequest):
    from fastapi.responses import Response
    if not background_matches(body):
        raise HTTPException(status_code=422, detail='对象信息已更改，请重新检索公开资料。')
    try:
        content = render_material(body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return Response(content, media_type='application/pdf', headers={'Content-Disposition':'inline; filename="sales-material.pdf"', 'Cache-Control':'no-store'})


@router.post('/sessions/{session_id}/preparation/material')
def save_session_preparation_material(session_id: UUID, body: MaterialRequest,
                                      db: Session = Depends(get_db)):
    """Render the pre-conversation PDF and retain it with its owned session."""
    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if session is None:
        raise HTTPException(status_code=404, detail='Session not found')
    p = body.profile
    if not background_matches(body):
        raise HTTPException(status_code=422, detail='Preparation details changed; refresh the research before saving the PDF')
    prepared = (session.customer_context or {}).get('preparation')
    if prepared:
        try:
            if PreparationProfile(**prepared).model_dump() != p.model_dump():
                raise HTTPException(status_code=422, detail='PDF does not match this practice session')
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail='Practice session preparation data is invalid') from None
    try:
        content = render_material(body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    root = Path(settings.PRACTICE_MATERIALS_DIR).resolve()
    session_dir = root / str(session_id)
    session_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = session_dir / 'preparation.pdf'
    from uuid import uuid4
    temp_path = session_dir / f'preparation-{uuid4()}.tmp'
    try:
        temp_path.write_bytes(content)
        temp_path.replace(pdf_path)
        customer_context = dict(session.customer_context or {})
        customer_context['preparation_pdf'] = {
            'filename': '对话前销售资料.pdf',
            'created_at': datetime.now(timezone.utc).isoformat(),
        }
        session.customer_context = customer_context
        db.commit()
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    return {'status': 'saved', 'filename': '对话前销售资料.pdf'}


@router.get('/sessions/{session_id}/preparation/material.pdf')
def get_session_preparation_material(session_id: UUID, db: Session = Depends(get_db)):
    """Return the original generated preparation PDF for this owned session."""
    session = db.query(PracticeSession).filter(PracticeSession.id == str(session_id)).first()
    if session is None:
        raise HTTPException(status_code=404, detail='Session not found')
    context = session.customer_context or {}
    metadata = context.get('preparation_pdf')
    if not metadata and context.get('preparation_material_on_demand'):
        body = MaterialRequest(profile=context['preparation'], background=context.get('preparation_background') or {},
                               training_mode=context.get('training_mode', 'full'))
        save_session_preparation_material(session_id, body, db)
    elif not isinstance(metadata, dict):
        raise HTTPException(status_code=404, detail='No saved preparation PDF for this session')
    root = Path(settings.PRACTICE_MATERIALS_DIR).resolve()
    path = (root / str(session_id) / 'preparation.pdf').resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404, detail='Saved preparation PDF is unavailable')
    return FileResponse(path, media_type='application/pdf',
                        headers={'Content-Disposition': 'inline', 'Cache-Control': 'private, no-store'})


from app.services.sales_suggestions import SuggestionRequest

@router.post('/preparation/suggestions')
async def preparation_suggestions(body: SuggestionRequest):
    from app.services.sales_suggestions import fallback_suggestions, sales_suggestions
    if not background_matches(body):
        raise HTTPException(status_code=422, detail='对象信息已更改，请更新公开资料。')
    try:
        return await sales_suggestions(body)
    except Exception:
        return {'items': fallback_suggestions(body), 'fallback': True}
