"""Verify workbook completeness, safe resync and archive table scopes."""
import io
import unittest
from unittest.mock import AsyncMock, patch

from openpyxl import Workbook
from app.models.customer_table import CustomerTable, CustomerTableRow
from app.services.customer_tables import CustomerTableError, analyze_tables, parse_uploaded_tables
import test_customer_tables as table_test_support


def workbook_bytes(sheets):
    book = Workbook()
    book.remove(book.active)
    for name, rows in sheets:
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    output = io.BytesIO()
    book.save(output)
    book.close()
    return output.getvalue()


class WorkbookParserTests(unittest.IsolatedAsyncioTestCase):
    async def test_keeps_all_sheets_late_rows_far_columns_and_uncached_formulas(self):
        book = Workbook()
        first = book.active
        first.title = '客户明细'
        first.append(['客户姓名', '电话', '需求'])
        first.append(['客户甲', '13812345678', '保留全部原文'])
        first.row_dimensions[2].hidden = True
        first.cell(1, 90, '扩展信息')
        first.cell(2, 90, '远端列也要保留')
        first.cell(6005, 1, '空白行之后的客户')
        first.cell(6005, 2, '=100+23')
        second = book.create_sheet('其他工作表')
        second.append(['填写日期','员工姓名','客户姓名','电话','年级','学校','客户等级','客户需求'])
        second.append(['11/1','销售员','客户乙','13912345678','八','学校','A','咨询'])
        book.create_sheet('空白工作表')
        output = io.BytesIO()
        book.save(output)
        book.close()
        tables = await analyze_tables('通用.xlsx', output.getvalue(), use_ai=False)
        self.assertEqual([table['source_sheet'] for table in tables], ['客户明细','其他工作表'])
        self.assertEqual(len(tables[0]['rows']), 2)
        key = next(column['key'] for column in tables[0]['columns'] if column['source_header'] == '扩展信息')
        self.assertEqual(tables[0]['rows'][0]['cells'][key], '远端列也要保留')
        self.assertIn('=100+23', tables[0]['rows'][1]['cells'].values())
        self.assertEqual(tables[0]['rows'][1]['original_cells']['__source_row__'], '6005')

    def test_vertical_merges_and_single_column_headers(self):
        book = Workbook()
        sheet = book.active
        sheet.append(['日期','客户姓名'])
        sheet.append(['11月1日','甲'])
        sheet.append([None,'乙'])
        sheet.merge_cells('A2:A3')
        output = io.BytesIO()
        book.save(output)
        book.close()
        parsed = parse_uploaded_tables('merged.xlsx', output.getvalue())[0]
        self.assertEqual([row[0] for row in parsed.data_rows], ['11月1日','11月1日'])
        single = parse_uploaded_tables('single.xlsx', workbook_bytes([('单列',[['客户姓名'],['甲'],['乙']])]))[0]
        self.assertEqual(single.headers, ['客户姓名'])
        self.assertEqual(len(single.data_rows), 2)

    def test_over_limit_workbook_is_rejected_instead_of_truncated(self):
        contents = workbook_bytes([('有效表',[['客户姓名'],['甲']]),('超限表',[['客户姓名'],['甲'],['乙'],['丙']])])
        with patch('app.services.customer_tables.MAX_DATA_ROWS', 2):
            with self.assertRaisesRegex(CustomerTableError, '未截断保存'):
                parse_uploaded_tables('limits.xlsx', contents)


