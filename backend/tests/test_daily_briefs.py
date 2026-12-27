import asyncio
import unittest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import User, Notification, IndustryBrief
from app.models.practice import BriefDelivery
from app.services import brief_delivery as service
from app.services.education_news import parse_bulletins
from app.services.real_brief import generate_real_brief
from app.services.news_fetcher import fetch_industry_news


def story(**kwargs):
    return dict(title="考试安排", summary="本周公开报名安排", items=[dict(title="考试报名", url="https://www.shmeea.edu.cn/")])


class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        engine = create_engine("sqlite://", connect_args=dict(check_same_thread=False), poolclass=StaticPool)
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine, tables=[User.__table__, IndustryBrief.__table__,
                                               Notification.__table__, BriefDelivery.__table__])
        self.session = sessionmaker(bind=engine)
        with self.session() as db:
            db.add(User(id="a", username="a", email="a@test.com", hashed_password="demo",
                        brief_subscriptions=[{"industry": "教育培训", "keywords": "中考"}]))
            db.commit()
        self.now = datetime(2026, 12, 27, 8, 30, 21, tzinfo=service.SHANGHAI)
        self.enterContext(patch.object(service, "SessionLocal", self.session))
        self.enterContext(patch.object(service, "now_local", return_value=self.now))
        self.generator = self.enterContext(patch.object(service, "generate_real_brief",
                                                         new=AsyncMock(return_value=story())))

    async def test_missed_schedule_and_concurrent_opens(self):
        await service.deliver_user("a", now=self.now.replace(hour=8, minute=29))
        self.generator.assert_not_awaited()
        entered, release = asyncio.Event(), asyncio.Event()

        async def blocked(**kwargs):
            entered.set()
            await release.wait()
            return story()

        self.generator.side_effect = blocked
        scheduled = asyncio.create_task(service.deliver_due())
        await asyncio.wait_for(entered.wait(), timeout=2)
        try:
            await asyncio.wait_for(asyncio.gather(
                service.deliver_user("a"), service.deliver_user("a", force=True)), timeout=2)
        finally:
            release.set()
            await scheduled
        self.generator.side_effect = None
        await service.deliver_due()
        self.assertEqual(self.generator.await_count, 1)
        await service.deliver_user("a", force=True)
        self.assertEqual(self.generator.await_count, 2)
        with self.session() as db:
            self.assertEqual(db.query(IndustryBrief).count(), 1)
            self.assertEqual(db.query(Notification).one().link, "/briefs")
        await service.deliver_user("a", now=self.now + timedelta(days=1))
        with self.session() as db:
            self.assertEqual(db.query(IndustryBrief).count(), 2)
            self.assertEqual(db.query(Notification).count(), 2)

    async def test_no_empty_push_and_retry(self):
        self.generator.return_value = {"items": []}
        await service.deliver_due()
        await service.deliver_user("a", now=self.now + timedelta(minutes=12))
        self.assertEqual(self.generator.await_count, 1)
        with self.session() as db:
            self.assertEqual(db.query(BriefDelivery).one().status, "empty")
            self.assertEqual(db.query(Notification).count(), 0)
            self.assertEqual(db.query(IndustryBrief).count(), 0)
        self.generator.return_value = story()
        await service.deliver_user("a", now=self.now + timedelta(minutes=31))
        with self.session() as db:
            self.assertEqual(db.query(BriefDelivery).one().status, "ready")
            self.assertEqual(db.query(Notification).count(), 1)

    async def test_partial_failure_preserves_success_and_read_state(self):
        with self.session() as db:
            db.get(User, "a").brief_subscriptions = [{"industry": "教育培训"}, {"industry": "制造业"}]
            db.commit()
        self.generator.side_effect = [story(), RuntimeError("offline"), story()]
        with self.assertLogs(service.log, level="ERROR"):
            await service.deliver_due()
        with self.session() as db:
            self.assertEqual(db.query(IndustryBrief).count(), 1)
            db.query(Notification).one().is_read = True
            db.commit()
        await service.deliver_user("a", now=self.now + timedelta(minutes=31))
        with self.session() as db:
            self.assertEqual(db.query(IndustryBrief).count(), 2)
            self.assertTrue(db.query(Notification).one().is_read)
            self.assertIn("2 份", db.query(Notification).one().title)

    async def test_recover_crashed_job_and_skip_disabled_user(self):
        with self.session() as db:
            db.add(BriefDelivery(user_id="a", day="2026-12-27", industry="教育培训", keywords="中考",
                                 status="running", attempted_at=datetime(2026, 12, 27, 0, 20)))
            db.commit()
        await service.deliver_due()
        with self.session() as db:
            self.assertEqual(db.query(BriefDelivery).one().status, "ready")
            db.get(User, "a").is_active = False
            db.commit()
        await service.deliver_user("a", force=True)
        self.generator.assert_awaited_once()

    async def test_today_scope_does_not_leak_between_users(self):
        from app.api.v1 import briefs
        with self.session() as db, patch.object(briefs, "now_local", return_value=self.now):
            start, end = service.day_bounds(self.now)
            self.assertEqual(start, datetime(2026, 12, 26, 16))
            for uid, date in (("a", start), ("a", end), ("b", start)):
                db.add(IndustryBrief(title="资讯", industry="教育培训", generated_by=uid, news_count=1,
                                     brief_date=date, items=[{"title": "测试"}]))
                db.add(Notification(user_id=uid, title="简报", type="brief_ready", created_at=date))
            db.commit()
            user = db.get(User, "a")
            today = await briefs.get_today_briefs(db, user)
            self.assertEqual(len(today.industries["教育培训"]), 1)
            self.assertEqual(today.unread_count, 1)
            other = db.query(IndustryBrief).filter_by(generated_by="b").one()
            with self.assertRaises(briefs.HTTPException):
                await briefs.get_brief(other.id, user, db)
            briefs.read_today(db, user)
            self.assertEqual(db.query(Notification).filter_by(is_read=True).count(), 1)


