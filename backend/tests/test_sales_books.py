"""五本书方法库测试：信号识别、选书、隐私脱敏、复盘与跟进建议。"""
import unittest

from app.services import books


class BookSelectionTests(unittest.TestCase):
    def test_five_books_defined(self):
        self.assertEqual(len(books.BOOKS), 5)
        for book_id in books.BOOK_ORDER:
            self.assertIn(book_id, books.BOOKS)
            self.assertTrue(books.BOOKS[book_id]["title"].startswith("《"))

    def test_price_goes_to_negotiation(self):
        result = books.suggestion("太贵了，别家便宜很多")
        self.assertEqual(result["book_id"], "negotiation")
        self.assertIn("课时", result["reply"])

    def test_effect_concern_goes_to_customer_success(self):
        result = books.suggestion("学了一段时间没看到进步，别家还便宜")
        self.assertEqual(result["book_id"], "customer_success")
        self.assertIn("考试成绩", result["reply"])

    def test_trust_goes_to_influence(self):
        result = books.suggestion("你们教学质量怎么样，有资质吗")
        self.assertEqual(result["book_id"], "influence")

    def test_emotion_goes_to_emotional(self):
        result = books.suggestion("别再打了，不需要了")
        self.assertEqual(result["book_id"], "emotional")

    def test_short_reply_goes_to_question_selling(self):
        result = books.suggestion("哦哦")
        self.assertEqual(result["book_id"], "question_selling")

    def test_mode_price_objection_prefers_negotiation(self):
        books_list = books.select_books("好的", mode="price_objection")
        self.assertEqual(books_list[0], "negotiation")

    def test_mode_follow_up_prefers_customer_success(self):
        books_list = books.select_books("好的", mode="follow_up")
        self.assertEqual(books_list[0], "customer_success")

    def test_suggestion_never_promises_price_or_discount(self):
        result = books.suggestion("太贵了，打点折吧")
        self.assertNotIn("一定给您优惠", result["reply"])
        self.assertNotRegex(result["reply"], r"保证|包过|百分百")


class PreparationOutlineTests(unittest.TestCase):
    def test_outline_has_opening_question_and_book(self):
        outline = books.preparation_outline({
            "customer_name": "张女士", "student_name": "小明", "subject": "数学",
            "needs": "数学计算弱", "preferences": "担心没效果",
        })
        self.assertIn("张女士", outline["opening"])
        self.assertIn("数学", outline["opening"])
        self.assertTrue(outline["question"])
        self.assertEqual(outline["book_id"], "customer_success")

    def test_mode_price_outline(self):
        outline = books.preparation_outline({"customer_name": "王先生"}, mode="price_objection")
        self.assertEqual(outline["book_id"], "negotiation")

    def test_method_line_mentions_title(self):
        line = books.method_line({"needs": "价格太贵"}, "price_objection")
        self.assertIn("《优势谈判》", line)


class GuidanceContextTests(unittest.TestCase):
    def test_guidance_context_has_prompt_and_fallback(self):
        ctx = books.guidance_context("太贵了，能不能便宜点", mode="full")
        self.assertEqual(ctx["method"]["book_id"], "negotiation")
        self.assertIn("《优势谈判》", ctx["prompt_block"])


class ReviewTests(unittest.TestCase):
    def test_flags_absolute_promise(self):
        turns = books.review_turns([
            {"role": "user", "content": "您放心，我保证孩子能提分。"},
            {"role": "ai", "content": "好的"},
        ])
        self.assertEqual(len(turns), 1)
        self.assertEqual(turns[0]["book_id"], "influence")
        self.assertIn("保证", turns[0]["original"])

    def test_flags_multiple_questions(self):
        turns = books.review_turns([{"role": "user", "content": "孩子几年级？哪科弱？想报什么班？"}])
        self.assertEqual(turns[0]["book_id"], "question_selling")

    def test_clean_turn_produces_no_advice(self):
        self.assertEqual(books.review_turns([{"role": "user", "content": "很想听听孩子的想法"}]), [])


class FollowUpTests(unittest.TestCase):
    def test_renewal_advice(self):
        advice = books.follow_up_advice({"history_summary": "家长说学了一年没效果，临近续费"})
        self.assertTrue(advice["is_renewal"])
        self.assertEqual(advice["book_id"], "customer_success")
        self.assertIn("学习反馈", advice["next_action"])

    def test_follow_up_advice_has_next_contact(self):
        advice = books.follow_up_advice("家长说最近很忙，先别联系")
        self.assertIn("暂停主动联系", advice["next_contact"])


