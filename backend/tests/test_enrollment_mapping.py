"""客户表格行 → 对练对象信息 的映射测试。"""

import unittest

from app.services.enrollment import enrollment_profile


def columns(*labels):
    return [
        {"key": f"c{index}", "label": label, "source_header": label}
        for index, label in enumerate(labels)
    ]


class EnrollmentMappingTests(unittest.TestCase):
    def test_standard_headers_map_to_object_fields(self):
        cols = columns("家长姓名", "学生姓名", "年级", "学校", "学科", "已报课程", "报名意向")
        cells = {
            "c0": "张女士", "c1": "张小明", "c2": "高二", "c3": "松江二中",
            "c4": "数学", "c5": "数学提高班", "c6": "有意向，等孩子同意",
        }
        profile = enrollment_profile(cols, cells)
        self.assertEqual(profile.customer_name, "张女士")
        self.assertEqual(profile.student_name, "张小明")
        self.assertEqual(profile.grade, "高二")
        self.assertEqual(profile.organization, "松江二中")
        self.assertEqual(profile.school, "松江二中")
        self.assertEqual(profile.subject, "数学")
        self.assertEqual(profile.enrolled_course, "数学提高班")
        self.assertEqual(profile.enrollment_intent, "有意向，等孩子同意")

    def test_fuzzy_headers_still_land_in_object_fields(self):
        cols = columns("孩子年级", "薄弱学科", "孩子学校")
        cells = {"c0": "初三", "c1": "英语", "c2": "实验中学"}
        profile = enrollment_profile(cols, cells)
        self.assertEqual(profile.grade, "初三")
        self.assertEqual(profile.subject, "英语")
        self.assertEqual(profile.organization, "实验中学")

    def test_subject_status_goes_to_needs_not_subject(self):
        cols = columns("学科状况")
        cells = {"c0": "数学计算粗心，做题速度慢"}
        profile = enrollment_profile(cols, cells)
        self.assertEqual(profile.needs, "数学计算粗心，做题速度慢")
        self.assertEqual(profile.subject, "")

    def test_phone_like_columns_are_skipped(self):
        cols = columns("家长姓名", "家长手机号", "微信号")
        cells = {"c0": "李爸爸", "c1": "13800000000", "c2": "li_parent"}
        profile = enrollment_profile(cols, cells)
        self.assertEqual(profile.customer_name, "李爸爸")
        self.assertNotIn("13800000000", profile.extras)
        self.assertNotIn("li_parent", profile.extras)

    def test_unknown_columns_go_to_extras(self):
        cols = columns("家长姓名", "来源渠道")
        cells = {"c0": "王妈妈", "c1": "地推"}
        profile = enrollment_profile(cols, cells)
        self.assertIn("来源渠道", profile.extras)
        self.assertIn("地推", profile.extras)

    def test_low_grade_grade_is_kept(self):
        cols = columns("年级")
        cells = {"c0": "高一"}
        profile = enrollment_profile(cols, cells)
        self.assertEqual(profile.grade, "高一")


if __name__ == "__main__":
    unittest.main()
