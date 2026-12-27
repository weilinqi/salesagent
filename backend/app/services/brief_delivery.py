"""One Shanghai daily delivery per user and industry, shared by cron, catch-up and refresh."""
import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app.models import IndustryBrief, Notification, User
from app.models.practice import BriefDelivery
from app.services.real_brief import generate_real_brief

log = logging.getLogger(__name__)
SHANGHAI = timezone(timedelta(hours=8))


def now_local():
    return datetime.now(SHANGHAI)


def day_bounds(now):
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = start.astimezone(timezone.utc).replace(tzinfo=None)
    return start, start + timedelta(days=1)


def due(now):
    return (now.hour, now.minute) >= (8, 30)


def subscriptions(user):
    return {s["industry"]: (s.get("keywords") or "").strip()
            for s in user.brief_subscriptions or [] if isinstance(s, dict) and s.get("industry")}


def delivery_states(db, user, now, enabled):
    jobs = {r.industry: r for r in db.query(BriefDelivery).filter_by(
        user_id=user.id, day=now.date().isoformat()).all()}
    states = {}
    for industry, keywords in subscriptions(user).items():
        job = jobs.get(industry)
        if job and job.keywords == keywords:
            states[industry] = job.status
        elif not enabled:
            states[industry] = "disabled"
        else:
            states[industry] = "pending" if due(now) else "scheduled"
    return states


def _claim(key, keywords, timestamp, force):
    # Commit the lease before network calls. A killed process can be retried after 5 min.
    with SessionLocal() as db:
        row = db.get(BriefDelivery, key)
        if row:
            age = timestamp - row.attempted_at
            if row.status == "running" and age < timedelta(minutes=5):
                return False
            if not force and row.keywords == keywords:
                if row.status == "ready":
                    return False
                if row.status in ("failed", "empty") and age < timedelta(minutes=30):
                    return False
            updated = db.query(BriefDelivery).filter_by(**key, attempted_at=row.attempted_at,
                                                        status=row.status).update(
                dict(attempted_at=timestamp, keywords=keywords, status="running"),
                synchronize_session=False)
            if not updated:
                return False
        else:
            db.add(BriefDelivery(**key, attempted_at=timestamp, keywords=keywords, status="running"))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # Another worker owns the same user/day/industry.
            return False
        return True


def _finish(key, keywords, timestamp, data, failure):
    with SessionLocal() as db:
        job = db.get(BriefDelivery, key)
        if not job or job.attempted_at != timestamp or job.status != "running":
            return
        user = db.get(User, key["user_id"])
        industry = key["industry"]
        if not user or not user.is_active or subscriptions(user).get(industry) != keywords:
            db.delete(job)
            db.commit()
            return
        previous = db.get(IndustryBrief, job.brief_id) if job.brief_id else None
        if not data or not data.get("items"):
            job.status = "failed" if failure else "empty"
            db.commit()
            return
        # Refresh the same publication in place. A manual one-off has a separate ID.
        brief = previous or IndustryBrief(id=str(uuid.uuid4()), industry=industry,
                                          generated_by=user.id, brief_date=timestamp)
        brief.keywords = keywords
        brief.title = data["title"]
        brief.summary = data["summary"]
        brief.items = data["items"]
        brief.news_count = len(data["items"])
        brief.key_takeaways = data.get("key_takeaways", [])
        brief.status = "ready"
        db.add(brief)
        job.status = "ready"
        job.brief_id = brief.id
        db.commit()
        return brief.id


def _notify(user_id, day):
    # Only one bell entry, including when a partial failure is recovered later.
    notification_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"salesagent:daily:{user_id}:{day}"))
    with SessionLocal() as db:
        count = db.query(BriefDelivery).filter_by(user_id=user_id, day=day).filter(
            BriefDelivery.brief_id.isnot(None)).count()
        if not count:
            return
        notice = db.get(Notification, notification_id)
        if not notice:
            notice = Notification(id=notification_id, user_id=user_id, type="brief_ready",
                                  link="/briefs", body="查看订阅行业的最新动态")
            db.add(notice)
        title = f"今日 {count} 份行业简报已生成"
        if notice.title == title:
            return
        notice.title = title
        try:
            db.commit()
        except IntegrityError:
            db.rollback()


async def deliver_user(user_id, *, force=False, now=None, industry_filter=None):
    now = now or now_local()
    if not force and not due(now):
        return []
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if not user or not user.is_active:
            return []
        subs = subscriptions(user)
    if industry_filter:
        subs = {name: words for name, words in subs.items() if name == industry_filter}
    if not subs:
        return []
    day = now.date().isoformat()
    timestamp = now.astimezone(timezone.utc).replace(tzinfo=None)
    limit = asyncio.Semaphore(3)

    async def run(industry, keywords):
        key = dict(user_id=user_id, day=day, industry=industry)
        async with limit:
            if not _claim(key, keywords, timestamp, force):
                return
            try:
                data = await asyncio.wait_for(generate_real_brief(
                    industry=industry, keywords=keywords, max_news=8, hours=48), timeout=55)
                if data.get("items"):
                    data["title"] = f"{industry} 行业动态（{day}）"
                return _finish(key, keywords, timestamp, data, False)
            except Exception:
                log.exception("Brief generation failed for %s", industry)
                _finish(key, keywords, timestamp, None, True)

    results = await asyncio.gather(*(run(k, v) for k, v in subs.items()), return_exceptions=True)
    for result in results:
        if isinstance(result, Exception):
            log.error("Daily delivery failed: %s", type(result).__name__)
    _notify(user_id, day)
    return [r for r in results if isinstance(r, str)]


async def deliver_due():
    now = now_local()
    if not due(now):
        return
    with SessionLocal() as db:
        ids = [uid for uid, subs in db.query(User.id, User.brief_subscriptions)
               .filter(User.is_active.is_(True)) if subs]
    for uid in ids:
        try:
            await deliver_user(uid, now=now)
        except Exception:
            log.exception("Could not deliver daily briefs for one subscriber")
