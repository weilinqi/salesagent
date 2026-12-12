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
