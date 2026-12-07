"""Regression checks for customer row to follow-up field mapping."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "follow-up-test-secret-longer-than-thirty-two")

from app.api.v1.follow_ups import OrganizeRequest, _fallback, organize_follow_up
from app.models.customer_table import CustomerTable


class FollowUpMappingTests(unittest.IsolatedAsyncioTestCase):
    def test_customer_name_header_wins_over_seller_and_generic_name(self):
        columns = [{"key":"staff", "label":"姓名", "source_header":"接待人"},
                   {"key":"user", "label":"使用者"}, {"key":"customer", "label":"客户名称"},
                   {"key":"role", "label":"客户身份"}]
        profile = _fallback(columns, {"staff":"小陈", "user":"小王", "customer":"王总", "role":"采购经理"}, "")
        self.assertEqual(profile.customer_name, '王总')
        self.assertEqual(profile.identity, '采购经理')
        self.assertEqual(_fallback(columns, {"staff":"小陈", "user":"小王"}, "").customer_name, '')
        self.assertEqual(_fallback([], {}, '接待人：小陈；客户名称：张女士；客户身份：家长').customer_name, '张女士')

    async def test_ai_cannot_use_receptionist_as_customer_when_name_missing(self):
        columns = [{"key":"seller", "label":"接待人"}, {"key":"notes", "label":"客户需求"}]
        table = SimpleNamespace(id='table', user_id='user', columns=columns)
        row = SimpleNamespace(id='row', table_id='table', cells={'seller':'小陈', 'notes':'请联系接待人小陈安排演示'}, uncertain=[])
        class Query:
            def __init__(self, value): self.value = value
            def filter(self, *args): return self
            def first(self): return self.value
        class Db:
            def query(self, model): return Query(table if model is CustomerTable else row)
        ai = SimpleNamespace(api_key='key', chat=AsyncMock(return_value='{"customer_name":"小陈","identity":"接待人"}'))
        with patch('app.api.v1.follow_ups.get_minimax_service', return_value=ai):
            result = await organize_follow_up(OrganizeRequest(table_id='table', row_id='row'), current_user=SimpleNamespace(id='user'), db=Db())
        self.assertEqual(result.profile.customer_name, '')
        self.assertEqual(result.profile.identity, '')
        self.assertIn('【销售方】接待人', result.source_text)

    async def test_ai_can_summarize_education_row_without_losing_all_messages(self):
        columns = [{"key": str(i), "label": label} for i, label in enumerate([
            "家长信息", "年级", "薄弱学科", "首次TMK沟通记录", "第二次TMK沟通记录", "第三次TMK沟通记录"
        ])]
        cells = {str(i): value for i, value in enumerate([
            "小林妈妈", "八", "语文", "想了解假期特色班", "比较线上和线下课程", "近期已报名网课"
        ])}
        table = SimpleNamespace(id="table", user_id="user", columns=columns)
        row = SimpleNamespace(id="row", table_id="table", cells=cells, uncertain=[])

        class Query:
            def __init__(self, value): self.value = value
            def filter(self, *args): return self
            def first(self): return self.value

        class Db:
            def query(self, model): return Query(table if model is CustomerTable else row)

        ai = SimpleNamespace(api_key="key", chat=AsyncMock(return_value='''{"customer_name":"小林妈妈","identity":"八年级学生家长","product":"语文假期课程","history_summary":"曾咨询假期特色班并比较线上线下课程，近期已报名网课。","current_progress":"已报名网课，需确认是否仍有语文提升需求","expectation":"了解网课体验及后续语文提升需求"}'''))
        with patch("app.api.v1.follow_ups.get_minimax_service", return_value=ai):
            result = await organize_follow_up(OrganizeRequest(table_id="table", row_id="row"),
                                              current_user=SimpleNamespace(id="user"), db=Db())
        self.assertEqual(result.profile.product, "语文假期课程")
        self.assertIn("比较线上线下", result.profile.history_summary)
        self.assertIn("已报名网课", result.profile.current_progress)
        self.assertTrue(all(cells[str(i)] in result.source_text for i in range(3, 6)))

    async def test_education_parent_row_fills_required_fields_without_ai(self):
        columns = [{"key": str(i), "label": label} for i, label in enumerate([
            "员工姓名", "家长信息", "年级", "薄弱学科", "客户等级",
            "首次TMK沟通记录", "第二次TMK沟通记录", "第三次TMK沟通记录"
        ])]
        cells = {str(i): value for i, value in enumerate([
            "销售员甲", "小林妈妈", "八", "语文", "A",
            "家长想提升语文，考虑假期特色班", "约定下次联系", "家长说已报网课"
        ])}
        profile = _fallback(columns, cells, "")
        self.assertEqual(profile.customer_name, "小林妈妈")
        self.assertEqual(profile.identity, "八年级学生家长")
        self.assertEqual(profile.product, "语文课程（具体班型待确认）")
        self.assertEqual(profile.current_progress, "家长说已报网课")
        self.assertNotEqual(profile.current_progress, "A")
        self.assertTrue(profile.expectation)
        self.assertIn("家长想提升语文", profile.history_summary)
        self.assertIn("家长说已报网课", profile.history_summary)

    async def test_row_fields_do_not_confuse_employee_service_or_next_step(self):
        labels = ["员工姓名", "服务对象", "推销产品", "跟进进度", "下次跟进", "客户姓名"]
        columns = [{"key": str(index), "label": label} for index, label in enumerate(labels)]
        cells = {str(index): value for index, value in enumerate([
            "销售员甲", "家长", "数学课程", "待确认试听时间", "周五再联系", "客户乙"
        ])}
        profile = _fallback(columns, cells, "")
        self.assertEqual(profile.customer_name, "客户乙")
        self.assertEqual(profile.identity, "家长")
        self.assertEqual(profile.product, "数学课程")
        self.assertEqual(profile.current_progress, "待确认试听时间")
        self.assertEqual(profile.expectation, "周五再联系")

    async def test_ai_cannot_replace_explicit_fields_or_invent_product(self):
        columns = [{"key": "seller", "label": "员工姓名"},
                   {"key": "customer", "label": "客户姓名"},
                   {"key": "role", "label": "服务对象"},
                   {"key": "progress", "label": "跟进进度"}]
        row = SimpleNamespace(id="row", table_id="table", cells={
            "seller": "销售员甲", "customer": "客户乙", "role": "家长", "progress": "等待试听"
        }, uncertain=[])
        table = SimpleNamespace(id="table", user_id="user", columns=columns)

        class Query:
            def __init__(self, value): self.value = value
            def filter(self, *args): return self
            def first(self): return self.value

        class Db:
            def query(self, model): return Query(table if model is CustomerTable else row)

        ai = SimpleNamespace(api_key="key", chat=AsyncMock(return_value='''{"customer_name":"销售员甲","identity":"经理","product":"虚构产品","history_summary":"已联系","current_progress":"已成交","expectation":"再次联系"}'''))
        with patch("app.api.v1.follow_ups.get_minimax_service", return_value=ai):
            result = await organize_follow_up(OrganizeRequest(table_id="table", row_id="row"),
                                              current_user=SimpleNamespace(id="user"), db=Db())
        self.assertEqual(result.profile.customer_name, "客户乙")
        self.assertEqual(result.profile.identity, "家长")
        self.assertEqual(result.profile.product, "")
        self.assertEqual(result.profile.current_progress, "等待试听")


if __name__ == "__main__":
    unittest.main()
