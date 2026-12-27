import asyncio
import io
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from pypdf import PdfReader

from app.services.education_research import TOPICS, plan_education, select_sources, summarize_sections
from app.services.follow_up_archive_pdf import render_follow_up_archive_pdf
from app.services.preparation import PreparationProfile, collect_information
from app.services.sales_material import MaterialRequest, background_matches, render_material, research

SCHOOL = '上海市宝山区美兰湖中学'
YEAR = datetime.now(timezone.utc).year


def row(title, path, host='edu.example.gov.cn', year=YEAR):
    detail = '，考查阅读理解' if '考情' in title else '，考查听力' if '统考' in title else ''
    return dict(title=title, snippet=f'{year}年{title}{detail}，详见原文。',
                url=f'https://{host}/{path}', date=f'{year}-01-01')


SUMMARIES = {
    '学生考勤制度': '学生因病请假需要向班主任提交申请。',
    '学校基本信息': '该校为公办学校，设有初中学段。',
    '学校考情': '初二英语期中考试侧重阅读理解。',
    '历年升学情况': f'{YEAR}年毕业去向包括本区高中。',
    '特色班级': '学校开设以科学探究为主的特色课程。',
    '区域考试情况': '宝山区初二英语期末统考包含听力。',
    '招生政策': '初中招生对象为对口小学毕业生。',
    '学科教学特点': '初二英语教学依托教材开展分组阅读。',
    '历年考试试卷': '初二英语期末试卷包含阅读理解题。',
}


def model_response(_instruction, data, **_kwargs):
    if 'school_hint' in data:
        return {'candidates': [SCHOOL]}
    return {'items': [dict(topic=g['topic'], summary=SUMMARIES[g['topic']],
                           source_ids=[r['id'] for r in g['evidence']]) for g in data['groups']]}


def pdf_text(background):
    body = MaterialRequest(training_mode='follow_up', profile={}, background=background)
    return ''.join(p.extract_text() for p in PdfReader(io.BytesIO(render_material(body))).pages)


class EducationResearchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        patcher = patch('app.services.research_digest.ask_json', new=AsyncMock(side_effect=model_response))
        self.model = patcher.start()
        self.addCleanup(patcher.stop)

    async def run_search(self, provider, **kwargs):
        previews = []
        with patch('app.services.sales_material.search_via_mcp', new=AsyncMock(side_effect=provider)) as search, \
                patch('app.services.sales_material.summarize', new=AsyncMock(return_value=[])):
            result = await research(admissions=True, on_sources=previews.append, **kwargs)
        MaterialRequest(profile={}, background=result)
        self.assertEqual([s['title'] for s in result['education_sections']], list(TOPICS))
        if previews:
            self.assertTrue(any(s['status'] == 'pending' for s in previews[0]['education_sections']))
        return result, [call.args[0] for call in search.await_args_list]

    def test_only_student_attendance_rules_from_authoritative_school_sources(self):
        plans, _ = plan_education(SCHOOL, '', '初二', '', '')
        plan = next(p for p in plans if p.title == '学生考勤制度')
        for content in ('教师考勤要求班主任必须每日登记迟到情况。', '考生须知要求学生迟到必须登记。',
                        '学生请假信息必须同步至食堂备餐。', '今天三名学生请假，出勤率是几？',
                        '学生请假情况。学校必须加强教学。'):
            hit = dict(row(SCHOOL, 'rule'), snippet=content)
            self.assertFalse(select_sources(plan, [hit]), content)
        hit = dict(row(SCHOOL, 'rule'), snippet='学生请假必须经班主任批准。')
        self.assertTrue(select_sources(plan, [hit]))
        self.assertFalse(select_sources(plan, [dict(hit, url='https://example.com/news')]))

    async def test_retry_profile_and_omit_trailing_missing_claim(self):
        plans, _ = plan_education(SCHOOL, '', '初二', '', '')
        entry = dict(row('宝山区教育局学校名录', 'registry'), snippet=f'学校名录：{SCHOOL}，办学层次：初级中学。')
        profile = select_sources(plans[0], [entry])
        exam = select_sources(plans[1], [dict(row(SCHOOL, 'ex'), snippet='本学期考试时间安排在第八周，期中考试按年级组织。')])
        self.model.side_effect = [
            {'items': [dict(topic='学校考情', source_ids=[1], summary='该校在第八周组织期中考试。现有证据未明确其他事项。')]},
            {'summary': '宝山区教育局将该校列为初级中学。'}]
        sections = await summarize_sections(plans[:2], [profile, exam])
        self.assertTrue(sections[0]['synthesized'])
        self.assertEqual(sections[1]['source']['summary'], '该校在第八周组织期中考试。')

    def test_school_directory_preserves_campus_and_year(self):
        school = '华东师范大学第二附属中学宝山校区'
        plan = plan_education(school, '', '高一', '', '')[0][0]
        entry = dict(row('学校名录', 'registry'), snippet=f'上海市宝山区教育局学校名录（2024） 学校名称：{school} 办学层次：高级中学')
        source = select_sources(plan, [entry])
        self.assertIn('2024', source[0][1])
        self.assertIn(school, source[0][1])

    def test_schedule_stops_at_next_school_even_on_short_pages(self):
        plans, _ = plan_education(SCHOOL, '', '初二', '', '')
        plan = next(p for p in plans if p.title == '学校考情')
        snippet = '上海市月浦中学\n期中考试第七周\n' + SCHOOL + '\n期中考试第八周\n宝教院附中\n期末考试6月22日'
        result = select_sources(plan, [dict(row('多校时间汇总', 'times'), snippet=snippet)])
        self.assertEqual(len(result), 1)
        self.assertIn('第八周', result[0][1])
        self.assertNotRegex(result[0][1], '第七周|6月22日')
        self.assertFalse(select_sources(plan, [dict(row('时间汇总', 'times'),
            snippet=snippet.replace('期中考试第八周', '考试计划见图'))]))

    async def test_school_source_is_evidence_only_and_attendance_keeps_scope(self):
        from app.services.school_context import school_evidence, local_school_name, clean_school_hint, school_needs_confirmation
        self.assertTrue(school_needs_confirmation('月浦', '上海市月浦中学', '初二'))
        self.assertFalse(school_needs_confirmation('宝山实验分校', '上海市宝山实验学校分校', '初二'))
        self.assertEqual(local_school_name('市西', '六年级'), '上海市市西初级中学')
        self.assertEqual(local_school_name('市西', '高一'), '上海市市西中学')
        self.assertEqual(local_school_name('宝华耀', '初二'), '上海民办华曜宝山实验学校')
        self.assertEqual(local_school_name('宝山实验分校', '初二'), '上海市宝山实验学校分校')
        self.assertEqual(local_school_name('华耀', '高一'), '上海市宝山华曜高级中学')
        self.assertEqual(local_school_name('宝实验', '初二'), '上海市宝山实验学校')
        self.assertEqual(local_school_name('罗店高中', '高二'), '上海师范大学附属宝山罗店中学')
        self.assertFalse(clean_school_hint('录音有问'))
        self.assertFalse(clean_school_hint('不是杨泰'))
        self.assertEqual(clean_school_hint('录音问了杨泰'), '杨泰')
        school = '上海大学附属中学'
        plans, _ = plan_education(school, '', '高一', '', '')
        plan = next(p for p in plans if p.title == '学生考勤制度')
        sources = select_sources(plan, school_evidence(school, plan.title))
        self.assertTrue(sources)
        self.assertFalse((await summarize_sections([plan], [sources]))[0]['source'])
        self.model.side_effect = None
        self.model.return_value = {'items': [dict(topic=plan.title, summary='2017年规定，学生因病无法出操，需向班主任申请并提交请假证明。', source_ids=[0])]}
        self.assertTrue((await summarize_sections([plan], [sources]))[0]['synthesized'])

    async def test_all_directions_survive_digest_limit_and_pdf(self):
        def provider(query, size):
            for i, (term, text) in enumerate([
                    ('师资', '学校简介和办学特色'), ('命题难度', '初二英语期中考情'),
                    ('升学率', '中考毕业去向'), ('实验班', '初中特色课程'),
                    ('统考', '宝山区八年级英语期末统考'), ('招生简章', '初中招生政策'),
                    ('教材版本', '初二英语教材版本'), ('题型分析', '初二英语期末试卷'),
                    ('请假手续', '学生请假必须经班主任批准')]):
                if term in query:
                    return [row(('' if i == 4 else SCHOOL) + text, i)]
            return []

        result, queries = await self.run_search(provider, school='美兰湖中学', target='8', needs='英语',
                                                 school_context='王先生 13900000001 英语75分')
        self.assertEqual(self.model.await_count, 2)
        self.assertEqual(self.model.await_args_list[0].args[1]['school_hint'], '美兰湖中学')
        self.assertNotRegex(str(self.model.await_args_list), r'王先生|13900000001|75分')
        self.assertEqual(result['organization'], SCHOOL)
        self.assertNotRegex(' '.join(queries), r'王先生|13900000001|75分')
        self.assertEqual([s['title'] for s in result['education_sections'] if not s['source']], [])
        self.assertIn('宝山区 八年级 英语', ' '.join(queries))
        pdf = render_material(MaterialRequest(profile={}, background=result))
        reader = PdfReader(io.BytesIO(pdf))
        text = ''.join(p.extract_text() for p in reader.pages)
        for topic in TOPICS:
            self.assertIn(topic, text)
            self.assertIn(SUMMARIES[topic], text.replace('\n', ''))
        self.assertNotIn('详见原文', text)
        links = [str(a.get_object().get('/A', {}).get('/URI', '')) for p in reader.pages for a in p.get('/Annots', [])]
        self.assertTrue(all(s['source']['url'] in links for s in result['education_sections']))

    async def test_wrong_grades_subjects_schools_and_unverified_figures(self):
        def provider(query, size):
            if '实验班' in query:
                raise TimeoutError()
            if '期末试卷' in query:
                return [row('宝山区初二英语期末试卷', 'district')]
            return [
                row(SCHOOL + '初三英语期中考情', 'grade'),
                row(SCHOOL + '初二数学期中考情', 'subject'),
                row('上海市吴淞中学初二英语期中考情', 'another'),
                row(SCHOOL + '初二英语期中考情', 'old', year=YEAR-5),
                row(SCHOOL + '升学率99%', 'ad', 'fake.example.com'),
                row('北京市初二英语期末统考', 'city'),
            ]

        result, _ = await self.run_search(provider, school=SCHOOL, target='初二', needs='英语')
        sections = {s['title']: s for s in result['education_sections']}
        self.assertEqual(sections['学校考情']['status'], 'empty')
        self.assertEqual(sections['特色班级']['status'], 'failed')
        self.assertEqual(sections['历年升学情况']['status'], 'empty')
        self.assertEqual(sections['历年考试试卷']['scope'], '宝山区（区域参考）')
        self.assertNotIn('99%', str(result))

    async def test_area_and_default_are_not_student_school(self):
        for place in ('美兰湖', '淞滨路820号', '杨行镇招商花园城', ''):
            result, queries = await self.run_search(lambda *_: [], school_context=place, target='初二', needs='英语')
            self.assertIn(place or '默认参考', result['education_scope'])
            self.assertEqual(result['organization'], '')
            self.assertTrue(any('宝山区' in q and place in q and '学校名录' in q for q in queries))
            self.assertTrue(all(s['scope'] == '宝山区' for s in result['education_sections']))

    async def test_location_in_description_survives_offline_extraction(self):
        with patch('app.services.preparation.get_minimax_service', side_effect=RuntimeError('offline')):
            data = await collect_information(PreparationProfile(), '家住美兰湖附近，孩子初二，想学英语', 'full')
        self.assertIn('美兰湖', data['profile']['extras'] + data['profile']['needs'])
        self.assertFalse(data['profile']['school'])

    async def test_price_mode_retains_prices_and_education_search(self):
        result, queries = await self.run_search(lambda *_: [], school='淞滨路附近', target='小学三年级',
            needs='数学', product='数学课', training_mode='price_objection', price_brand_a='机构甲')
        self.assertIn('机构甲', ' '.join(queries))
        self.assertIn('小升初', ' '.join(queries))
        self.assertNotIn('高考', ' '.join(queries))
        self.assertEqual(result['price_comparison']['entries'][0]['brand'], '机构甲')

    async def test_fast_evidence_is_published_before_slow_search_finishes(self):
        release, arrived = asyncio.Event(), asyncio.Event()
        previews = []
        async def provider(query, _count):
            if '升学率' in query:
                await release.wait()
                raise TimeoutError()
            if '师资' in query:
                return [row(SCHOOL + '学校简介和办学特色', 'profile')]
            return []
        def preview(data):
            previews.append(data)
            if data['education_sections'][0]['source']:
                arrived.set()
        with patch('app.services.sales_material.search_via_mcp', new=provider), patch(
                'app.services.sales_material.summarize', new=AsyncMock(return_value=[])):
            task = asyncio.create_task(research(school=SCHOOL, target='8', needs='英语',
                                               admissions=True, on_sources=preview))
            try:
                await asyncio.wait_for(arrived.wait(), 2)
                self.assertFalse(task.done())
                partial = previews[-1]
                self.assertTrue(any(s['status'] == 'pending' for s in partial['education_sections']))
                pdf = render_material(MaterialRequest(profile={}, background=partial))
                text = ''.join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)
                self.assertEqual(partial['education_sections'][0]['source']['summary'], '')
                self.assertNotIn('仍在检索', text)
                self.assertNotIn('学校与区域考情', text)
                self.assertNotIn('详见原文', text)
            finally:
                release.set()
                result = await task
        self.assertFalse(any(s['status'] == 'pending' for s in result['education_sections']))
        self.assertEqual(result['education_sections'][2]['status'], 'failed')

    async def test_teaching_synthesis_skips_streets_and_cites_both_pages(self):
        def provider(query, _size):
            if '教材版本' not in query:
                return []
            title = SCHOOL + '初二英语教学'
            return [
                dict(row(title, 'map'), snippet='上海宝山区同济路、宝杨路、双庆路、海江二路。教学资源导航'),
                dict(row(title, 'reading'), snippet='教学依托英语教材组织任务。每周安排阅读练习。'),
                dict(row(title, 'discussion'), snippet='英语课堂中，学生按小组阅读并交流。'),
            ]
        result, _ = await self.run_search(provider, school=SCHOOL, target='8', needs='英语',
                                          training_mode='follow_up')
        groups = self.model.await_args.args[1]['groups']
        teaching = next(g for g in groups if g['topic'] == '学科教学特点')
        self.assertEqual(len(teaching['evidence']), 2)
        self.assertNotIn('同济路', str(groups))
        section = result['education_sections'][6]
        self.assertEqual(section['source']['summary'], SUMMARIES['学科教学特点'])
        self.assertTrue(section['references'][0]['url'].endswith('/discussion'))
        pdf = render_material(MaterialRequest(training_mode='follow_up', profile={}, background=result))
        reader = PdfReader(io.BytesIO(pdf))
        text = ''.join(p.extract_text() for p in reader.pages)
        links = [str(a.get_object().get('/A', {}).get('/URI', '')) for p in reader.pages for a in p.get('/Annots', [])]
        self.assertTrue(any(link.endswith('/discussion') for link in links))
        self.assertTrue(any(link.endswith('/reading') for link in links))
        self.assertNotRegex(text, '同济路|学校考情|暂无|日期未提供|检索未完成|详见原文')

    def test_archive_uses_only_finished_model_summaries(self):
        raw = dict(title='英语教学', summary='网页首段内容', url='https://example.org/school')
        topic = dict(title='学科教学特点', scope=SCHOOL, status='found', source=raw)
        background = dict(digest_version=1, sources=[raw], overview=raw, education_sections=[topic])

        def archive_text():
            pdf = render_follow_up_archive_pdf({'subject': '英语'}, [], [{'background': background}])
            return ''.join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)

        self.assertNotIn('资料搜索与参考来源', archive_text())
        self.assertNotIn('网页首段内容', pdf_text(background))
        topic.update(synthesized=True, source=dict(raw, summary='英语教学强调分组阅读。学生还需讨论文本。'))
        text = archive_text()
        self.assertIn('分组阅读', text)
        self.assertIn('讨论文本', text)
        self.assertNotIn('网页首段内容', text)

    def test_paper_catalog_is_not_an_exam_analysis(self):
        plans, _ = plan_education(SCHOOL, '', '初二', '英语', '')
        regional, paper = plans[4], plans[9]
        listing = row('宝山区八年级英语期末试卷（含答案、听力原文，无音频）', 'paper')
        self.assertEqual(select_sources(regional, [listing]), [])
        self.assertTrue(select_sources(paper, [listing]))

    def test_no_topic_in_body(self):
        plans, _ = plan_education(SCHOOL, '', '初二', '英语', '')
        irrelevant = dict(row(SCHOOL + '初二英语教学', 'misc'), snippet='学校开展校园环境整治工作。')
        self.assertEqual(select_sources(plans[6], [irrelevant]), [])

    async def test_does_not_publish_unrelated_or_copied_model_output(self):
        plans, _ = plan_education(SCHOOL, '', '初二', '英语', '')
        plans = [plans[1], plans[6]]
        text = '英语教学以单元主题为主线，引导学生分组阅读课文并讨论。'
        rows = [[row(SCHOOL + '初二英语期中考情', 'exam')],
                [dict(row(SCHOOL + '初二英语教学', 'class'), snippet=text)]]
        candidates = [select_sources(plan, hits) for plan, hits in zip(plans, rows)]
        self.model.side_effect = None
        for summary, ids in [(text, [1]), ('学校周边有同济路、宝杨路、双庆路等多条道路。', [1]),
                             ('该校英语教学暂无可靠公开数据。', [1]),
                             ('初二英语教学要求每周完成20篇阅读。', [1]),
                             (SUMMARIES['学科教学特点'], [0]), (SUMMARIES['学科教学特点'], [0, 1]),
                             (SUMMARIES['学科教学特点'], [999]), ('初三英语教学重视分组阅读训练。', [1])]:
            with self.subTest(summary=summary, ids=ids):
                self.model.return_value = {'items': [dict(topic='学科教学特点', summary=summary, source_ids=ids)]}
                sections = await summarize_sections(plans, candidates)
                self.assertFalse(any(s['source'] for s in sections))

    async def test_timeout_never_exports_search_snippets_or_placeholder_chapter(self):
        self.model.side_effect = TimeoutError()
        result, _ = await self.run_search(lambda *_: [row(SCHOOL + '初二英语教材版本', 'book')],
                                          school=SCHOOL, target='初二', needs='英语', training_mode='follow_up')
        self.assertEqual(result['education_sections'][6]['status'], 'failed')
        self.assertFalse(any(s['source'] for s in result['education_sections']))
        self.assertNotRegex(pdf_text(result), '公开检索资料|学校与区域考情|暂无|未完成|详见原文|资料暂不可用')

    async def test_complete_school_name_uses_model_short_form_and_authority_even_with_directory_pages(self):
        full = '上海市宝山区杨泰实验中学'
        def model(prompt, data, **kwargs):
            if 'school_hint' in data:
                return dict(candidates=['上海市宝山区杨泰实验小学'], aliases=['杨泰实验中学', '错误学校'])
            return {'items': [dict(topic=g['topic'], source_ids=[g['evidence'][0]['id']],
                                   summary={'学校基本信息': '宝山区教育局将该校列为初级中学。',
                                            '学校考情': '该校七年级数学期末考查几何应用题。'}.get(g['topic'], ''))
                              for g in data['groups']]}
        self.model.side_effect = model
        def search(query, count):
            if '师资' in query:
                return [dict(row(full, 'seo', 'example.org'), snippet='学校介绍 办学条件。学校地址：同济路、宝杨路、双庆路。')]
            if '"杨泰实验中学"' in query and '七年级' in query:
                return [dict(row('杨泰实验中学七年级数学期末', 'exam'), snippet='本次期末数学重点考查几何应用题。')]
            return []
        result, queries = await self.run_search(search, school=full, target='7', needs='数学', training_mode='follow_up')
        self.assertEqual(self.model.await_args_list[0].args[1]['school_hint'], full)
        self.assertNotRegex(' '.join(queries), '错误学校|杨泰实验小学')
        self.assertEqual(result['organization'], full)
        profile, exam = result['education_sections'][:2]
        self.assertIn('xxgk.shbsq.gov.cn', profile['source']['url'])
        self.assertEqual(exam['scope'], full)
        self.assertIn('几何应用题', pdf_text(result))
        self.assertNotIn('同济路', str(self.model.await_args))

    async def test_school_schedule_keeps_scope_when_subject_is_missing(self):
        def search(query, count):
            if '日程' in query:
                return [dict(row(SCHOOL + '期末考试安排', 'calendar'), snippet='全校期末考试时间为6月18日。')]
            return []
        def model(prompt, data, **kwargs):
            if 'school_hint' in data:
                return dict(candidates=[SCHOOL])
            group = next(g for g in data['groups'] if g['topic'] == '学校考情')
            return dict(items=[dict(topic='学校考情', summary='该校期末考试安排在6月18日举行。',
                                    source_ids=[group['evidence'][0]['id']])])
        self.model.side_effect = model
        result, _ = await self.run_search(search, school=SCHOOL, target='8', needs='数学')
        self.assertEqual(result['education_sections'][1]['scope'], SCHOOL + '（校级安排）')

    async def test_follow_up_school_only_in_notes_starts_all_directions_without_customer_data(self):
        from app.api.v1.practice import _prepare_background_result
        from app.services.preparation import BackgroundRequest
        history = '李女士 13900000001，孩子就读于杨泰实验中学，数学75分'
        req = BackgroundRequest(public_only=True, training_mode='follow_up', context=history)
        with patch('app.services.sales_material.search_via_mcp', new=AsyncMock(return_value=[])) as search, \
             patch('app.services.sales_material.summarize', new=AsyncMock(return_value=[])):
            result = await _prepare_background_result(req)
        self.assertTrue(background_matches(MaterialRequest(profile={'history_summary': history},
                                                         training_mode='follow_up', background=result)))
        self.assertEqual(result['organization'], '上海市宝山区杨泰实验中学')
        self.assertEqual(len(result['education_sections']), 9)
        queries = ' '.join(call.args[0] for call in search.await_args_list)
        self.assertIn('命题难度', queries)
        self.assertIn('教材版本', queries)
        self.assertNotRegex(queries + str(self.model.await_args_list), r'李女士|13900000001|75分')

    async def test_unverified_followup_name_is_still_searched_across_topics(self):
        with patch('app.services.sales_material.resolve_school_name', new=AsyncMock(return_value='')):
            result, queries = await self.run_search(lambda *_: [], school='示宝外', training_mode='follow_up')
        targeted = ' '.join(q for q in queries if '示宝外' in q)
        for term in ['师资', '命题难度', '升学率', '实验班', '招生简章', '教材版本', '题型分析']:
            self.assertIn(term, targeted)
        self.assertIn('待核实', result['education_scope'])

    def test_other_school_does_not_inherit_service_district(self):
        plans, _ = plan_education('上海市松江二中', '家住美兰湖', '高二', '数学', '')
        self.assertTrue(any('松江区' in p.query and '统考' in p.query for p in plans))
        self.assertFalse(any('宝山区' in p.query for p in plans))

