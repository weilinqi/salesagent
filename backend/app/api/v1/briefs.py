"""
Industry Brief API endpoints.

- GET    /api/v1/briefs                      — list briefs (paginated, newest first)
- POST   /api/v1/briefs/generate             — generate a new brief via REAL RSS + LLM summary
- GET    /api/v1/briefs/today                — today's briefs grouped by industry
- GET    /api/v1/briefs/subscriptions        — get current user's subscriptions
- PUT    /api/v1/briefs/subscriptions        — update current user's subscriptions
- POST   /api/v1/briefs/refresh              — manually trigger fetch+push for user
- GET    /api/v1/briefs/{brief_id}           — full brief details
- GET    /api/v1/briefs/{brief_id}/pdf       — render brief as PDF
- DELETE /api/v1/briefs/{brief_id}           — remove a brief
"""
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.database import get_db
from app.core.security import get_current_user
from app.models import IndustryBrief, User, Notification
from app.schemas.practice import (
    BriefDetail,
    BriefGenerateRequest,
    BriefItem,
    BriefSummary,
    BriefSubscriptionsUpdate,
    TodayBriefs,
)
from app.services.real_brief import generate_real_brief
from app.config import settings
from app.services.brief_delivery import day_bounds, deliver_user, delivery_states, due, now_local
from app.services.report_pdf import render_report_pdf

router = APIRouter(prefix="/briefs", tags=["briefs"])


def _to_summary(b: IndustryBrief) -> BriefSummary:
    return BriefSummary(
        id=b.id,
        title=b.title,
        headline=next((str(item.get("title") or "") for item in b.items or [] if isinstance(item, dict)), ""),
        industry=b.industry,
        keywords=b.keywords,
        item_count=len(b.items or []),
        takeaway_count=len(b.key_takeaways or []),
        status=b.status or "ready",
        created_at=(b.created_at or datetime.utcnow()).replace(tzinfo=timezone.utc),
    )


def _to_detail(b: IndustryBrief) -> BriefDetail:
    items_data = b.items or []
    items = [BriefItem(**it) for it in items_data if isinstance(it, dict)]
    return BriefDetail(
        id=b.id,
        title=b.title,
        headline=next((str(item.get("title") or "") for item in b.items or [] if isinstance(item, dict)), ""),
        industry=b.industry,
        keywords=b.keywords,
        item_count=len(items),
        takeaway_count=len(b.key_takeaways or []),
        status=b.status or "ready",
        created_at=(b.created_at or datetime.utcnow()).replace(tzinfo=timezone.utc),
        summary=b.summary,
        items=items,
        key_takeaways=list(b.key_takeaways or []),
        error=b.error,
    )


