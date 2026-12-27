import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services.school_context import school_search_name, school_official_url, school_result_matches, resolve_school_name, extract_school
from app.services.customer_tables import _cell_issue, refresh_existing_table_schema
from app.services.preparation import BackgroundRequest, PreparationProfile, collect_information, build_prepared_persona
from app.services.sales_material import MaterialBackground, research, search_key
from app.api.v1.practice import _prepare_background_result, start_background_job, get_background_job
from app.api.v1.follow_ups import _fallback, OrganizeRequest, organize_follow_up


class SchoolContextTests(unittest.IsolatedAsyncioTestCase):
    async def test_grade_seven_keeps_school_and_general_sources_when_research_fails(self):
        body = BackgroundRequest(public_only=True, organization='华二紫竹', school='华二紫竹', grade='7')
        with patch('app.services.sales_material.research', new=AsyncMock(side_effect=RuntimeError('offline'))):
            result = await _prepare_background_result(body)
        MaterialBackground.model_validate(result)
        self.assertEqual(result['organization'], '上海民办圣华紫竹双语学校')
        self.assertTrue(any(source['url'] == 'https://www.shzzbs.com/' for source in result['sources']))
        self.assertTrue(any('moe.gov.cn' in source['url'] for source in result['sources']))
        self.assertTrue(result['search_key'].startswith('public:'))

    async def test_background_job_reports_actual_completion(self):
        release = asyncio.Event()
        async def perform(_body, progress):
            progress(45, '已完成校名核验')
            await release.wait()
            return {'organization': '上海民办圣华紫竹双语学校'}

        with patch('app.api.v1.practice._prepare_background_result', side_effect=perform):
            started = await start_background_job(BackgroundRequest(school='华二紫竹', grade='9年级'))
            from uuid import UUID
            for _ in range(10):
                await asyncio.sleep(0)
                if (await get_background_job(UUID(started['job_id'])))['progress'] == 45:
                    break
            job = await get_background_job(UUID(started['job_id']))
            self.assertEqual(job['progress'], 45)
            release.set()
            for _ in range(10):
                await asyncio.sleep(0)
                if (await get_background_job(UUID(started['job_id'])))['status'] == 'completed':
                    break
            finished = await get_background_job(UUID(started['job_id']))
        self.assertEqual(finished['status'], 'completed')
        self.assertEqual(finished['progress'], 100)
        self.assertEqual(finished['result']['organization'], '上海民办圣华紫竹双语学校')

    async def test_huaer_zizhu_uses_junior_high_context_and_official_rename(self):
        current = '上海民办圣华紫竹双语学校'
        high = '华东师范大学第二附属中学紫竹校区'
        search = AsyncMock(return_value=[])
        with patch('app.services.research_digest.ask_json',
                   new=AsyncMock(return_value={'candidates': [high]})) as model:
            resolved = await resolve_school_name('华二紫竹', search, '初三孩子，9年级数学，计划高中衔接课程')
        self.assertEqual(resolved, current)
        model.assert_awaited_once()
        self.assertEqual(model.await_args.args[1]['school_hint'], '华二紫竹')
        search.assert_not_awaited()
        self.assertEqual(school_search_name('上海民办华二紫竹双语学校'), current)
        self.assertFalse(school_result_matches(current, high + '高中学校简介'))
        with patch('app.services.research_digest.ask_json',
                   new=AsyncMock(return_value={'candidates': [current]})):
            self.assertEqual(await resolve_school_name('华二紫竹', search), '')

    async def test_supplemental_grade_context_reaches_school_resolution(self):
        current = '上海民办圣华紫竹双语学校'
        with patch('app.services.research_digest.ask_json',
                   new=AsyncMock(return_value={'candidates': ['华东师范大学第二附属中学紫竹校区']})), \
             patch('app.services.sales_material.search_via_mcp', new=AsyncMock(return_value=[])), \
             patch('app.services.sales_material.summarize', new=AsyncMock(return_value=[])):
            result = await research('华二紫竹', '高中数学衔接课程', '数学', '', admissions=True,
                                    school_context='孩子初三，正在读9年级')
        self.assertEqual(result['organization'], current)
        self.assertTrue(any(source['url'] == 'https://www.shzzbs.com/' for source in result['sources']))

    def test_known_aliases_resolve_exactly_and_do_not_merge_branches(self):
        for short, full in [('松二', '上海市松江二中'), ('上宝外', '上海大学附属宝山外国语学校'), ('上中', '上海市上海中学'), ('建平', '上海市建平中学'),
                            ('华二松江', '华东师范大学第二附属中学松江分校'), ('复旦附中', '复旦大学附属中学'),
                            ('上外云间', '上海外国语大学附属外国语学校松江云间中学'),
                            ('至德', '上海民办至德实验学校'), ('上实', '上海市实验学校'),
                            ('复附', '复旦大学附属中学')]:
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

    async def test_requested_nicknames_use_model_then_return_verified_school_sources(self):
        for short in ('上外云间', '建平', '松二', '复附', '至德', '上实'):
            with self.subTest(short=short):
                full = school_search_name(short)
                url = school_official_url(short)
                row = {'title': full, 'snippet': full + '学校简介，介绍办学情况。', 'url': url}
                search = AsyncMock(return_value=[row])
                with patch('app.services.research_digest.ask_json',
                           new=AsyncMock(side_effect=[
                               {'candidates': ['上海市至德中学' if short == '至德' else full]},
                               {'items': []},  # A generic profile heading has no facts to summarize.
                               {'summary': ''},  # A second pass on a local official record may abstain too.
                           ])) as model, \
                     patch('app.services.sales_material.search_via_mcp', new=search), \
                     patch('app.services.sales_material.summarize', new=AsyncMock(return_value=[])):
                    result = await research(short, '数学课', '数学', '8', admissions=True)
                retry = short in ('复附', '至德')
                self.assertEqual(model.await_count, 3 if retry else 2)
                if retry:
                    self.assertIn(full, model.await_args_list[-1].args[1]['evidence'])
                self.assertEqual(model.await_args_list[0].args[1]['school_hint'], short)
                self.assertEqual(model.await_args_list[1].args[1]['groups'][0]['scope'], full)
                self.assertIsNone(result['education_sections'][0]['source'])
                self.assertEqual(result['organization'], full)
                self.assertTrue(any(source['topic'] == '机构背景' and source['url'] == url
                                    for source in result['sources']))
                self.assertTrue(any('"' + full + '"' in call.args[0] for call in search.await_args_list))
                self.assertFalse(any('"' + short + '"' in call.args[0] for call in search.await_args_list))

    async def test_malformed_school_search_link_is_not_shown(self):
        full = school_search_name('上外云间')
        good = school_official_url('上外云间')
        rows = [
            {'title': full, 'snippet': full + '学校简介，介绍办学情况。',
             'url': 'https://www.songjiang.gov.cn/shsj_main%5Cbroken.pdf'},
            {'title': full, 'snippet': full + '学校简介，介绍办学情况。', 'url': good},
        ]
        with patch('app.services.research_digest.ask_json',
                   new=AsyncMock(return_value={'candidates': [full]})), \
             patch('app.services.sales_material.search_via_mcp', new=AsyncMock(return_value=rows)), \
             patch('app.services.sales_material.summarize', new=AsyncMock(return_value=[])):
            result = await research('上外云间', '数学课', '数学', '8', admissions=True)
        self.assertTrue(result['sources'])
        self.assertFalse(any('%5c' in source['url'].lower() for source in result['sources']))

    def test_verified_school_does_not_accept_another_short_name_match(self):
        self.assertFalse(school_result_matches('上海民办至德实验学校',
                         '苏州市至德教育集团学校简介，开展中小学教育。'))
        self.assertFalse(school_result_matches('上海市实验学校',
                         '上实附小学校简介，开展小学教育。'))

    async def test_former_school_name_resolves_from_official_rename_notice(self):
        old = '淞谊中学'
        current = '上海市宝山区淞谊实验学校'
        row = {'title': '宝山区教育局更名公告',
               'snippet': '上海市淞谊中学更名为' + current + '。该校为九年一贯制学校。',
               'url': 'https://xxgk.shbsq.gov.cn/article.html'}
        search = AsyncMock(return_value=[row])
        with patch('app.services.research_digest.ask_json',
                   new=AsyncMock(return_value={'candidates': [current]})) as model:
            self.assertEqual(await resolve_school_name(old, search), current)
        model.assert_awaited_once()
        self.assertIn('\"' + current + '\"', search.await_args.args[0])
        with patch('app.services.research_digest.ask_json',
                   new=AsyncMock(return_value={'candidates': [current]})):
            self.assertEqual(await resolve_school_name(old, AsyncMock(return_value=[
                {**row, 'url': 'https://advert.example.com/a'}])), current)

    async def test_model_first_candidate_is_searched_before_directory_fallback(self):
        first = '上海市淞宜实验学校'
        expected = '上海市宝山区淞谊实验学校'
        search = AsyncMock(return_value=[])
        with patch('app.services.research_digest.ask_json',
                   new=AsyncMock(return_value={'candidates': [first]})) as model:
            self.assertEqual(await resolve_school_name('淞宜', search, '上海 宝山 8年级'), expected)
        model.assert_awaited_once()
        self.assertTrue(search.await_args_list)
        self.assertEqual(search.await_args_list[0].args[0].split('"')[1], first)
        self.assertFalse(any('"淞宜"' in call.args[0] for call in search.await_args_list))

    async def test_model_candidates_search_concurrently_but_keep_priority(self):
        first = '上海市示甲实验学校'
        second = '上海市示甲外国语学校'
        second_started = asyncio.Event()

        async def search(query, _count):
            if first in query:
                await second_started.wait()
            if second in query:
                second_started.set()
            return []

        with patch('app.services.research_digest.ask_json',
                   new=AsyncMock(return_value={'candidates': [first, second]})):
            result = await asyncio.wait_for(resolve_school_name('示甲', search), timeout=1)
        self.assertEqual(result, '')
        self.assertTrue(second_started.is_set())

    async def test_school_directory_rejects_wrong_grade_and_supports_school_stage(self):
        for hint, grade, expected in [
            ('杨泰', '8年级', '上海市宝山区杨泰实验中学'),
            ('杨泰', '5年级', '上海市宝山区杨泰实验小学'),
            ('吴淞实验', '7年级', '上海市吴淞实验学校'),
            ('宝山实验', '9年级', '上海市宝山实验学校')]:
            with self.subTest(hint=hint, grade=grade):
                with patch('app.services.research_digest.ask_json',
                           new=AsyncMock(return_value={'candidates': []})) as model:
                    self.assertEqual(await resolve_school_name(hint, AsyncMock(return_value=[]), grade), expected)
                model.assert_awaited_once()

    async def test_model_guess_is_searched_but_documented_old_name_wins(self):
        for short, guessed, expected in [
            ('宝外', '上海宝山区世外学校', '上海大学附属宝山外国语学校'),
            ('宝教院实验', '上海市宝山区教育学院附属中学', '上海市宝山区淞谊实验学校'),
            ('新世纪', '上海市宝钢新世纪学校', '上海市宝山实验学校分校')]:
            with self.subTest(short=short):
                search = AsyncMock(return_value=[])
                with patch('app.services.research_digest.ask_json',
                           new=AsyncMock(return_value={'candidates': [guessed]})) as model:
                    self.assertEqual(await resolve_school_name(short, search, '8年级'), expected)
                model.assert_awaited_once()
                self.assertTrue(search.await_args_list[0].args[0].startswith('"' + guessed + '"'))
                self.assertTrue(any(call.args[0].startswith('"' + expected + '"')
                                    for call in search.await_args_list))

    async def test_directory_source_is_shown_when_search_has_no_school_result(self):
        with patch('app.services.sales_material.search_via_mcp', new=AsyncMock(return_value=[])), \
             patch('app.services.research_digest.ask_json',
                   new=AsyncMock(return_value={'candidates': ['上海市月浦中学']})), \
             patch('app.services.sales_material.summarize', new=AsyncMock(return_value=[])):
            result = await research('', '数学课', '数学', '8', school='月浦中学', admissions=True)
        self.assertEqual(result['organization'], '上海市月浦中学')
        self.assertTrue(any(source['topic'] == '机构背景' and 'xxgk.shbsq.gov.cn' in source['url']
                            for source in result['sources']))

    async def test_unknown_nickname_is_guessed_before_search_and_verified(self):
        full = '上海示范大学附属宝山外国语学校'
        row = {'title': full, 'snippet': full + '位于宝山区，是一所学校。', 'url': 'https://jcjyjt.shu.edu.cn/school'}
        search = AsyncMock(return_value=[row])
        with patch('app.services.research_digest.ask_json',
                   new=AsyncMock(return_value={'candidates': [full]})) as model:
            self.assertEqual(await resolve_school_name('示宝外', search, '上海 宝山 四年级 数学'), full)
        model.assert_awaited_once()
        self.assertTrue(search.await_args.args[0].startswith('"' + full + '"'))
        self.assertNotIn('示宝外', search.await_args.args[0])
        with patch('app.services.research_digest.ask_json',
                   new=AsyncMock(return_value={'candidates': [full]})):
            self.assertEqual(await resolve_school_name('示宝外', AsyncMock(return_value=[
                {**row, 'url': 'https://advert.example.com/a'}])), '')

    async def test_official_page_corrects_imperfect_model_name(self):
        formal = '上海示范大学附属宝山外国语学校'
        guessed = '上海市宝山区示宝外国语小学'
        row = {'title': '首页 - ' + formal, 'snippet': formal + '是一所学校。',
               'url': 'https://school.bsedu.org.cn/Sdbw/'}
        search = AsyncMock(return_value=[row])
        with patch('app.services.research_digest.ask_json',
                   new=AsyncMock(return_value={'candidates': [guessed]})):
            self.assertEqual(await resolve_school_name('示宝外', search), formal)
        self.assertTrue(search.await_args.args[0].startswith('"' + guessed + '"'))

    async def test_existing_but_unrelated_school_is_not_accepted(self):
        search = AsyncMock(return_value=[{
            'title': '上海市宝山区实验小学', 'snippet': '上海市宝山区实验小学学校简介。',
            'url': 'https://edu.example.gov.cn/school'}])
        with patch('app.services.research_digest.ask_json',
                   new=AsyncMock(return_value={'candidates': ['上海市宝山区实验小学']})):
            self.assertEqual(await resolve_school_name('示宝外', search), '')
        self.assertTrue(any(call.args[0].startswith('\"上海市宝山区实验小学\"')
                            for call in search.await_args_list))

    async def test_model_failure_searches_raw_hint_in_public_sources(self):
        formal = '上海市示宝外国语学校'
        row = {'title': formal + ' - 学校简介', 'snippet': formal + '由教育局登记，是一所学校。',
               'url': 'https://edu.example.gov.cn/schools/1'}
        async def search(query, _count):
            return [row] if 'site:gov.cn' in query else []
        with patch('app.services.research_digest.ask_json', new=AsyncMock(side_effect=TimeoutError())):
            self.assertEqual(await resolve_school_name('示宝外', search), formal)

    async def test_baidu_or_social_name_lead_is_not_treated_as_verified_school(self):
        formal = '上海市示宝外国语学校'
        row = {'title': formal + ' - 学校简介', 'snippet': formal + '是一所学校。',
               'url': 'https://baike.baidu.com/item/example'}
        with patch('app.services.research_digest.ask_json', new=AsyncMock(return_value={'candidates': []})):
            self.assertEqual(await resolve_school_name('示宝外', AsyncMock(return_value=[row])), '')

    async def test_unverified_school_still_returns_cited_search_leads(self):
        row = {'title': '教育局学校信息公开', 'snippet': '示宝外学校招生信息，正式校名待核实。',
               'url': 'https://edu.example.gov.cn/list'}
        with patch('app.services.research_digest.ask_json', new=AsyncMock(return_value={'candidates': []})), \
             patch('app.services.sales_material.search_via_mcp', new=AsyncMock(return_value=[row])), \
             patch('app.services.sales_material.summarize', new=AsyncMock(return_value=[])):
            result = await research('示宝外', '数学课', '数学', '9年级', admissions=True)
        self.assertTrue(any(source['topic'] == '待核实学校线索' for source in result['sources']))
        self.assertTrue(any(insight['title'] == '待核实学校线索' for insight in result['insights']))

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

    async def test_unresolved_nickname_is_only_used_for_labelled_discovery(self):
        search = AsyncMock(return_value=[])
        with patch('app.services.sales_material.resolve_school_name', new=AsyncMock(return_value='')), \
             patch('app.services.sales_material.search_via_mcp', new=search), \
             patch('app.services.sales_material.summarize', new=AsyncMock(return_value=[])):
            result = await research('', '数学课', '数学', '四年级', 'full',
                                    school='示宝外', admissions=True)
        queries = '\n'.join(call.args[0] for call in search.await_args_list)
        self.assertEqual(sum('示宝外' in call.args[0] for call in search.await_args_list), 3)
        self.assertIn('"示宝外" 学校 教育局 学校名录', queries)
        self.assertIn('site:mp.weixin.qq.com', queries)
        self.assertIn('site:baike.baidu.com', queries)
        self.assertTrue(any('学校简称未能核实' in gap for gap in result['gaps']))

    async def test_research_prioritizes_school_namesakes_and_does_not_search_the_parent_name(self):
        rows = [{'title': '上中科技公司简介', 'snippet': '上中科技主营业务为学校软件。', 'url': 'https://company.example.com/a'},
                {'title': '上海市上海中学学校简介', 'snippet': '上海市上海中学办学历史悠久，开展高二数学教学。', 'url': 'https://www.shs.cn/about'}]
        async def roles(org, product, needs, target):
            return dict(customer=org, seller='', product=product, need=needs, target=target)
        search = AsyncMock(return_value=rows)
        with patch('app.services.sales_material.identify_roles', side_effect=roles), \
             patch('app.services.research_digest.ask_json', new=AsyncMock(return_value={'candidates': ['上海市上海中学'], 'items': []})), \
             patch('app.services.sales_material.search_via_mcp', new=search), \
             patch('app.services.sales_material.summarize', new=AsyncMock(return_value=[])):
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