class SourceTests(unittest.IsolatedAsyncioTestCase):
    def test_official_dates_and_domain(self):
        html = """
        <li><a href="/news/123.html">关于学业水平考试的通知</a> 2026.12.26</li>
        <li><a href="https://example.org/wrong">上海市入学通知</a> 2026-12-26</li>
        <li><a href="/abc">没有日期的招生政策</a></li>
        <li><a href="/a/20261225/test.html">上海市中考报名通知</a></li>"""
        rows = parse_bulletins("市教委", "https://edu.sh.gov.cn/news/", html)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["published_at"], "2026-12-25T16:00:00Z")
        self.assertEqual(rows[1]["published_at"], "2026-12-24T16:00:00Z")

    async def test_only_official_article_body_is_used(self):
        import httpx
        from app.services.education_news import _add_excerpt
        calls = []

        def transport(request):
            calls.append(request.url.host)
            return httpx.Response(200, headers={"content-type": "text/html"},
                                  text="<article><p>本次初中学业水平考试报名由各学校统一组织办理。</p></article>")

        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            entry = dict(url="https://edu.sh.gov.cn/20261226/article.html")
            await _add_excerpt(client, entry)
            await _add_excerpt(client, dict(url="https://example.com/article.html"))
        self.assertIn("初中学业水平考试", entry["raw_excerpt"])
        self.assertEqual(calls, ["edu.sh.gov.cn"])

    async def test_education_filters_noise_and_deduplicates(self):
        entry = dict(title="中考报名通知", url="https://edu.sh.gov.cn/a", source_level="L1",
                     published_at=datetime.now(service.SHANGHAI).isoformat(), source="市教委", raw_excerpt="")
        noise = dict(entry, title="商业演出门票", raw_excerpt="在高校附近开售", url="https://example.com")
        with patch("app.services.news_fetcher.education_news", new=AsyncMock(return_value=[entry])), \
             patch("app.services.news_fetcher._fetch_rss", new=AsyncMock(return_value=[entry, noise])):
            rows = await fetch_industry_news("教育培训", "门票、考试，中考")
            self.assertEqual(rows, [entry])

    async def test_model_only_uses_its_own_evidence_and_can_fail(self):
        entry = dict(title="中考报名", url="https://edu.sh.gov.cn/news", source="市教委",
                     raw_excerpt="中考报名时间为12月30日，请注意办理时间。")
        with patch("app.services.real_brief.fetch_industry_news", new=AsyncMock(return_value=[entry])), \
             patch("app.services.real_brief.ask_json", new=AsyncMock()) as model:
            model.return_value = {"items": [
                {"id": 2, "summary": "引用了错误编号的内容。"},
                {"id": 0, "summary": "中考报名推迟至12月31日。"},
                {"id": 0, "summary": "学生需在12月30日办理中考报名。", "question": "您核对过报名时间了吗？"}]}
            result = await generate_real_brief("教育培训")
            self.assertIn("30日", result["summary"])
            self.assertNotIn("31日", result["summary"])
            self.assertEqual(len(result["key_takeaways"]), 1)
            model.side_effect = RuntimeError("offline")
            result = await generate_real_brief("教育培训")
            self.assertFalse(result["summary"])
            self.assertEqual(result["items"][0]["url"], entry["url"])
