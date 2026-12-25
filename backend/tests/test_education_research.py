import asyncio
import io
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from pypdf import PdfReader

from app.services.education_research import TOPICS, plan_education
from app.services.preparation import PreparationProfile, collect_information
from app.services.sales_material import MaterialRequest, render_material, research

SCHOOL = '上海市宝山区美兰湖中学'
YEAR = datetime.now(timezone.utc).year


def row(title, path, host='edu.example.gov.cn', year=YEAR):
    return dict(title=title, snippet=f'{year}年{title}，详见原文。',
                url=f'https://{host}/{path}', date=f'{year}-01-01')


class EducationResearchTests(unittest.IsolatedAsyncioTestCase):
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

    async def test_all_directions_survive_digest_limit_and_pdf(self):
        def provider(query, size):
            for i, (term, text) in enumerate([
                    ('师资', '学校简介和办学特色'), ('命题难度', '初二英语期中考情'),
                    ('升学率', '中考毕业去向'), ('实验班', '初中特色课程'),
                    ('统考', '宝山区八年级英语期末统考'), ('招生简章', '初中招生政策'),
                    ('教材版本', '初二英语教材版本'), ('题型分析', '初二英语期末试卷')]):
                if term in query:
                    return [row(('' if i == 4 else SCHOOL) + text, i)]
            return []

        result, queries = await self.run_search(provider, school='美兰湖中学', target='8', needs='英语',
                                                 school_context='王先生 13900000001 英语75分')
        self.assertEqual(result['organization'], SCHOOL)
        self.assertNotRegex(' '.join(queries), r'王先生|13900000001|75分')
        self.assertEqual([s['title'] for s in result['education_sections'] if not s['source']], [])
        self.assertIn('宝山区 八年级 英语', ' '.join(queries))
        pdf = render_material(MaterialRequest(profile={}, background=result))
        reader = PdfReader(io.BytesIO(pdf))
        text = ''.join(p.extract_text() for p in reader.pages)
        for topic in TOPICS:
            self.assertIn(topic, text)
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
                self.assertIn('仍在检索', text)
            finally:
                release.set()
                result = await task
        self.assertFalse(any(s['status'] == 'pending' for s in result['education_sections']))
        self.assertEqual(result['education_sections'][2]['status'], 'failed')

    def test_other_school_does_not_inherit_service_district(self):
        plans, _ = plan_education('上海市松江二中', '家住美兰湖', '高二', '数学', '')
        self.assertTrue(any('松江区' in p.query and '统考' in p.query for p in plans))
        self.assertFalse(any('宝山区' in p.query for p in plans))

