"""Tests for concise, customer-relevant follow-up archive sources."""
import unittest

from app.services.follow_up_archive_pdf import _select_relevant_sources, has_practice_exchange


class FollowUpArchivePdfTests(unittest.TestCase):
    def test_history_requires_sales_message_followed_by_customer_reply(self):
        self.assertFalse(has_practice_exchange([]))
        self.assertFalse(has_practice_exchange([{"role":"ai","content":"您好"}]))
        self.assertFalse(has_practice_exchange([{"role":"user","content":"您好。"},{"role":"ai","content":"你找我有什么事？"}]))
        self.assertFalse(has_practice_exchange([{"role":"user","content":"[系统：没听清，请重试]"},{"role":"ai","content":"您好"}]))
        self.assertFalse(has_practice_exchange([{"role":"ai","content":"您好"},{"role":"user","content":"想回访一下"}]))
        self.assertTrue(has_practice_exchange([{"role":"user","content":"想回访一下"},{"role":"ai","content":"可以，我想先确认安排"}]))

    def test_keeps_relevant_sources_and_merges_duplicate_search_results(self):
        customer = {
            "subject": "数学",
            "profile": {
                "needs": "高一数学期末提分",
                "current_progress": "下周确认试听时间",
            },
        }
        sources = [
            {
                "title": "高一数学期末复习重点",
                "summary": "针对高一期末函数与数列复习，适合用来准备学习诊断问题。后续内容不应重复展示。",
                "url": "https://example.edu/math/review?from=search",
                "publisher": "示例教育网",
            },
            {
                "title": "高一数学期末复习重点（更新）",
                "summary": "函数和数列是本次复习的重点，可据此确认客户的薄弱环节。",
                "url": "https://example.edu/math/review",
                "publisher": "示例教育网",
            },
            {
                "title": "义务教育数学课程标准",
                "summary": "这是宽泛的课程标准，不是针对高中客户本次期末复习的资料。",
                "url": "https://standard.example/math",
            },
            {
                "title": "通货膨胀走势解读",
                "summary": "与数学回访无关的财经资料。",
                "url": "https://finance.example/inflation",
            },
        ]

        selected = _select_relevant_sources(customer, [], sources)

        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["merged_count"], 2)
        self.assertEqual(selected[0]["title"], "高一数学期末复习重点")
        self.assertLessEqual(len(selected[0]["summary"]), 2 * 170 + 1)
        self.assertNotIn("通货膨胀", selected[0]["summary"])

    def test_same_topic_reprints_merge_across_different_urls(self):
        customer = {"subject": "设备维护", "profile": {}}
        sources = [
            {"title": "设备维护常见故障排查指南", "summary": "设备维护前先确认故障现象。", "url": "https://one.example/guide"},
            {"title": "设备维护常见故障排查指南", "summary": "设备维护前先确认故障现象。", "url": "https://two.example/reprint"},
        ]
        selected = _select_relevant_sources(customer, [], sources)
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["merged_count"], 2)
        self.assertLessEqual(len(selected[0]["summary"]), 170)

    def test_unrelated_sources_are_not_kept_to_fill_the_list(self):
        selected = _select_relevant_sources(
            {"subject": "设备维护", "profile": {}}, [],
            [{"title": "数学课程大纲", "summary": "小学数学课程介绍。"}],
        )
        self.assertEqual(selected, [])

    def test_saved_search_sources_survive_customer_alias_mismatch(self):
        customer = {"subject": "", "profile": {"organization": "上宝外"}}
        sources = [{
            "title": "上海大学附属宝山外国语学校办学概况",
            "summary": "学校为九年一贯制学校。",
            "url": "https://school.example/profile",
        }]
        self.assertEqual(_select_relevant_sources(customer, [], sources), [])
        selected = _select_relevant_sources(customer, [], sources, allow_unmatched=True)
        self.assertEqual(len(selected), 1)
        self.assertIn("上海大学附属宝山外国语学校", selected[0]["title"])


if __name__ == "__main__":
    unittest.main()