class WorkbookImportApiTests(unittest.TestCase):
    setUp = table_test_support.CustomerTableApiTests.setUp
    tearDown = table_test_support.CustomerTableApiTests.tearDown
    headers = table_test_support.CustomerTableApiTests.headers

    def upload(self, filename, contents, user_id=None):
        with patch('app.services.customer_tables._refine_with_llm', new=AsyncMock(side_effect=lambda columns, *_: columns)):
            return self.client.post('/api/v1/customer-tables/import', headers=self.headers(user_id or self.user_id),
                                    files={'file':(filename, contents, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})

    def test_follow_up_from_student_sheet_preserves_selected_row(self):
        rows = [
            ["学生姓名", "联系方式", "学生年级", "分配日期", "TMK", "客户等级", "沟通内容", "分配顾问", "就读学校", "回访记录", "当前进度"],
            ["小禾", "13800138000", "八年级", "12月17日", "员工甲", "NF", "家长有顾虑", "员工乙", "示例中学", "周末再谈", "待确认"],
            ["小禾", "13900139000", "七年级", "12月18日", "员工丙", "B", "只问了课时", "员工丁", "", "等待回复", ""],
        ]
        imported = self.upload("sample.xlsx", workbook_bytes([("Sheet1", rows)]))
        self.assertEqual(imported.status_code, 201, imported.text)
        table = imported.json()

        def url(i):
            return f"/api/v1/customer-tables/{table['id']}/rows/{table['rows'][i]['id']}/practice-profile"

        for i in (1, 0):
            response = self.client.get(url(i), headers=self.headers(self.user_id))
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            profile = data["profile"]
            self.assertEqual(profile["customer_name"], "小禾家长")
            self.assertEqual(profile["student_name"], "小禾")
            self.assertEqual(profile["grade"], rows[i + 1][2])
            self.assertEqual(profile["school"], rows[i + 1][8])
            self.assertEqual(profile["current_progress"], rows[i + 1][10])
            self.assertEqual(profile["history_summary"], "；".join([rows[i + 1][6], rows[i + 1][9]]))
            self.assertNotIn(rows[i + 1][1], str(data))
            self.assertNotIn("员工", str(profile))
            self.assertEqual(data["contact_hint"], "尾号 " + rows[i + 1][1][-4:])
            self.assertFalse(profile["product"] or profile["goal"])
        self.assertEqual(self.client.get(url(0), headers=self.headers(self.other_id)).status_code, 404)

    def test_resync_keeps_edits_ids_duplicates_and_does_not_repeat_records(self):
        rows = [['客户姓名','客户电话','需求'],['客户甲','13812345678','原需求'],
                ['重复客户','13912345678','咨询'],['重复客户','13912345678','咨询']]
        first = self.upload('workbook.xlsx', workbook_bytes([('客户表', rows)]))
        self.assertEqual(first.status_code, 201, first.text)
        detail = first.json()
        table_id = detail['id']
        row_ids = [row['id'] for row in detail['rows']]
        name_key = next(column['key'] for column in detail['columns'] if column['source_header'] == '客户姓名')
        need_key = next(column['key'] for column in detail['columns'] if column['source_header'] == '需求')
        response = self.client.patch(f'/api/v1/customer-tables/{table_id}/rows/{row_ids[0]}',
                                    headers=self.headers(self.user_id),json={'cells':{name_key:'手动修改的称呼', need_key:''}})
        self.assertEqual(response.status_code,200,response.text)
        expanded = [rows[0]+['备注'], *[row+['补充信息'] for row in rows[1:]], ['新增客户','13712345678','新增需求','完整导入']]
        contents = workbook_bytes([('客户表',expanded),('第二张表',[['客户姓名'],['其他客户']])])
        response = self.upload('workbook.xlsx', contents)
        self.assertEqual(response.status_code,201,response.text)
        result = response.json()
        self.assertEqual(result['id'],table_id)
        self.assertEqual(result['row_count'],4)
        self.assertEqual(result['synced_tables'],1)
        self.assertEqual(len(result['imported_tables']),2)
        self.assertEqual(result['added_rows'],2)
        self.assertEqual([row['id'] for row in result['rows'][:3]],row_ids)
        self.assertEqual(result['rows'][0]['cells'][name_key],'手动修改的称呼')
        self.assertEqual(result['rows'][0]['cells'][need_key],'')
        remark = next(column['key'] for column in result['columns'] if column['source_header'] == '备注')
        self.assertEqual(result['rows'][0]['cells'][remark],'补充信息')
        again = self.upload('workbook.xlsx',contents)
        self.assertEqual(again.status_code,201,again.text)
        self.assertEqual(again.json()['added_rows'],0)
        self.assertEqual(again.json()['row_count'],4)
        with self.sessions() as db:
            self.assertTrue(all(db.get(CustomerTableRow, row_id).table_id == table_id for row_id in row_ids))
            self.assertEqual(db.query(CustomerTable).filter_by(user_id=self.user_id).count(),2)

    def test_rejects_entire_bad_workbook_and_never_syncs_another_users_table(self):
        invalid = workbook_bytes([('正常',[['客户姓名'],['甲']]),('超限',[['客户姓名'],['甲'],['乙'],['丙']])])
        with patch('app.services.customer_tables.MAX_DATA_ROWS',2):
            response = self.upload('limits.xlsx',invalid)
        self.assertEqual(response.status_code,422,response.text)
        with self.sessions() as db:
            self.assertEqual(db.query(CustomerTable).count(),0)
        contents = workbook_bytes([('客户表',[['客户姓名'],['甲']])])
        first = self.upload('same.xlsx',contents,self.other_id).json()
        second = self.upload('same.xlsx',contents).json()
        self.assertNotEqual(first['id'],second['id'])
        self.assertEqual(second['synced_tables'],0)

    def test_archive_table_scope_limits_totals_grades_search_and_permissions(self):
        result = self.upload('two.xlsx',workbook_bytes([
            ('客户甲表',[['客户姓名','客户等级','薄弱学科'],['同名客户','A','数学'],['另一个客户','A','物理']]),
            ('客户乙表',[['客户姓名','客户等级','薄弱学科'],['同名客户','B','英语']]),
        ])).json()
        a, b = [table['id'] for table in result['imported_tables']]
        foreign = self.upload('other.xlsx',workbook_bytes([('其他用户',[['客户姓名'],['不能泄露']])]),self.other_id).json()['id']
        scoped = self.client.get('/api/v1/customer-tables/follow-up-archives',
                                 params={'table_id':a,'page_size':1},headers=self.headers(self.user_id))
        self.assertEqual(scoped.status_code,200,scoped.text)
        data = scoped.json()
        self.assertEqual(data['total'],2)
        self.assertEqual(data['available_grades'],['A'])
        self.assertEqual({table['id'] for table in data['available_tables']},{a,b})
        self.assertTrue(all(item['table_id']==a for item in data['items']))
        filtered = self.client.get('/api/v1/customer-tables/follow-up-archives',params={'table_id':b,'keyword':'同名客户','grade':'B'},headers=self.headers(self.user_id)).json()
        self.assertEqual(filtered['total'],1)
        self.assertEqual(filtered['items'][0]['subject'],'英语')
        forbidden = self.client.get('/api/v1/customer-tables/follow-up-archives',params={'table_id':foreign},headers=self.headers(self.user_id))
        self.assertEqual(forbidden.status_code,404)
