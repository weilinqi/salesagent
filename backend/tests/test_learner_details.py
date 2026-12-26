import unittest
from unittest.mock import AsyncMock, patch

from app.services.enrollment import enrollment_profile
from app.services.preparation import PreparationProfile, collect_information


class LearnerDetailsTests(unittest.IsolatedAsyncioTestCase):
    def test_reviewed_table_columns_are_combined_without_guessing_stage_or_name(self):
        for contact, stage, grade, student, expected_role, expected_name, expected_grade in [
            ("张牧诺爸爸", "小学", "4", "", "学生爸爸", "张牧诺", "小学四年级"),
            ("张牧诺爸爸", "", "4", "", "学生爸爸", "张牧诺", "4"),
            ("Alice's mum", "小学", "", "", "学生妈妈", "Alice", "小学"),
            ("孩子妈妈", "小学", "四或五年级", "", "学生妈妈", "", "小学"),
            ("张女士", "", "", "", "学生家长", "", ""),
            ("小林妈妈", "", "初二", "林一", "学生妈妈", "林一", "初二"),
        ]:
            with self.subTest(contact=contact, stage=stage):
                cells = {"沟通联系人": contact, "学段": stage, "年级": grade, "学生姓名": student, "学校": "上宝外"}
                p = enrollment_profile([{"key": k, "label": k} for k in cells], cells)
                self.assertEqual((p.target, p.student_name, p.grade), (expected_role, expected_name, expected_grade))

    async def test_labelled_facts_override_a_guessed_stage_and_parent_name(self):
        with patch('app.services.preparation.get_minimax_service') as model:
            model.return_value.chat = AsyncMock(return_value='{"grade":"小学四年级","student_name":"张女士","target":"学生妈妈"}')
            result = await collect_information(PreparationProfile(), "沟通联系人：张女士；年级：4")
        p = result['profile']
        self.assertEqual((p['grade'], p['target'], p['student_name']), ('4', '学生家长', ''))


class FollowUpMappingTests(unittest.TestCase):
    def details(self, cells, pending=()):
        from app.services.enrollment import enrollment_details
        return enrollment_details(
            [{"key": k, "source_header": k, "label": "其他"} for k in cells],
            cells, [{"column_key": k, "reviewed": False} for k in pending],
        )

    def test_explicit_contact_wins_and_student_is_not_a_parent(self):
        p, _ = self.details({"学 生 姓 名": "小禾", "家长姓名": "张女士", "沟通内容": "学校：旧校", "就读学校": "新校"})
        self.assertEqual((p.student_name, p.customer_name, p.school), ("小禾", "张女士", "新校"))
        p, _ = self.details({"学生姓名": "小禾", "沟通对象": "学生本人"})
        self.assertEqual((p.customer_name, p.target), ("小禾", "学生本人"))

    def test_no_guesses_for_pending_or_ambiguous_fields(self):
        p, info = self.details({"学生姓名": "小禾", "学校": "待核实学校", "沟通内容": "学校：旧校",
                                "联系方式": "13800138000", "回访记录": "未核实的记录"},
                               ["学生姓名", "学校", "联系方式", "回访记录"])
        self.assertFalse(p.customer_name or p.school or info["contact_hint"])
        self.assertNotIn("未核实的记录", p.history_summary)
        self.assertIn("学校", info["pending_labels"])
        p, _ = self.details({"学生姓名": "未知", "学生年级": "八年级", "客户等级": "NF",
                              "沟通内容": "住在示例中学附近", "分配顾问": "李老师"})
        self.assertFalse(p.customer_name or p.school or p.current_progress)
        self.assertEqual(p.grade, "八年级")

    def test_full_history_order_deduplication_and_masking(self):
        long_note = "上次咨询" * 300
        p, info = self.details({"沟通内容": long_note, "沟通内容（2）": long_note,
                                "第二次电话回访记录": "电话13800138000，等确认", "回访备注": "周末联系"})
        self.assertEqual(len(p.history_summary), 1000)
        self.assertEqual(info["full_history"], long_note + "；电话[手机号已脱敏]，等确认；周末联系")

    def test_explicit_school_in_history_only(self):
        p, _ = self.details({"沟通内容": "学生就读于示例中学，询问课程"})
        self.assertEqual(p.school, "示例中学")
        p, _ = self.details({"沟通内容": "学校：甲校", "跟进记录": "学校：乙校"})
        self.assertFalse(p.school)
        p, _ = self.details({"沟通内容": "学校：甲校；学校：乙校"})
        self.assertFalse(p.school)

    def test_multi_column_tmk_and_advisor_notes(self):
        p, _ = self.details({"学生姓名": "小禾", "家长信息": "未知", "客户等级": "NF",
                             "TMK沟通记录1次": "询问课时", "TMK沟通记录2次": "考虑时间",
                             "课程顾问沟通记录1次": "等学校通知", "跟进标签": "待回访"})
        self.assertEqual(p.customer_name, "小禾家长")
        self.assertEqual(p.history_summary, "询问课时；考虑时间；等学校通知")
        self.assertEqual(p.current_progress, "待回访")
