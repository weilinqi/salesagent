import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services.school_context import school_search_name, school_result_matches, resolve_school_name, extract_school
from app.services.customer_tables import _cell_issue, refresh_existing_table_schema
from app.services.preparation import PreparationProfile, collect_information, build_prepared_persona
from app.services.sales_material import research, search_key
from app.api.v1.follow_ups import _fallback, OrganizeRequest, organize_follow_up


class SchoolContextTests(unittest.IsolatedAsyncioTestCase):
    def test_known_aliases_resolve_exactly_and_do_not_merge_branches(self):
        for short, full in [('松二', '上海市松江二中'), ('上中', '上海市上海中学'), ('建平', '上海市建平中学'),
                            ('华二松江', '华东师范大学第二附属中学松江分校'), ('复旦附中', '复旦大学附属中学')]:
            self.assertEqual(school_search_name(short), full)
            self.assertTrue(school_result_matches(short, full + '学校简介，重视学生培养和教学。'))
        self.assertFalse(school_result_matches('上中', '上中科技有限公司介绍，业务是学校管理软件。'))
        self.assertFalse(school_result_matches('建平', '建平公司简介，主营业务是教育设备与学校服务。'))
        self.assertFalse(school_result_matches('华二松江', '华东师范大学第二附属中学本部学校简介。'))
        self.assertFalse(school_result_matches('华二松江', '华东师范大学第二附属中学松江实验学校简介。'))
        self.assertFalse(school_result_matches('上中', '上海中学国际部学校介绍。'))
        self.assertFalse(school_result_matches('上中', '上中国际学校教学介绍。'))
        self.assertFalse(school_result_matches('松二', '松二附校学校简介。'))
        self.assertEqual(school_search_name('华二松江实验'), '华二松江实验')

    async def test_new_aliases_require_explicit_authority_evidence_and_ambiguity_is_not_guessed(self):
        row = {'title': '招生说明', 'snippet': '上海市示例中学（简称“示中”）是一所公办学校。', 'url': 'https://edu.example.gov.cn/school'}
        search = AsyncMock(return_value=[row])
        self.assertEqual(await resolve_school_name('示中', search), '上海市示例中学')
        self.assertIn('学校 简称 全称 教育局', search.await_args.args[0])
        self.assertEqual(await resolve_school_name('示中', AsyncMock(return_value=[{**row, 'url': 'https://advert.example.com/a'}])), '示中')
        other = {**row, 'snippet': '另一市示例中学（简称“示中”）是一所公办学校。'}
        self.assertEqual(await resolve_school_name('示中', AsyncMock(return_value=[row, other])), '示中')

    def test_customer_school_is_extracted_from_labels_and_natural_child_phrases(self):
        self.assertEqual(extract_school('客户姓名：王女士；学校：上中；接待人：小陈'), '上中')
        self.assertEqual(extract_school('孩子在松二读高一，想了解数学课'), '松二')
        self.assertEqual(extract_school('我想向就读于建平的高二学生家长介绍课程'), '建平')
        self.assertEqual(extract_school('销售员就职于某机构'), '')
        columns = [{'key': 'seller', 'label': '员工姓名'}, {'key': 'name', 'label': '家长信息'}, {'key': 'school', 'label': '学校'}]
        profile = _fallback(columns, {'seller': '销售员甲', 'name': '王女士', 'school': '复旦附中'}, '')
        self.assertEqual(profile.school, '复旦附中')
        self.assertEqual(profile.customer_name, '王女士')

    async def test_follow_up_school_is_optional_and_preserves_explicit_school_despite_wrong_model(self):
        ai = SimpleNamespace(api_key='synthetic', chat=AsyncMock(return_value='{"customer_name":"王女士","school":"另一所学校"}'))
        with patch('app.api.v1.follow_ups.get_minimax_service', return_value=ai):
            result = await organize_follow_up(OrganizeRequest(description='客户姓名：王女士；学校：华二松江'), current_user=SimpleNamespace(id='user'), db=None)
        self.assertEqual(result.profile.school, '华二松江')
        p = PreparationProfile(product='数学课程', target='家长', goal='预约试听')
        self.assertTrue(p.ready)
        self.assertEqual(p.school, '')
        self.assertEqual(build_prepared_persona({**p.model_dump(), 'school': '松二'})['school'], '松二')

    async def test_offline_text_extraction_keeps_school_abbreviation_and_does_not_invent_it(self):
        with patch('app.services.preparation.get_minimax_service', side_effect=RuntimeError('offline')):
            result = await collect_information(PreparationProfile(), '学校：松二；产品：数学课；对象：家长；目标：试听', 'follow_up')
        self.assertEqual(result['profile']['school'], '松二')

    async def test_research_prioritizes_school_namesakes_and_does_not_search_the_parent_name(self):
        rows = [{'title': '上中科技公司简介', 'snippet': '上中科技主营业务为学校软件。', 'url': 'https://company.example.com/a'},
                {'title': '上海市上海中学学校简介', 'snippet': '上海市上海中学办学历史悠久，开展高二数学教学。', 'url': 'https://www.shs.cn/about'}]
        async def roles(org, product, needs, target):
            return dict(customer=org, seller='', product=product, need=needs, target=target)
        search = AsyncMock(return_value=rows)
        with patch('app.services.sales_material.identify_roles', side_effect=roles), patch('app.services.sales_material.search_via_mcp', new=search), patch('app.services.sales_material.summarize', new=AsyncMock(return_value=[])):
            result = await research('', '数学课程', '', '高二家长', 'follow_up', school='上中')
        queries = '\n'.join(call.args[0] for call in search.await_args_list)
        self.assertIn('上海市上海中学', queries)
        self.assertIn('学校', queries)
        self.assertIn('高二', queries)
        self.assertTrue(result['sources'])
        self.assertTrue(all('company.example.com' not in source['url'] for source in result['sources']))
        self.assertEqual(result['search_key'], search_key('', '数学课程', '', '高二家长', '上中'))
        self.assertNotEqual(result['search_key'], search_key('', '数学课程', '', '高二家长', '建平'))


class ParentheticalNotesTests(unittest.TestCase):
    def test_ordinary_notes_use_the_core_value_without_dropping_any_source_text(self):
        for kind, value in [('date', '5/11（孩子放学后联系）'), ('phone', '13812345678(妈妈接听)'),
                            ('amount', '2000（已与家长确认）'), ('email', 'parent@example.com（父亲邮箱）'),
                            ('date', '（家长希望周末联系）')]:
            self.assertIsNone(_cell_issue({'semantic_type': kind}, value), value)
        value = '13812345678（妈妈接听）'
        columns, cards = refresh_existing_table_schema(
            [{'key': 'x', 'label': '电话', 'source_header': '电话', 'semantic_type': 'phone', 'confidence': 0.9}],
            [{'x': value}], [[{'column_key': 'x', 'label': '电话', 'value': value, 'reason': '该值不符合已识别列的电话格式', 'reviewed': False}]],
        )
        self.assertEqual(cards, [[]])
        self.assertEqual(columns[0]['semantic_type'], 'phone')

    def test_unbalanced_uncertain_or_garbled_notes_and_invalid_core_values_still_need_review(self):
        for value in ('（？？）', '（待确认）', '（待核实日期）', '5/11（孩子放学', '5/11）', '5/11（啊啊啊啊）', '5/11（孩子asdfgh）'):
            self.assertIsNotNone(_cell_issue({'semantic_type': 'date'}, value), value)
        self.assertIsNotNone(_cell_issue({'semantic_type': 'phone'}, '号码待补（妈妈接听）'))


if __name__ == '__main__':
    unittest.main()
