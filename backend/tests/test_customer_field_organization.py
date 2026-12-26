"""Regression coverage for automatic, table-wide repeated-field repair."""
import copy
import unittest
import uuid
from unittest.mock import patch

import test_customer_tables as table_test_support
from test_customer_workbook_import import workbook_bytes
from app.models import CustomerTable, CustomerTableRow
from app.services.customer_tables import analyze_table, find_repeated_uncertain_field_candidates, infer_column_type


def column(key, label, semantic_type="text", confidence=0.9, source_header=None):
    return {"key": key, "label": label, "source_header": source_header or label,
            "semantic_type": semantic_type, "confidence": confidence}


def card(label, value, key="notes", reason="需要确认"):
    return {"column_key": key, "label": label, "value": value, "reason": reason, "reviewed": False}


class RepeatedFieldRecognitionTests(unittest.IsolatedAsyncioTestCase):
    async def test_month_precision_and_excel_serials_keep_original_values(self):
        valid = ["3月", "03月", "三月", "2026年3月", "2026-03", "３月份", "3月（春季）",
                 "3月底", "2024年2月29日", "2月29日", 46023]
        invalid = ["0月", "13月", "3月32日", "2025年2月29日", "3月（待核实）", "3个月", "A", 12345]
        rows = [["分配日期", "备注"]] + [[value, "测试"] for value in valid + invalid]
        result = await analyze_table("日期.xlsx", workbook_bytes([("客户", rows)]), use_ai=False)
        column = result["columns"][0]
        self.assertEqual(column["semantic_type"], "date")
        self.assertEqual(len(result["rows"]), len(valid + invalid))
        for value, row in zip(valid + invalid, result["rows"]):
            self.assertEqual(row["cells"][column["key"]], str(value))
            self.assertEqual(row["original_cells"][column["key"]], str(value))
            self.assertEqual(bool(row["uncertain"]), value in invalid, value)
        self.assertNotEqual(infer_column_type("订单编号", ["46023"])[0], "date")

    async def test_account_headers_win_over_phone_like_values_models_and_templates(self):
        async def wrong_model(columns, *_):
            return [{**item, "semantic_type": "phone", "confidence": 0.99} for item in columns]

        for label in ("工作号微信昵称", "客户账号", "家长微信昵称", "系统用户名", "员工工号"):
            with self.subTest(label=label), patch("app.services.customer_tables._refine_with_llm", new=wrong_model):
                result = await analyze_table(
                    "accounts.csv", (label + ",备注\n13812345678,一\n13912345678,二\n老师昵称,三\n").encode(),
                    template_columns=[column("old", label, "phone", 0.99)],
                )
                account = next(item for item in result["columns"] if item["source_header"] == label)
                self.assertEqual(account["semantic_type"], "text")
                self.assertFalse(any(item["column_key"] == account["key"] for row in result["rows"] for item in row["uncertain"]))
                self.assertEqual(result["rows"][2]["cells"][account["key"]], "老师昵称")

        self.assertEqual(infer_column_type("账号创建日期", ["2026-12-08"])[0], "date")
        self.assertEqual(infer_column_type("账号数量", ["12"])[0], "number")

    def test_ninth_distinct_row_triggers_even_with_low_coverage(self):
        rows = [[card("项目阶段", "商谈")] * 2 for _ in range(8)]
        self.assertEqual(find_repeated_uncertain_field_candidates([], rows), [])
        rows += [[card("项目阶段", "完成")]] + [[card("内容", "备注")] for _ in range(91)]
        found = find_repeated_uncertain_field_candidates([column("notes", "备注", "note")], rows)
        self.assertEqual([item["label"] for item in found], ["项目阶段"])
        self.assertEqual(found[0]["values"][:10], ["商谈"] * 8 + ["完成", ""])

    def test_existing_validation_cards_and_ambiguous_headers_are_not_moved(self):
        columns = [column("phone", "电话", "phone"), column("a", "日期"), column("b", "日期（2）", source_header="日期")]
        rows = [[card("电话", "号码待补", "phone"), card("日期", "11月底")] for _ in range(9)]
        self.assertEqual(find_repeated_uncertain_field_candidates(columns, rows), [])
        aliases = [column("project", "归属 项目", source_header="归属项目")]
        candidates = find_repeated_uncertain_field_candidates(aliases, [[card("归属项目", "甲")] for _ in range(9)])
        self.assertEqual(candidates[0]["target_column_key"], "project")


