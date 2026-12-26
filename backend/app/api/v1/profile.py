"""
User profile API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime, timedelta

from app.database import get_db
from app.models.user import User
from app.models.profile import UserSkillLevel
from app.models.practice import PracticeSession, PracticeSummary
from app.schemas.auth import UserResponse
from app.schemas.profile import (
    UserProfileResponse,
    UserProfileStats,
    SkillLevel,
    SkillLevelUpdate,
    UserStatsResponse,
    AvatarUpdate,
)
from app.core.security import get_current_user

router = APIRouter(prefix="/users", tags=["用户"])


@router.get("/me/profile", response_model=UserProfileResponse)
async def get_user_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get current user full profile with statistics
    """
    # Calculate stats
    sessions = db.query(PracticeSession).filter(
        PracticeSession.user_id == current_user.id
    ).all()

    total_sessions = len(sessions)
    total_messages = sum(s.message_count or 0 for s in sessions)
    from app.models.practice import PracticeTimer

    user_session_ids_for_time = [s.id for s in sessions]
    total_duration = 0
    if user_session_ids_for_time:
        total_duration = sum(
            int(timer.seconds or 0) for timer in db.query(PracticeTimer).filter(
                PracticeTimer.session_id.in_(user_session_ids_for_time)
            ).all()
        ) // 60

    # Get recent scores — PracticeSummary 没有 user_id 列，只能通过 session 关联
    user_session_ids = [s.id for s in sessions]
    if user_session_ids:
        summaries = (
            db.query(PracticeSummary)
            .filter(PracticeSummary.session_id.in_(user_session_ids))
            .order_by(PracticeSummary.created_at.desc())
            .limit(10)
            .all()
        )
    else:
        summaries = []

    avg_scores = {}
    if summaries:
        for dim in ['communication', 'persuasion', 'closing', 'spin']:
            scores = [s.scores.get(dim, 0) for s in summaries if s.scores.get(dim)]
            avg_scores[dim] = sum(scores) / len(scores) if scores else 0
    else:
        avg_scores = {'communication': 0, 'persuasion': 0, 'closing': 0, 'spin': 0}

    # Default skills
    skills = {
        name: SkillLevel(skill_name=name, level=level, last_updated=current_user.created_at)
        for name, level in (("开场破冰", 3), ("需求挖掘", 2), ("产品呈现", 3), ("异议处理", 2), ("促成成交", 1))
    }
    for saved in db.query(UserSkillLevel).filter(UserSkillLevel.user_id == current_user.id).all():
        skills[saved.skill_name] = SkillLevel(
            skill_name=saved.skill_name, level=saved.level, last_updated=saved.last_updated,
        )

    stats = UserProfileStats(
        total_sessions=total_sessions,
        total_messages=total_messages,
        total_duration_minutes=int(total_duration),
        avg_score=sum(avg_scores.values()) / len(avg_scores) if avg_scores else 0,
        phases_mastered=['opening'],  # placeholder
        skills=list(skills.values())
    )

    return UserProfileResponse(
        user_id=current_user.id,
        email=current_user.email,
        username=current_user.username,
        full_name=current_user.full_name,
        phone=current_user.phone,
        avatar_url=current_user.avatar_url,
        bio=current_user.bio,
        role=current_user.role,
        joined_at=current_user.created_at,
        last_login_at=current_user.last_login_at,
        stats=stats
    )


