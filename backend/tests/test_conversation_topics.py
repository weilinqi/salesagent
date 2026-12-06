"""话题卡生成规则测试：解析、清洗、兜底、排序。"""

import unittest

from app.services.conversation import topics


class ParseTests(unittest.TestCase):
    def test_parses_valid_json(self):
        raw = '{"topics":[{"code":"student_grade","label":"年级","stage":"S","priority":"must","question":"孩子几年级？","why":"定班型"}]}'
        result = topics.parse_topics(raw)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["code"], "student_grade")
        self.assertEqual(result[0]["stage"], "S")

    def test_tolerates_code_block_and_noise(self):
        raw = '好的，下面是结果：\n```json\n{"topics":[{"code":"custom_score","question":"考多少分？"}]}\n```'
        result = topics.parse_topics(raw)
        self.assertEqual(result[0]["code"], "custom_score")
        self.assertEqual(result[0]["stage"], "P")
        self.assertEqual(result[0]["priority"], "should")

    def test_unknown_code_is_namespaced(self):
        raw = '{"topics":[{"code":"weird_key","question":"随便问问"}]}'
        result = topics.parse_topics(raw)
        self.assertTrue(result[0]["code"].startswith("custom_"))

    def test_drops_items_without_question(self):
        raw = '{"topics":[{"code":"student_grade"},{"code":"student_school","question":"哪个学校？"}]}'
        result = topics.parse_topics(raw)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["code"], "student_school")

    def test_invalid_json_returns_empty(self):
        self.assertEqual(topics.parse_topics("抱歉我无法生成"), [])
        self.assertEqual(topics.parse_topics(""), [])


class FallbackTests(unittest.TestCase):
    def test_fallback_covers_core_topics(self):
        result = topics.fallback_topics({"organization": "松江二中", "product": "数学网课"})
        codes = [item["code"] for item in result]
        self.assertIn("student_grade", codes)
        self.assertIn("weak_subjects", codes)
        self.assertIn("松江二中", result[2]["question"])
        self.assertIn("数学网课", result[5]["question"])

    def test_fallback_without_profile_still_works(self):
        result = topics.fallback_topics({})
        self.assertGreaterEqual(len(result), 6)


class SortTests(unittest.TestCase):
    def test_must_topics_come_first(self):
        items = [
            {"code": "a", "priority": "nice", "stage": "N", "sort_order": 0},
            {"code": "b", "priority": "must", "stage": "P", "sort_order": 1},
            {"code": "c", "priority": "should", "stage": "S", "sort_order": 2},
        ]
        ordered = topics.sort_topics(items)
        self.assertEqual([item["code"] for item in ordered], ["b", "c", "a"])


if __name__ == "__main__":
    unittest.main()
