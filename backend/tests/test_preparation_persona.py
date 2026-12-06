"""访前准备 → 家长人设 的字段测试。

覆盖合并方案里指出的两个质量问题：
1. 姓名以前固定写死「模拟客户」，客户表里的姓名进不去；
2. 痛点和顾虑以前只是把需求/喜好复制一遍，没有拆分。
"""

import os
import unittest

os.environ.setdefault("SECRET_KEY", "prep-persona-test-secret-long-enough")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("ENVIRONMENT", "test")

from app.services.preparation import build_prepared_persona


class PreparedPersonaTests(unittest.TestCase):
    def test_uses_real_customer_name(self):
        persona = build_prepared_persona({
            "customer_name": "张女士",
            "target": "高二学生家长",
            "product": "数学网课",
            "organization": "松江二中",
            "goal": "介绍课程并安排试听",
        })
        self.assertEqual(persona["name"], "张女士")

    def test_falls_back_to_default_name(self):
        persona = build_prepared_persona({"target": "家长", "product": "数学网课", "goal": "试听"})
        self.assertEqual(persona["name"], "模拟客户")

    def test_splits_needs_into_pain_points(self):
        persona = build_prepared_persona({
            "product": "数学网课",
            "goal": "试听",
            "needs": "孩子函数差、做题慢，怕跟不上",
        })
        self.assertEqual(persona["pain_points"], ["孩子函数差", "做题慢", "怕跟不上"])

    def test_splits_preferences_into_concerns(self):
        persona = build_prepared_persona({
            "product": "数学网课",
            "goal": "试听",
            "preferences": "怕花钱；怕没效果",
        })
        self.assertEqual(persona["concerns"], ["怕花钱", "怕没效果"])

    def test_keeps_single_value_when_no_separator(self):
        persona = build_prepared_persona({
            "product": "数学网课",
            "goal": "试听",
            "needs": "只说了想补数学",
        })
        self.assertEqual(persona["pain_points"], ["只说了想补数学"])

    def test_extras_go_into_background(self):
        persona = build_prepared_persona({
            "product": "数学网课",
            "goal": "试听",
            "extras": "年级：高二；备注：已试听",
        })
        self.assertIn("客户表格补充信息", persona["background"])
        self.assertIn("已试听", persona["background"])

    def test_empty_profile_is_safe(self):
        persona = build_prepared_persona({})
        self.assertEqual(persona["name"], "模拟客户")
        self.assertEqual(persona["pain_points"], [])
        self.assertEqual(persona["concerns"], [])


if __name__ == "__main__":
    unittest.main()