class ProfileRecommendationTests(unittest.TestCase):
    def test_weak_dimension_maps_to_book(self):
        rec = books.profile_recommendation("closing")
        self.assertEqual(rec["book_id"], "customer_success")
        self.assertIn("《客户成功》", rec["practice_tip"])

    def test_unknown_dimension_falls_back(self):
        rec = books.profile_recommendation("unknown")
        self.assertIn("book_id", rec)


class PrivacyTests(unittest.TestCase):
    def test_mask_phone_email_and_wechat(self):
        masked = books.mask_personal("家长电话13800138000，邮箱a@b.com，微信：wxid_abc123")
        self.assertNotIn("13800138000", masked)
        self.assertNotIn("a@b.com", masked)
        self.assertNotIn("wxid_abc123", masked)
        self.assertIn("[手机号已脱敏]", masked)

    def test_detects_pasted_dialogue(self):
        self.assertTrue(books.looks_like_pasted_dialogue("家长：孩子高二，数学不好\n销售：那我们先聊一下"))
        self.assertTrue(books.looks_like_pasted_dialogue("我：您孩子几年级\n家长：高二"))

    def test_normal_search_is_not_dialogue(self):
        self.assertFalse(books.looks_like_pasted_dialogue("退费规则"))
        self.assertFalse(books.looks_like_pasted_dialogue("双师课堂 效果怎么样"))


class MethodFlowTests(unittest.TestCase):
    def test_mixed_renewal_orders_methods(self):
        result = books.suggestion("老学员续费，没看到进步，别家还便宜")
        self.assertEqual(result["book_id"], "customer_success")
        self.assertEqual(result["alternatives"], ["《销售就是要转情商》", "《优势谈判》"])
        self.assertIn("学习记录", result["reply"])
        self.assertEqual((result["reply"] + result["question"]).count("？"), 1)

    def test_follow_up_is_not_always_renewal(self):
        profile = {"history_summary": "第一次咨询，家长问价格", "product": "数学"}
        self.assertFalse(books.follow_up_advice(profile)["is_renewal"])
        self.assertEqual(books.preparation_outline(profile, "follow_up")["book_id"], "negotiation")

    def test_refusal_overrides_discount_and_renewal(self):
        from app.services.conversation.spin_guidance import _normalize
        method = books.suggestion("不续费了，别再联系", mode="price_objection")
        value = _normalize({"draft": {"script": "再看看吧。", "follow_up": "还有什么顾虑？"}}, method=method)
        self.assertIn("停止", value["script"])
        self.assertFalse(value["follow_up"])

    def test_repeated_issues_count_sessions_not_turns(self):
        price = [{"role": "assistant", "content": "学费贵"}, {"role": "user", "content": "给您打折"}]
        clean = [{"role": "user", "content": "我先核实优惠条件。"}]
        result = books.practice_trend([clean, price * 3, price], "closing")
        self.assertEqual(result["book_id"], "negotiation")
        self.assertEqual(result["recent"], [False, True, True])
        self.assertEqual(result["affected"], 2)
        turn = books.review_turns(price)[0]
        self.assertEqual(turn["parent"], "学费贵")
        self.assertIn("班型", turn["replacement"])

    def test_goal_prioritizes_relevant_round_and_preserves_effect_concern(self):
        history = [{"role": "user", "content": "几年级？哪一科？"},
                   {"role": "ai", "content": "没看到进步，别家还便宜"},
                   {"role": "user", "content": "我给您打折。"}]
        summary = books.review_summary(history, {"preparation": {"goal": "处理价格异议"}})
        turn = summary["method_turns"][0]
        self.assertEqual(turn["round"], 2)
        self.assertIn("学习记录", turn["replacement"])
        self.assertEqual(turn["goal"], "处理价格异议")

    def test_masking_does_not_edit_local_messages(self):
        rows = [{"role": "user", "content": '家长：姓名：王小明，138-0013-8000'}]
        self.assertTrue(books.looks_like_pasted_dialogue("家长：太贵"))
        masked = books.masked_messages(rows)
        self.assertNotIn("王小明", masked[0]["content"])
        self.assertNotIn("138", masked[0]["content"])
        self.assertIn("王小明", rows[0]["content"])


if __name__ == "__main__":
    unittest.main()