@router.get("", response_model=List[BriefSummary])
async def list_briefs(
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List industry briefs, newest first."""
    page = max(1, page)
    page_size = max(1, min(100, page_size))
    rows = (
        db.query(IndustryBrief).filter_by(generated_by=current_user.id)
        .order_by(desc(IndustryBrief.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return [_to_summary(r) for r in rows]


@router.post("/generate", response_model=BriefDetail, status_code=status.HTTP_201_CREATED)
async def generate_briefendpoint(
    request: BriefGenerateRequest,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user),
):
    """One-off requests never substitute invented stories for missing news."""
    try:
        data = await generate_real_brief(industry=request.industry, keywords=request.keywords)
    except Exception as exc:
        raise HTTPException(503, "暂时无法获取新闻，请稍后重试。") from exc
    if not data.get("items"):
        raise HTTPException(404, "近 48 小时没有匹配新闻，请调整关键词。")

    brief = IndustryBrief(
        title=data["title"],
        industry=data.get("industry") or request.industry,
        keywords=data.get("keywords") or (request.keywords or ""),
        summary=data.get("summary") or "",
        items=data.get("items") or [],
        key_takeaways=data.get("key_takeaways") or [],
        news_count=data.get("news_count", 0),
        is_legacy_ai=bool(data.get("is_legacy_ai", False)),
        brief_date=datetime.utcnow(),
        status="ready",
        generated_by=current_user.id if current_user else None,
    )
    db.add(brief)
    db.commit()
    db.refresh(brief)

    if current_user:
        notif = Notification(
            user_id=current_user.id,
            type="brief_ready",
            title=f"📰 新简报：{data.get('industry')}",
            body=f"已生成 {data.get('news_count', 0)} 条 {data.get('industry')} 行业新闻",
            link=f"/briefs/{brief.id}",
        )
        db.add(notif)
        db.commit()

    return _to_detail(brief)


@router.get("/today", response_model=TodayBriefs)
async def get_today_briefs(
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user),
):
    now = now_local()
    start, end = day_bounds(now)
    rows = db.query(IndustryBrief).filter(
        IndustryBrief.generated_by == current_user.id,
        IndustryBrief.brief_date >= start, IndustryBrief.brief_date < end,
        IndustryBrief.news_count > 0,
    ).order_by(desc(IndustryBrief.created_at)).all()
    by_industry = {}
    for row in rows:
        by_industry.setdefault(row.industry or "其他", []).append(_to_summary(row).model_dump())
    unread = db.query(Notification).filter(
        Notification.user_id == current_user.id, Notification.type == "brief_ready",
        Notification.created_at >= start, Notification.created_at < end,
        Notification.is_read.is_(False)).count()
    delivery = delivery_states(db, current_user, now, settings.ENABLE_SCHEDULER)
    return TodayBriefs(date=now.date().isoformat(), industries=by_industry, unread_count=unread,
                       subscribed=len(delivery), delivery=delivery)


@router.post("/catch-up")
async def catch_up(tasks: BackgroundTasks, current_user: User = Depends(get_current_user)):
    queued = bool(settings.ENABLE_SCHEDULER and due(now_local()) and current_user.brief_subscriptions)
    if queued:
        tasks.add_task(deliver_user, current_user.id)
    return {"queued": queued}


@router.post("/today/read")
def read_today(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    start, end = day_bounds(now_local())
    db.query(Notification).filter(
        Notification.user_id == current_user.id, Notification.type == "brief_ready",
        Notification.created_at >= start, Notification.created_at < end,
        Notification.is_read.is_(False)).update({"is_read": True}, synchronize_session=False)
    db.commit()
    return {"ok": True}


@router.get("/subscriptions", response_model=BriefSubscriptionsUpdate)
async def get_subscriptions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return BriefSubscriptionsUpdate(
        subscriptions=current_user.brief_subscriptions or []
    )


@router.put("/subscriptions", response_model=BriefSubscriptionsUpdate)
async def update_subscriptions(
    payload: BriefSubscriptionsUpdate,
    tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    valid_industries = {
        "制造业", "科技软件", "金融", "医疗健康",
        "教育培训", "零售电商", "建筑工程", "物流运输",
        "能源化工", "通用",
    }
    for sub in payload.subscriptions:
        if sub.industry not in valid_industries:
            raise HTTPException(
                status_code=400,
                detail=f"未知行业: {sub.industry}。有效值: {list(valid_industries)}"
            )

    new_value = [s.model_dump() for s in payload.subscriptions]
    if len({s.industry for s in payload.subscriptions}) != len(new_value):
        raise HTTPException(400, "同一行业只能订阅一次。")
    uid = current_user.id
    current_user.brief_subscriptions = new_value
    db.commit()
    if new_value and settings.ENABLE_SCHEDULER and due(now_local()):
        tasks.add_task(deliver_user, uid)
    return BriefSubscriptionsUpdate(subscriptions=new_value)


@router.post("/refresh", response_model=List[BriefSummary])
async def refresh_briefs(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    uid = current_user.id
    db.rollback()  # release the request's read transaction before external I/O
    ids = await deliver_user(uid, force=True)
    return [_to_summary(row) for row in db.query(IndustryBrief).filter(
        IndustryBrief.generated_by == uid, IndustryBrief.id.in_(ids)).all()]


@router.get("/{brief_id}", response_model=BriefDetail)
async def get_brief(
    brief_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.query(IndustryBrief).filter_by(id=brief_id, generated_by=current_user.id).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="简报不存在")
    return _to_detail(row)


@router.delete("/{brief_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_brief(
    brief_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.query(IndustryBrief).filter_by(id=brief_id, generated_by=current_user.id).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="简报不存在")
    db.delete(row)
    db.commit()


@router.get("/{brief_id}/pdf")
async def export_brief_pdf(
    brief_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.query(IndustryBrief).filter_by(id=brief_id, generated_by=current_user.id).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="简报不存在")

    items = row.items or []
    knowledge_refs = []
    for it in items:
        if not isinstance(it, dict):
            continue
        knowledge_refs.append({
            "category": "industry",
            "source": it.get("source") or "行业情报",
            "chapter": it.get("source_level") or "L3",
            "section": it.get("published_at") or "",
            "excerpt": (it.get("title", "") + ((" — " + it["summary"]) if it.get("summary") else ""))[:200],
            "relevance": 0.8,
            "url": it.get("url", ""),
        })

    summary = {
        "session_id": row.id,
        "scenario_name": row.title,
        "role_config": {},
        "overall_score": 0,
        "situation_score": 0,
        "problem_score": 0,
        "implication_score": 0,
        "need_payoff_score": 0,
        "key_strengths": list(row.key_takeaways or []),
        "areas_for_improvement": [],
        "next_practice_focus": row.summary or "",
        "knowledge_refs": knowledge_refs,
        "raw_evaluation": row.summary or "",
        "context": [],
    }
    pdf_bytes = render_report_pdf(summary)
    filename = f"industry-brief-{brief_id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(pdf_bytes)),
        },
    )