class AutomaticFieldOrganizationApiTests(unittest.TestCase):
    setUp = table_test_support.CustomerTableApiTests.setUp
    tearDown = table_test_support.CustomerTableApiTests.tearDown
    headers = table_test_support.CustomerTableApiTests.headers

    def seed(self, columns, entries):
        table_id = str(uuid.uuid4())
        row_ids = []
        with self.sessions() as db:
            table = CustomerTable(id=table_id, user_id=self.user_id, name="通用字段表", columns=columns, row_count=len(entries))
            db.add(table)
            for position, (cells, original, pending) in enumerate(entries, start=1):
                row_id = str(uuid.uuid4())
                row_ids.append(row_id)
                table.rows.append(CustomerTableRow(id=row_id, position=position, cells=cells, original_cells=original, uncertain=pending))
            db.commit()
        return table_id, row_ids

    def detail(self, table_id, **params):
        response = self.client.get(f"/api/v1/customer-tables/{table_id}", params=params, headers=self.headers(self.user_id))
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_old_date_and_phone_cards_are_rechecked_when_opened(self):
        columns = [column("date", "分配日期", "date"), column("tel", "联系方式", "phone")]
        entries = []
        for value, phone in [("3月", "138 1234 5678"), ("46023", "1381234567"), ("AA", "13912345678")]:
            cells = {"date": value, "tel": phone}
            entries.append((cells, dict(cells), [
                card("分配日期", value, "date", "该值无法按已识别列的日期格式解析"),
                card("联系方式", phone, "tel", "该值不符合已识别列的电话格式"),
            ]))
        table_id, _ = self.seed(columns, entries)
        detail = self.detail(table_id)
        self.assertEqual(detail["uncertain_count"], 2)
        self.assertEqual([r["cells"] for r in detail["rows"]], [e[0] for e in entries])
        pending = self.detail(table_id, pending_only=True)
        self.assertEqual([i["value"] for r in pending["rows"] for i in r["uncertain"]], ["1381234567", "AA"])

    def test_search_uses_current_values_across_pages_and_filters_before_pagination(self):
        columns = [column("internal_name", "联系人"), column("tel", "电话", "phone"), column("memo", "备注")]
        rows = [({"internal_name": f"客户{i}", "tel": "", "memo": "普通记录"}, {}, []) for i in range(6)]
        rows.append(({"internal_name": "钱经理", "tel": "0571-88990011", "memo": "ＡＢＣ 设计"},
                     {"memo": "过期内容"}, [card("地区", "杭州", "memo")]))
        table_id, ids = self.seed(columns, rows)
        for keyword in ("钱经理 abc", "杭州", "057188990011", "ABC 设计"):
            result = self.detail(table_id, search=keyword, page=3)
            self.assertEqual(result["page"], 1)
            self.assertEqual([row["id"] for row in result["rows"]], [ids[-1]])
            self.assertEqual(result["row_count"], 7)
        for keyword in ("internal_name", "过期内容"):
            self.assertEqual(self.detail(table_id, search=keyword)["total"], 0)
        self.assertEqual(self.detail(table_id, column_key="memo", search="钱经理")["total"], 0)
        self.assertEqual(self.detail(table_id, column_key="internal_name", search="钱", match="exact")["total"], 0)
        self.assertEqual(self.detail(table_id, column_key="memo", search="abc 设计", match="exact")["total"], 1)
        self.assertEqual(self.detail(table_id, column_key="tel", match="empty", page=2)["rows"][0]["position"], 6)
        self.assertEqual(self.detail(table_id, column_key="tel", match="nonempty")["total"], 1)
        for params in ({"match": "duplicate"}, {"column_key": "missing"}, {"match": "invalid"}):
            response = self.client.get(f"/api/v1/customer-tables/{table_id}", params=params, headers=self.headers(self.user_id))
            self.assertEqual(response.status_code, 422)

    def test_duplicates_are_grouped_across_pages_without_removing_or_reordering_source_rows(self):
        phones = ["0571-88990011", "13900000000", "", " ", "13800000000", "13900000000", "(0571) 88990011"]
        table_id, ids = self.seed([column("tel", "电话", "phone")], [({"tel": phone}, {}, []) for phone in phones])
        path = f"/api/v1/customer-tables/{table_id}/columns/derive-repeated-fields"
        result = self.client.get(path, headers=self.headers(self.user_id)).json()
        self.assertEqual(result["duplicates"], [{"key": "tel", "label": "电话", "groups": 2, "rows": 4}])
        for page, expected in [(1, [1, 7]), (2, [2, 6])]:
            data = self.detail(table_id, column_key="tel", match="duplicate", page_size=2, page=page)
            self.assertEqual(data["total"], 4)
            self.assertEqual([row["position"] for row in data["rows"]], expected)
        self.assertEqual([row["id"] for row in self.detail(table_id, page_size=20)["rows"]], ids)

    def test_appended_row_is_editable_on_unfiltered_last_page_even_after_deletion(self):
        table_id, ids = self.seed([column("name", "联系人")], [
            ({"name": f"客户{i}"}, {}, []) for i in range(6)
        ])
        path = f"/api/v1/customer-tables/{table_id}/rows"
        headers = self.headers(self.user_id)
        self.assertEqual(self.client.delete(f"{path}/{ids[1]}", headers=headers).status_code, 204)
        self.assertEqual(self.detail(table_id, search="客户0")["total"], 1)
        added = self.client.post(path, headers=headers, json={"cells": {}})
        self.assertEqual(added.status_code, 201)
        row = added.json()
        self.assertEqual(row["cells"], {"name": ""})
        self.assertEqual(self.detail(table_id, page=2)["rows"][0]["id"], row["id"])
        saved = self.client.patch(f"{path}/{row['id']}", headers=headers,
                                  json={"cells": {"name": "钱经理"}, "expected_cells": {"name": ""}})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(self.detail(table_id, search="钱经理")["rows"][0]["id"], row["id"])

    def test_manual_scan_combines_sources_and_skips_conflicting_values(self):
        columns = [column("a", "备注"), column("b", "跟进记录")]
        table_id, _ = self.seed(columns, [
            ({"a": "地区：杭州", "b": ""}, {}, []),
            ({"a": "", "b": "地区：宁波"}, {}, []),
            ({"a": "地区：上海", "b": "地区：深圳"}, {}, []),
        ])
        path = f"/api/v1/customer-tables/{table_id}/columns/derive-repeated-fields"
        response = self.client.post(path, headers=self.headers(self.user_id), json={"labels": ["地区"]})
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["changes"][0]["filled"], 2)
        key = result["columns"][-1]["key"]
        self.assertEqual([row["cells"].get(key) for row in result["rows"]], ["杭州", "宁波", None])

    def test_manual_preview_is_read_only_and_applies_only_checked_fields(self):
        columns = [column("notes", "备注", "note"), column("city", "城市")]
        entries = [({"notes": "城市：上海；意向：体验", "city": "北京"}, {}, []),
                   ({"notes": "城市：广州；意向：咨询", "city": ""}, {"city": "武汉"}, []),
                   ({"notes": "城市：杭州", "city": ""}, {}, [])]
        entries += [({"notes": "普通记录", "city": ""}, {}, []) for _ in range(7)]
        table_id, _ = self.seed(columns, entries)
        path = f"/api/v1/customer-tables/{table_id}/columns/derive-repeated-fields"
        headers = self.headers(self.user_id)
        original = self.detail(table_id)
        preview = self.client.get(path, headers=headers).json()
        self.assertEqual(self.detail(table_id), original)
        changes = {item["label"]: item for item in preview["changes"]}
        self.assertTrue(changes["意向"]["new_column"])
        self.assertEqual(changes["城市"]["skipped"], 2)
        self.assertEqual(changes["城市"]["filled"], 1)
        stale = self.client.post(path, headers=headers, json={"labels": ["城市", "不存在"]})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.detail(table_id), original)
        result = self.client.post(path, headers=headers, json={"labels": ["城市"]}).json()
        self.assertEqual(len(result["columns"]), 2)
        self.assertEqual([row["cells"]["city"] for row in result["rows"][:3]], ["北京", "", "杭州"])
        result = self.client.post(path, headers=headers, json={"labels": ["意向"]}).json()
        key = result["columns"][-1]["key"]
        self.assertEqual(self.detail(table_id)["rows"][1]["cells"][key], "咨询")
        self.assertEqual(result["rows"][0]["cells"]["notes"], entries[0][0]["notes"])
        self.assertEqual(self.client.get(path, headers=headers).json()["changes"], [])

    def upload_with_wrong_model(self, filename, sheets):
        async def wrong_model(columns, *_):
            # Deliberately inject the original failure at the model boundary.
            # Keep the real Excel parser, HTTP route, transaction and repairs.
            return [{**item, "semantic_type": "phone", "confidence": 0.99} for item in columns]

        with patch("app.services.customer_tables._refine_with_llm", new=wrong_model):
            response = self.client.post(
                "/api/v1/customer-tables/import", headers=self.headers(self.user_id),
                files={"file": (filename, workbook_bytes(sheets), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_fresh_excel_upload_repairs_wrong_model_types_and_organizes_fields_immediately(self):
        with self.sessions() as db:
            self.assertEqual(db.query(CustomerTable).count(), 0)
        headers = ["客户姓名", "工作号微信昵称", "家长微信昵称", "客户电话", "备注"]
        rows = [headers]
        for index in range(60):
            # The first 50 nickname values look like phone numbers, while the
            # remaining rows contain Chinese nicknames beyond the sample.
            nickname = "13812345678" if index < 50 else f"老师昵称{index}"
            rows.append([f"客户{index}", nickname, f"家长昵称{index}", "13912345678", f"意向产品：产品{index}"])
        result = self.upload_with_wrong_model("全新上传.xlsx", [
            ("客户一表", rows), ("客户二表", [["客户姓名", "客户账号"], ["其他客户", "13812345678"]]),
        ])
        self.assertEqual(len(result["imported_tables"]), 2)
        self.assertEqual(result["added_rows"], 61)
        self.assertEqual(result["uncertain_count"], 0)
        keys = {item["label"]: item["key"] for item in result["columns"]}
        self.assertIn("意向产品", keys)
        self.assertEqual(next(item for item in result["columns"] if item["label"] == "工作号微信昵称")["semantic_type"], "text")
        self.assertEqual(result["rows"][0]["cells"][keys["意向产品"]], "产品0")
        last_page = self.detail(result["id"], page=12, page_size=5)
        self.assertEqual(last_page["rows"][0]["cells"][keys["工作号微信昵称"]], "老师昵称55")
        self.assertEqual(last_page["rows"][0]["original_cells"][keys["备注"]], "意向产品：产品55")
        self.assertEqual(last_page["uncertain_count"], 0)
        second = self.detail(result["imported_tables"][1]["id"])
        self.assertEqual(next(item for item in second["columns"] if item["label"] == "客户账号")["semantic_type"], "text")

    def test_next_file_and_reupload_cannot_inherit_wrong_account_type_or_erase_edits(self):
        self.seed([column("old", "工作号微信昵称", "phone", 0.99)], [
            ({"old": "历史错误类型"}, {"old": "历史错误类型"}, []),
        ])
        sheets = [("不同表格", [["客户姓名", "工作号微信昵称", "备注"],
                                ["甲", "老师昵称", "意向产品：甲产品"],
                                ["乙", "13812345678", "意向产品：乙产品"],
                                ["丙", "其他昵称", "意向产品：丙产品"]])]
        first = self.upload_with_wrong_model("另一个新文件.xlsx", sheets)
        nickname = next(item for item in first["columns"] if item["label"] == "工作号微信昵称")
        self.assertEqual(nickname["semantic_type"], "text")
        self.assertEqual(first["uncertain_count"], 0)
        ids = [row["id"] for row in first["rows"]]
        response = self.client.patch(f'/api/v1/customer-tables/{first["id"]}/rows/{ids[0]}',
                                     headers=self.headers(self.user_id), json={"cells": {nickname["key"]: "人工修改昵称"}})
        self.assertEqual(response.status_code, 200, response.text)
        second = self.upload_with_wrong_model("另一个新文件.xlsx", sheets)
        self.assertEqual(second["id"], first["id"])
        self.assertEqual(second["added_rows"], 0)
        self.assertEqual(second["row_count"], 3)
        self.assertEqual([row["id"] for row in second["rows"]], ids)
        self.assertEqual(second["rows"][0]["cells"][nickname["key"]], "人工修改昵称")
        self.assertEqual(second["rows"][0]["original_cells"][nickname["key"]], "老师昵称")
        self.assertEqual(second["uncertain_count"], 0)
        self.assertEqual(len(second["columns"]), len(first["columns"]))

    def test_unknown_header_uses_the_whole_column_instead_of_only_the_first_fifty_values(self):
        rows = [["客户姓名", "业务标记", "客户电话"]]
        for index in range(100):
            value = "13812345678" if index < 50 else f"业务-{index}"
            rows.append([f"客户{index}", value, "号码待补"])
        result = self.upload_with_wrong_model("混合内容.xlsx", [("业务表", rows)])
        field = next(item for item in result["columns"] if item["source_header"] == "业务标记")
        phone = next(item for item in result["columns"] if item["source_header"] == "客户电话")
        self.assertEqual(field["semantic_type"], "text")
        self.assertEqual(phone["semantic_type"], "phone")
        self.assertEqual(result["uncertain_count"], 100)
        detail = self.detail(result["id"], page=20, page_size=5)
        self.assertEqual(next(item for item in detail["columns"] if item["key"] == field["key"])["semantic_type"], "text")
        self.assertTrue(all(row["cells"][field["key"]] == f'业务-{95 + offset}' for offset, row in enumerate(detail["rows"])))
        self.assertTrue(all(item["column_key"] == phone["key"] for row in detail["rows"] for item in row["uncertain"]))

    def test_old_nickname_column_is_repaired_without_duplication_or_confirming_bad_phones(self):
        names = ["工作号微信昵称", "客户账号"]
        columns = [column("nickname", names[0], "phone", 0.97), column("account", names[1], "phone", 0.97), column("phone", "客户电话", "phone")]
        entries = []
        for index in range(8):
            cells = {"nickname": f"老师昵称{index}", "account": f"ID-{index}", "phone": "号码需核实"}
            pending = [card(names[0], cells["nickname"], "nickname", "该值不符合已识别列的电话格式"),
                       card(names[1], cells["account"], "account", "该值不符合已识别列的电话格式"),
                       card("客户电话", cells["phone"], "phone", "该值不符合已识别列的电话格式")]
            entries.append((cells, copy.deepcopy(cells), pending))
        table_id, row_ids = self.seed(columns, entries)
        summaries = self.client.get("/api/v1/customer-tables", headers=self.headers(self.user_id)).json()
        self.assertEqual(next(item for item in summaries if item["id"] == table_id)["uncertain_count"], 8)
        detail = self.detail(table_id, page=2, page_size=5)
        self.assertEqual(len(detail["columns"]), 3)
        self.assertEqual(detail["rows"][0]["id"], row_ids[5])
        self.assertEqual(detail["rows"][0]["cells"], entries[5][0])
        self.assertEqual([item["semantic_type"] for item in detail["columns"]], ["text", "text", "phone"])
        self.assertEqual(detail["uncertain_count"], 8)
        self.assertTrue(all(item["label"] == "客户电话" and not item["reviewed"] for row in detail["rows"] for item in row["uncertain"]))
        repeated = self.client.post(f"/api/v1/customer-tables/{table_id}/columns/derive-repeated-fields", headers=self.headers(self.user_id))
        self.assertEqual(repeated.json()["uncertain_count"], 8)
        self.assertEqual(len(repeated.json()["columns"]), 3)

    def test_existing_low_confidence_headers_stop_flagging_each_valid_value_on_open(self):
        columns = [column("tmk", "TMK", confidence=0.52), column("owner", "分配顾问", confidence=0.42),
                   column("tel", "电话", "phone")]
        entries = []
        reason = "AI 对该列含义的置信度较低，需要人工确认"
        for index in range(1784):
            cells = {"tmk": "甲" if index < 1743 else "", "owner": "乙" if index < 1743 else "", "tel": ""}
            pending = [card(c["label"], cells[c["key"]], c["key"], reason) for c in columns[:2] if cells[c["key"]]]
            if index == 0:
                cells["tel"] = "号码待补"
                pending.append(card("电话", cells["tel"], "tel", "该值不符合已识别列的电话格式"))
            entries.append((cells, dict(cells), pending))
        table_id, _ = self.seed(columns, entries)
        detail = self.detail(table_id, pending_only=True)
        self.assertEqual([c["label"] for c in detail["columns"]], ["TMK", "分配顾问", "电话"])
        self.assertEqual(detail["uncertain_count"], 1)
        self.assertEqual(detail["rows"][0]["cells"], entries[0][0])
        self.assertEqual(detail["rows"][0]["uncertain"][0]["label"], "电话")

    def test_eight_populated_values_keep_low_confidence_review(self):
        reason = "AI 对该列含义的置信度较低，需要人工确认"
        entries = [({"tmk": "甲"}, {}, [card("TMK", "甲", "tmk", reason)]) for _ in range(8)]
        table_id, _ = self.seed([column("tmk", "TMK", confidence=0.52)], entries + [({"tmk": ""}, {}, [])])
        self.assertEqual(self.detail(table_id)["uncertain_count"], 8)

    def test_missing_fields_are_organized_from_the_whole_table_on_open(self):
        entries = []
        for index in range(15):
            pending = [card("归属 项目" if index % 2 else "归属项目", f"项目{index}")] if index < 9 else [card("内容", "保留待核实")]
            entries.append(({"notes": "原始沟通记录"}, {"notes": "原始沟通记录"}, pending))
        table_id, row_ids = self.seed([column("notes", "备注", "note")], entries)
        detail = self.detail(table_id)
        project = next(item for item in detail["columns"] if item["label"] == "归属项目")
        self.assertEqual(detail["uncertain_count"], 6)
        last_page = self.detail(table_id, page=2)
        self.assertEqual(last_page["rows"][0]["id"], row_ids[5])
        self.assertEqual(last_page["rows"][0]["cells"][project["key"]], "项目5")
        self.assertEqual(last_page["rows"][0]["original_cells"]["notes"], "原始沟通记录")
        self.assertEqual(len(last_page["columns"]), 2)
        self.assertEqual(self.detail(table_id)["columns"], last_page["columns"])

    def test_existing_column_aliases_are_reused_and_manual_edits_and_clears_preserved(self):
        columns = [column("notes", "备注", "note"), column("project", "当前项目", source_header="归属项目")]
        entries = []
        for index in range(9):
            value = "人工修改" if index == 0 else ""
            original = "原始项目" if index < 2 else ""
            entries.append(({"notes": "", "project": value}, {"notes": "", "project": original}, [card("归属项目", f"项目{index}")]))
        table_id, row_ids = self.seed(columns, entries)
        detail = self.detail(table_id, page_size=10)
        self.assertEqual(len(detail["columns"]), 2)
        self.assertEqual([row["id"] for row in detail["rows"]], row_ids)
        self.assertEqual([row["cells"]["project"] for row in detail["rows"]], ["人工修改", ""] + [f"项目{i}" for i in range(2, 9)])
        self.assertEqual(detail["rows"][0]["original_cells"]["project"], "原始项目")
        self.assertEqual(detail["uncertain_count"], 2)

    def test_extracted_invalid_values_move_to_their_column_but_remain_pending(self):
        entries = [({"notes": ""}, {"notes": ""}, [card("到访日期", "时间待定")]) for _ in range(9)]
        table_id, _ = self.seed([column("notes", "备注", "note")], entries)
        detail = self.detail(table_id)
        date_column = next(item for item in detail["columns"] if item["label"] == "到访日期")
        self.assertEqual(detail["uncertain_count"], 9)
        self.assertTrue(all(row["cells"][date_column["key"]] == "时间待定" for row in detail["rows"]))
        self.assertTrue(all(row["uncertain"][0]["column_key"] == date_column["key"] and not row["uncertain"][0]["reviewed"] for row in detail["rows"]))
        self.assertEqual(len(self.detail(table_id)["columns"]), 2)

    def test_both_labelled_text_and_pending_cards_contribute_their_values(self):
        entries = []
        for index in range(9):
            cells = {"notes": f"产品类别：类别{index}" if index >= 4 else ""}
            pending = [card("产品类别", f"类别{index}")] if index < 5 else []
            entries.append((cells, copy.deepcopy(cells), pending))
        entries.append(({"notes": "产品类别：甲"}, {}, [card("产品类别", "乙")]))
        table_id, _ = self.seed([column("notes", "备注", "note")], entries)
        detail = self.detail(table_id, page_size=10)
        derived = next(item for item in detail["columns"] if item["label"] == "产品类别")
        self.assertEqual([row["cells"][derived["key"]] for row in detail["rows"][:9]], [f"类别{index}" for index in range(9)])
        self.assertFalse(detail["rows"][-1]["cells"].get(derived["key"]))
        self.assertEqual(detail["uncertain_count"], 1)
        self.assertEqual(self.detail(table_id)["columns"], detail["columns"])


if __name__ == "__main__":
    unittest.main()
