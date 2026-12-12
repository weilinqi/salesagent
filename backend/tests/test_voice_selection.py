import unittest

from app.services.voice_selection import resolve_voice


class VoiceSelectionTests(unittest.TestCase):
    def test_corrects_mislabeled_male_voice_for_existing_mother_session(self):
        context = {"preparation": {"customer_name": "张芷毓妈妈", "target": "学生家长"}}
        self.assertEqual(resolve_voice({"voice": "Chinese (Mandarin)_Lyrical_Voice"}, context), "female-chengshu")

    def test_respects_explicit_voice_and_male_customer(self):
        mother = {"preparation": {"customer_name": "王妈妈"}}
        father = {"preparation": {"customer_name": "王爸爸"}}
        self.assertEqual(resolve_voice({"voice": "Chinese (Mandarin)_News_Anchor"}, mother), "Chinese (Mandarin)_News_Anchor")
        self.assertEqual(resolve_voice({"voice": "Chinese (Mandarin)_Lyrical_Voice"}, father), "Chinese (Mandarin)_Lyrical_Voice")

    def test_missing_voice_follows_customer_identity(self):
        self.assertEqual(resolve_voice({}, {"preparation": {"target": "奶奶"}}), "female-chengshu")
        self.assertEqual(resolve_voice({}, {"preparation": {"target": "爸爸"}}), "male-qn-qingse")