@router.get("/me/stats", response_model=UserStatsResponse)
async def get_user_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """练习统计口径：

    - 练习次数 / 时长：统计全部会话（含中途退出）
    - 能力分数：只统计「已完成 + 有报告」的会话（中途退出会失真）
    """
    from app.models.practice import PracticeDealState, PracticeReport, PracticeTimer
    from app.services.analytics import scores as score_rules

    all_sessions = db.query(PracticeSession).filter(
        PracticeSession.user_id == current_user.id
    ).all()
    session_ids = [s.id for s in all_sessions]

    # 时长：读计时表（暂停时间不计入）
    total_seconds = 0
    if session_ids:
        timers = db.query(PracticeTimer).filter(
            PracticeTimer.session_id.in_(session_ids)
        ).all()
        total_seconds = sum(int(t.seconds or 0) for t in timers)

    completed_ids = [s.id for s in all_sessions if s.status == 'completed']
    reports = {}
    deal_states = {}
    if completed_ids:
        for report in (
            db.query(PracticeReport)
            .filter(PracticeReport.session_id.in_(completed_ids))
            .order_by(PracticeReport.created_at.asc())
            .all()
        ):
            reports[report.session_id] = report
        for state in db.query(PracticeDealState).filter(
            PracticeDealState.session_id.in_(completed_ids)
        ).all():
            deal_states[state.session_id] = state

    per_session = []
    for session_id in completed_ids:
        report = reports.get(session_id)
        if report is None:
            continue
        state = deal_states.get(session_id)
        flags = (state.flags or {}) if state else {}
        situation, problem, implication, need_payoff = score_rules.report_percentages(
            report.communication_score, report.persuasion_score, report.closing_score, report.spin_score,
        )
        per_session.append(score_rules.compute_scores(
            situation=situation, problem=problem, implication=implication, need_payoff=need_payoff,
            coverage_pct=(state.coverage_pct or 0) if state else 0,
            course_introduced=bool(flags.get('course_introduced')),
            objection_raised=bool(flags.get('objection_raised')),
            trial_agreed=bool(flags.get('trial_agreed')),
            deal_result=(state.deal_result if state else None),
        ))

    if per_session:
        average_scores = {
            key: round(sum(item[key] for item in per_session) / len(per_session), 1)
            for key in score_rules.DIMENSION_KEYS
        }
    else:
        average_scores = {key: 0 for key in score_rules.DIMENSION_KEYS}

    strongest, weakest = score_rules.pick_extremes(average_scores)
    display_scores = {key: score_rules.to_ten(value) for key, value in average_scores.items()}
    explanations = {
        key: score_rules.explain(key, average_scores.get(key, 0))
        for key in score_rules.DIMENSION_KEYS
    }

    note = f'能力分只统计已完成且有报告的 {len(per_session)} 场对练'
    if 0 < len(per_session) < 3:
        note += '；样本较少，仅供参考'

    from app.services.books import practice_trend
    from app.models.practice import PracticeMessage
    recent = sorted(reports, key=lambda sid: reports[sid].created_at, reverse=True)[:20]
    histories = {sid: [] for sid in recent}
    if recent:
        messages = db.query(PracticeMessage).filter(
            PracticeMessage.session_id.in_(recent)
        ).order_by(PracticeMessage.created_at)
        for message in messages:
            histories[message.session_id].append({"role": message.role, "content": message.content})
    book_practice = practice_trend(histories.values(), weakest)
    return UserStatsResponse(
        total_practice_sessions=len(all_sessions),
        total_practice_time=int(total_seconds // 60),
        average_scores=average_scores,
        recent_improvement=0,
        strongest_skill=strongest,
        weakest_skill=weakest,
        phase_progress={
            'opening': len([s for s in all_sessions if s.current_phase in ['discovery', 'needs', 'proposal', 'closing']]),
            'discovery': len([s for s in all_sessions if s.current_phase in ['needs', 'proposal', 'closing']]),
            'needs': len([s for s in all_sessions if s.current_phase in ['proposal', 'closing']]),
            'proposal': len([s for s in all_sessions if s.current_phase == 'closing']),
            'closing': 0,
        },
        total_practice_seconds=total_seconds,
        display_scores=display_scores,
        dimensions=score_rules.DIMENSIONS,
        explanations=explanations,
        strongest_text=score_rules.describe(strongest, average_scores.get(strongest, 0), strength=True),
        weakest_text=score_rules.describe(weakest, average_scores.get(weakest, 0), strength=False),
        book_practice=book_practice,
        samples=len(per_session),
        window_days=0,
        note=note,
    )


@router.put("/me/skills", response_model=List[SkillLevel])
async def update_skills(
    updates: List[SkillLevelUpdate],
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Update user skill self-assessment levels
    """
    # Validate the entire JSON list before mutating anything (schema validation
    # has completed before this handler), then commit all levels together.
    saved_levels = {
        saved.skill_name: saved
        for saved in db.query(UserSkillLevel).filter(UserSkillLevel.user_id == current_user.id).all()
    }
    updated_skills = {}
    for update in updates:
        saved = saved_levels.get(update.skill_name)
        if saved is None:
            saved = UserSkillLevel(user_id=current_user.id, skill_name=update.skill_name)
            db.add(saved)
            saved_levels[update.skill_name] = saved
        saved.level = update.level
        saved.last_updated = datetime.utcnow()
        updated_skills[update.skill_name] = SkillLevel(
            skill_name=update.skill_name,
            level=update.level,
            last_updated=saved.last_updated,
        )

    db.commit()
    return list(updated_skills.values())


@router.post("/me/avatar")
async def upload_avatar(
    request: AvatarUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Upload/update user avatar
    """
    current_user.avatar_url = request.avatar_url
    db.commit()
    return {"message": "头像已更新", "avatar_url": request.avatar_url}
