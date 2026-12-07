import unittest
from app.services.conversation.customer_voice import audience, opening, dialogue_rules

class CustomerVoiceTests(unittest.TestCase):
    def test_personal_roles_are_not_corporate_buyers(self):
        for title in ('老人', '学生家长', '退休教师'):
            persona = {'title': title, 'company': '某公司'}
            self.assertEqual(audience(persona), 'personal')
            self.assertNotIn('选型', opening(persona))
    def test_personal_purchase_overrides_job(self):
        self.assertEqual(audience({'title':'工程师', 'scenario_context':'给孩子购买手机'}), 'personal')
    def test_professional_and_unknown(self):
        self.assertEqual(audience({'title':'采购经理'}), 'professional')
        self.assertEqual(audience({'company':'某公司'}), 'neutral')
    def test_rules_cover_followup_and_no_stereotypes(self):
        rules = dialogue_rules({'title':'老人'})
        self.assertIn('已回答清楚的问题不重复追问', rules)
        self.assertIn('不推断收入', rules)


class ContextualOpeningTests(unittest.IsolatedAsyncioTestCase):
    async def test_opening_receives_product_identity_and_need(self):
        from unittest.mock import AsyncMock
        from app.services.preparation import build_prepared_persona
        from app.services.conversation.customer_voice import generate_customer_opening
        persona = build_prepared_persona({'product':'数学拔高课','target':'高二学生家长','needs':'数学提高20分','goal':'介绍课程'})
        chat = AsyncMock(return_value='这门数学课会先了解孩子哪些地方需要加强吗？')
        result = await generate_customer_opening(persona, chat)
        prompt = chat.call_args.kwargs['messages'][0]['content']
        for fact in ('数学拔高课', '高二学生家长', '数学提高20分'):
            self.assertIn(fact, prompt)
        self.assertEqual(result, chat.return_value)
        self.assertIn('资料已给出的年级', dialogue_rules(persona))

    async def test_outage_keeps_product_without_inventing_claims(self):
        from unittest.mock import AsyncMock
        from app.services.conversation.customer_voice import generate_customer_opening
        result = await generate_customer_opening({'title':'老人','product':'智能手机'}, AsyncMock(side_effect=RuntimeError()))
        self.assertIn('智能手机', result)
        self.assertNotIn('项目', result)

    async def test_seller_greeting_is_not_used_as_customer_opening(self):
        from unittest.mock import AsyncMock
        from app.services.conversation.customer_voice import generate_customer_opening
        persona = {'name':'小林妈妈', 'title':'八年级学生家长', 'product':'数学课程', 'training_mode':'follow_up',
                   'current_situation':'妈妈您好，上次聊到孩子成绩80分，这次主要想看看有没有变化。'}
        incorrect = '妈妈您好，上次聊到孩子数学成绩80分，这次主要想看看近期成绩有没有变化？'
        result = await generate_customer_opening(persona, AsyncMock(return_value=incorrect))
        self.assertNotEqual(result, incorrect)
        self.assertNotIn('妈妈您好', result)
        self.assertNotIn('80分', result)
        correct = '孩子的数学还是有些吃力，你们的课会先看看他具体哪里没掌握吗？'
        self.assertEqual(await generate_customer_opening(persona, AsyncMock(return_value=correct)), correct)

    def test_customer_name_survives_validation_and_cached_identity_is_corrected(self):
        from app.services.preparation import PreparationProfile, restore_prepared_persona
        profile = PreparationProfile(customer_name='张女士', target='采购经理', product='设备', goal='预约演示',
                                     history_summary='客户希望先了解维护成本', current_progress='等待报价')
        restored = restore_prepared_persona({'training_mode':'follow_up','preparation':profile.model_dump()},
                                           {'name':'销售员甲', 'voice':'saved'})
        self.assertEqual(restored['name'], '张女士')
        self.assertEqual(restored['customer_name'], '张女士')
        self.assertEqual(restored['history_summary'], '客户希望先了解维护成本')
        self.assertEqual(restored['voice'], 'saved')
        rules = dialogue_rules(restored)
        self.assertIn('user 消息来自推销方', rules)
        self.assertIn('接待人、使用者', rules)
