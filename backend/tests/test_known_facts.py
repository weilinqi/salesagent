"""已知事实汇总 & 准备资料预填槽位 的测试。"""

import unittest

from app.services.conversation import deal_state, known_facts


class KnownFactsTests(unittest.TestCase):
    def test_empty_returns_empty(self):
        self.assertEqual(known_facts.build_known_facts(preparation={}), "")

    def test_preparation_fields_are_listed(self):
        text = known_facts.build_known_facts(preparation={
            "customer_name": "张女士",
            "grade": "高二",
            "organization": "松江二中",
            "subject": "数学",
        })
        self.assertIn("对练前准备资料", text)
        self.assertIn("年级：高二", text)
        self.assertIn("学校/机构：松江二中", text)
        self.assertIn("不得再当作待确认项重复询问", text)

    def test_unknown_values_are_skipped(self):
        text = known_facts.build_known_facts(preparation={"grade": "不清楚"})
        self.assertEqual(text, "")

    def test_slots_and_ledger_are_merged(self):
        text = known_facts.build_known_facts(
            preparation={"grade": "高二"},
            deal_state={"template_id": "k12_senior", "slots": {
                "student_school": {"value": "松江二中", "round": 2},
            }},
            ledger_text="已问过：价格（已答）",
        )
        self.assertIn("对话中已确认", text)
        self.assertIn("第 2 轮", text)
        self.assertIn("已问过的话题", text)


class SeedSlotsTests(unittest.TestCase):
    def test_fills_empty_slots(self):
        slots = deal_state.seed_slots_from_preparation({}, {
            "grade": "高二", "organization": "松江二中", "subject": "数学",
        })
        self.assertEqual(slots["student_grade"]["value"], "高二")
        self.assertEqual(slots["student_school"]["value"], "松江二中")
        self.assertEqual(slots["target_subject"]["value"], "数学")
        self.assertEqual(slots["student_grade"]["source"], "preparation")

    def test_does_not_overwrite_existing(self):
        existing = {"student_grade": {"value": "初一", "evidence": "家长说的"}}
        slots = deal_state.seed_slots_from_preparation(existing, {"grade": "高二"})
        self.assertEqual(slots["student_grade"]["value"], "初一")

    def test_ignores_placeholder_values(self):
        slots = deal_state.seed_slots_from_preparation({}, {"grade": "待补充", "organization": "不清楚"})
        self.assertEqual(slots, {})

    def test_seller_goal_and_product_are_not_customer_facts(self):
        legacy = {"source": "preparation", "value": "邀约测评"}
        slots = deal_state.seed_slots_from_preparation(
            {"target_goal": legacy, "preferred_format": {"value": "小班", "round": 2}},
            {"goal": "邀约测评", "product": "数学课", "target": "学生", "school": "实验中学"})
        self.assertNotIn("target_goal", slots)
        self.assertEqual(slots["preferred_format"]["value"], "小班")
        self.assertEqual(slots["parent_role"]["value"], "学生")
        self.assertEqual(slots["student_school"]["value"], "实验中学")

    def test_missing_preparation_is_safe(self):
        self.assertEqual(deal_state.seed_slots_from_preparation(None, None), {})


class TopicFilterTests(unittest.TestCase):
    def test_drops_topics_already_in_preparation(self):
        from app.services.conversation import topics as topic_rules

        items = [
            {"code": "student_grade", "stage": "S", "priority": "must", "question": "几年级？"},
            {"code": "weak_subjects", "stage": "P", "priority": "must", "question": "哪科弱？"},
            {"code": "target_goal", "stage": "N", "priority": "should", "question": "目标多少？"},
            {"code": "custom_teacher", "stage": "N", "priority": "nice", "question": "想要什么老师？"},
        ]
        result = topic_rules._drop_known(items, {"grade": "高二", "subject": "数学"})
        codes = [item["code"] for item in result]
        self.assertNotIn("student_grade", codes)
        self.assertNotIn("target_subject", codes)
        self.assertIn("weak_subjects", codes)

    def test_all_known_omits_answered_questions(self):
        from app.services.conversation import topics as topic_rules

        items = [{"code": "student_grade", "stage": "S", "priority": "must", "question": "几年级？"}]
        result = topic_rules._drop_known(items, {"grade": "高二"})
        self.assertEqual(result, [])

    def test_no_known_info_returns_original(self):
        from app.services.conversation import topics as topic_rules

        items = [{"code": "student_grade", "stage": "S", "priority": "must", "question": "几年级？"}]
        self.assertEqual(topic_rules._drop_known(items, {}), items)


if __name__ == "__main__":
    unittest.main()
