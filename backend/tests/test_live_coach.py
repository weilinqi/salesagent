import unittest

from app.services.conversation.spin_guidance import _normalize, _coach_prompt, _clean_text, _needs_lookup


class LiveCoachTests(unittest.TestCase):
    def test_unusable_advice_does_not_replace_local_card(self):
        for phrase in ('免费测评，20分钟出结果。', '请周六xxx点来校区。', '保证提分。',
                       '我们可以安排试听。', '想了解' * 40 + '？', '那我们这周六', '几年级？考多少分？'):
            result = _normalize({'draft': {'script': phrase, 'reminder': '免费测评', 'next_step': '直接约试听'}})
            self.assertEqual(result['script'], '', phrase)
            self.assertFalse(result['reminder'])
            self.assertFalse(result['next_step'])

    def test_only_current_policy_questions_can_trigger_lookup(self):
        self.assertFalse(_needs_lookup({'transcript': '顾问：试听吗？\n家长：基础能不能跟上？'}))
        self.assertTrue(_needs_lookup({'transcript': '家长：每节课多少钱？'}))
        self.assertFalse(_needs_lookup({'transcript': '家长：退费政策？', 'search_attempted': True}))

    def test_voice_tags_and_prompt(self):
        self.assertEqual(_clean_text('跟不上(exhale)？'), '跟不上？')
        script = '先从最近的英语作业看看，孩子在哪一步最需要提示？'
        self.assertEqual(_normalize({'draft': {'script': script}})['script'], script)
        for mode in ('full', 'price_objection', 'rejection', 'follow_up'):
            prompt = _coach_prompt({'training_mode': mode, 'transcript': '家长：咨询英语课。'})
            self.assertNotIn('xxx', prompt[0]['content'])
            self.assertIn('咨询某学科不代表该科薄弱', prompt[0]['content'])
