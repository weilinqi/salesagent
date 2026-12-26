"""Regression tests for dynamic customer-table imports and review states."""
import os
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "customer-table-test-secret-longer-than-thirty-two")

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.v1.customers import router, _batch_delete_rows, _confirm_all_uncertain
from app.core.security import create_access_token
from app.database import Base, get_db
from app.models import CustomerTable, CustomerTableRow, User
from app.models.practice import PracticeMessage, PracticeReport, PracticeSession
from app.services.customer_tables import (
    analyze_table,
    find_repeated_field_candidates,
    find_repeated_uncertain_field_candidates,
    is_uncertainty_actionable,
)


class CustomerTableServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_headerless_phone_column_is_inferred(self):
        result = await analyze_table(
            "phones.csv",
            "13812345678\n13987654321\n".encode("utf-8"),
            use_ai=False,
        )
        self.assertEqual(result["columns"][0]["semantic_type"], "phone")
        self.assertIsNone(result["columns"][0]["source_header"])
        self.assertGreater(result["columns"][0]["confidence"], 0.9)

    async def test_xlsx_header_and_invalid_phone_cell_are_detected(self):
        from io import BytesIO
        from openpyxl import Workbook

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "客户列表"
        sheet.append(["客户名单"])
        sheet.append(["日期", "姓名", "电话", "金额"])
        sheet.append(["2026-11-01", "张三", "13812345678", "100"])
        sheet.append(["2026-11-02", "李四", "请见微信", "200"])
        buffer = BytesIO()
        workbook.save(buffer)
        result = await analyze_table("customers.xlsx", buffer.getvalue(), use_ai=False)
        self.assertEqual(result["name"], "客户名单")
        phone_column = next(column for column in result["columns"] if column["label"] == "电话")
        self.assertEqual(phone_column["semantic_type"], "phone")
        self.assertEqual(len(result["rows"][0]["uncertain"]), 0)
        self.assertTrue(any(item["column_key"] == phone_column["key"] for item in result["rows"][1]["uncertain"]))
    async def test_embedded_customer_fields_are_split(self):
        contents = (
            "客户姓名：张三，客户电话：13812345678，销售经理\n"
            "客户姓名：李四，客户电话：13987654321，采购主管\n"
        ).encode("utf-8")
        result = await analyze_table("embedded.csv", contents, use_ai=False)
        labels = [column["label"] for column in result["columns"]]
        self.assertIn("客户电话", labels)
        phone_column = next(column for column in result["columns"] if column["label"] == "客户电话")
        self.assertEqual(result["rows"][0]["cells"][phone_column["key"]], "13812345678")

    async def test_repeated_labelled_values_become_customer_columns(self):
        contents = (
            "客户,沟通记录\n"
            "张三,到店日期：5/11；下次跟进：5/12\n"
            "李四,到店日期：5/13；下次跟进：5/14\n"
            "王五,到店日期：5/15；下次跟进：5/16\n"
            + "".join(f"客户{i},到店日期：5/17；下次跟进：5/18\n" for i in range(6))
        ).encode("utf-8")
        result = await analyze_table("follow-ups.csv", contents, use_ai=False)
        date_column = next(column for column in result["columns"] if column["label"] == "到店日期")
        next_column = next(column for column in result["columns"] if column["label"] == "下次跟进")
        self.assertEqual(date_column["derived_from"], "沟通记录")
        self.assertEqual(result["rows"][1]["cells"][date_column["key"]], "5/13")
        self.assertEqual(result["rows"][2]["cells"][next_column["key"]], "5/16")

    def test_labelled_fields_count_across_columns_and_ignore_coverage(self):
        columns = [{"key": "a", "label": "Notes"}, {"key": "b", "label": "Record"}]
        rows = [["FollowUpDate: 5/11", ""] for _ in range(4)] + [["", "FollowUpDate: 5/15"] for _ in range(4)]
        self.assertEqual(find_repeated_field_candidates(columns, rows), [])
        rows += [["FollowUpDate: 5/18", "FollowUpDate: 5/18"]] + [["Other", "Other"] for _ in range(91)]
        candidates = find_repeated_field_candidates(columns, rows)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["source_label"], "Notes、Record")
        self.assertEqual(candidates[0]["values"][4], "5/15")
        self.assertEqual(candidates[0]["values"][8], "5/18")

    def test_repeated_pending_labels_become_customer_columns(self):
        candidates = find_repeated_uncertain_field_candidates(
            [{"key": "col_notes", "label": "备注", "source_header": "备注"}],
            [
                [{"label": "接待人", "value": "小陈", "reviewed": False}],
                [{"label": "接待人", "value": "小王", "reviewed": False}],
                [{"label": "下次跟进", "value": "下周再问", "reviewed": False}],
                [{"label": "接待人", "value": "小刘", "reviewed": False}],
                [{"label": "下次跟进", "value": "2026-11-20", "reviewed": False}],
            ] + [[{"label": "接待人", "value": "小陈", "reviewed": False}] for _ in range(6)],
        )
        receptionist = next(item for item in candidates if item["label"] == "接待人")
        self.assertEqual(receptionist["source_label"], "待确认内容")
        self.assertEqual(receptionist["source_kind"], "uncertain")
        self.assertEqual(receptionist["values"][:2], ["小陈", "小王"])

    def test_recognized_annotated_dates_are_not_counted_as_pending(self):
        column = {"key": "col_date", "semantic_type": "date", "confidence": 0.97}
        item = {
            "column_key": "col_date",
            "reason": "该值无法按已识别列的日期格式解析",
        }
        self.assertFalse(is_uncertainty_actionable(column, {"col_date": "（浦东）4.17"}, item))
        self.assertTrue(is_uncertainty_actionable(column, {"col_date": "孩子不愿意补习"}, item))


class CustomerTableApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.engine = create_engine(
            "sqlite:///" + str(Path(self.tmp.name) / "test.db"),
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        self.user_id = str(uuid.uuid4())
        self.other_id = str(uuid.uuid4())
        with self.sessions() as db:
            db.add_all([
                User(id=self.user_id, email="one@example.com", username="one", hashed_password="unused"),
                User(id=self.other_id, email="two@example.com", username="two", hashed_password="unused"),
            ])
            db.commit()

        def database():
            with self.sessions() as db:
                yield db

        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[get_db] = database
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.engine.dispose()
        self.tmp.cleanup()

    def headers(self, user_id):
        return {"Authorization": "Bearer " + create_access_token(user_id)}

    def _import_phone_table(self):
        with patch(
            "app.services.customer_tables._refine_with_llm",
            new=AsyncMock(side_effect=lambda columns, *_: columns),
        ):
            response = self.client.post(
                "/api/v1/customer-tables/import",
                files={"file": ("phones.csv", b"13812345678\n13987654321\n", "text/csv")},
                headers=self.headers(self.user_id),
            )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_import_edit_confirm_delete_and_ownership(self):
        imported = self._import_phone_table()
        table_id = imported["id"]
        row = imported["rows"][0]
        row_id = row["id"]
        self.assertEqual(imported["columns"][0]["semantic_type"], "phone")

        with self.sessions() as db:
            record = db.get(CustomerTableRow, row_id)
            record.uncertain = [{
                "column_key": imported["columns"][0]["key"],
                "label": "电话",
                "value": "13812345678",
                "reason": "需要确认",
                "reviewed": False,
            }]
            db.commit()

        updated = self.client.patch(
            f"/api/v1/customer-tables/{table_id}/rows/{row_id}",
            json={
                "cells": {imported["columns"][0]["key"]: "13800000000"},
                "confirm_all": True,
            },
            headers=self.headers(self.user_id),
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["cells"][imported["columns"][0]["key"]], "13800000000")
        key = imported["columns"][0]["key"]
        conflict = self.client.patch(
            f"/api/v1/customer-tables/{table_id}/rows/{row_id}",
            json={"cells": {key: "13900000000"}, "expected_cells": {key: "13812345678"}},
            headers=self.headers(self.user_id),
        )
        self.assertEqual(conflict.status_code, 409, conflict.text)
        self.assertEqual(conflict.json()["detail"]["current"], "13800000000")
        self.assertTrue(updated.json()["uncertain"][0]["reviewed"])

        self.assertEqual(
            self.client.get(f"/api/v1/customer-tables/{table_id}", headers=self.headers(self.other_id)).status_code,
            404,
        )
        deleted = self.client.delete(
            f"/api/v1/customer-tables/{table_id}", headers=self.headers(self.user_id)
        )
        self.assertEqual(deleted.status_code, 204, deleted.text)
        with self.sessions() as db:
            self.assertIsNone(db.get(CustomerTable, table_id))

    def test_follow_up_archive_lists_all_table_customers_and_generates_the_right_pdf(self):
        table_id = str(uuid.uuid4())
        completed_row_id = str(uuid.uuid4())
        advice_row_id = str(uuid.uuid4())
        completed_session_id = str(uuid.uuid4())
        with self.sessions() as db:
            table = CustomerTable(
                id=table_id,
                user_id=self.user_id,
                name="客户到访记录",
                columns=[
                    {"key": "name", "label": "客户姓名", "semantic_type": "person", "confidence": 1},
                    {"key": "grade", "label": "客户等级", "semantic_type": "status", "confidence": 1},
                    {"key": "phone", "label": "客户电话", "semantic_type": "phone", "confidence": 1},
                    {"key": "subject", "label": "薄弱学科", "semantic_type": "text", "confidence": 1},
                ],
                row_count=2,
            )
            db.add(table)
            db.add_all([
                CustomerTableRow(
                    id=completed_row_id, table_id=table_id, position=1,
                    cells={"name": "张女士", "grade": "A", "phone": "13800138000", "subject": "数学"},
                    original_cells={}, uncertain=[],
                ),
                CustomerTableRow(
                    id=advice_row_id, table_id=table_id, position=2,
                    cells={"name": "李先生", "grade": "B", "phone": "13900139000", "subject": "英语"},
                    original_cells={}, uncertain=[],
                ),
                PracticeSession(
                    id=completed_session_id, scenario_id="archive-scenario", user_id=self.user_id,
                    status="completed", ended_at=datetime.utcnow(),
                    customer_context={"training_mode": "follow_up", "preparation": {"goal": "约定演示时间"}},
                    user_context={"follow_up_source": {"tableId": table_id, "rowId": completed_row_id}},
                ),
                # A source from another user/table must never be joined merely because
                # a customer happens to have the same display name.
                PracticeSession(
                    id=str(uuid.uuid4()), scenario_id="archive-scenario", user_id=self.other_id,
                    status="completed", ended_at=datetime.utcnow(),
                    customer_context={"training_mode": "follow_up"},
                    user_context={"follow_up_source": {"tableId": table_id, "rowId": advice_row_id}},
                ),
            ])
            started = datetime.utcnow()
            db.add_all([
                PracticeMessage(session_id=completed_session_id, role="user", content="您希望先了解哪一方面？", created_at=started),
                PracticeMessage(session_id=completed_session_id, role="ai", content="我想先了解课程如何安排。", created_at=started + timedelta(seconds=1)),
            ])
            db.commit()

        archive = self.client.get(
            "/api/v1/customer-tables/follow-up-archives?grade=A",
            headers=self.headers(self.user_id),
        )
        self.assertEqual(archive.status_code, 200, archive.text)
        self.assertEqual(archive.json()["total"], 1)
        self.assertEqual(archive.json()["items"][0]["customer_name"], "张女士")
        self.assertEqual(archive.json()["items"][0]["archive_type"], "memo")

        all_customers = self.client.get(
            "/api/v1/customer-tables/follow-up-archives",
            headers=self.headers(self.user_id),
        )
        self.assertEqual(all_customers.status_code, 200, all_customers.text)
        by_name = {item["customer_name"]: item for item in all_customers.json()["items"]}
        self.assertEqual(by_name["李先生"]["archive_type"], "advice")
        self.assertEqual(by_name["张女士"]["follow_up_count"], 1)

        memo_pdf = self.client.get(
            f"/api/v1/customer-tables/follow-up-archives/{table_id}/{completed_row_id}/pdf",
            headers=self.headers(self.user_id),
        )
        self.assertEqual(memo_pdf.status_code, 200, memo_pdf.text)
        self.assertEqual(memo_pdf.headers["content-type"], "application/pdf")
        self.assertTrue(memo_pdf.content.startswith(b"%PDF"))

    def test_ended_startup_with_fabricated_report_is_advice_and_includes_preparation_only(self):
        from io import BytesIO
        from pypdf import PdfReader
        imported = self._import_phone_table()
        table_id, row_id = imported["id"], imported["rows"][0]["id"]
        session_id = str(uuid.uuid4())
        with self.sessions() as db:
            db.add(PracticeSession(
                id=session_id, scenario_id="archive-scenario", user_id=self.user_id, status="completed",
                customer_context={"training_mode":"follow_up", "preparation":{"product":"设备"}, "preparation_background":{"sources":[
                    {"title":"已保存的设备维护资料", "summary":"设备使用前先检查运行状态。", "url":"https://example.com/saved"}]}},
                user_context={"follow_up_source":{"tableId":table_id,"rowId":row_id}, "follow_up_bubbles":["您之前的设备现在运行情况如何？"]},
            ))
            db.add(PracticeMessage(session_id=session_id, role="ai", content="你好，想了解什么？"))
            db.add(PracticeReport(session_id=session_id, summary="虚构的训练总结", key_points=["虚构的优点"]))
            db.commit()
        archive = self.client.get("/api/v1/customer-tables/follow-up-archives", headers=self.headers(self.user_id)).json()
        item = next(item for item in archive["items"] if item["row_id"] == row_id)
        self.assertEqual(item["archive_type"], "advice")
        self.assertEqual(item["follow_up_count"], 0)
        url = f"/api/v1/customer-tables/follow-up-archives/{table_id}/{row_id}/pdf"
        saved = self.client.get(url, headers=self.headers(self.user_id))
        self.assertEqual(saved.status_code, 200, saved.text)
        saved_text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(saved.content)).pages)
        self.assertIn("已保存的设备维护资料", saved_text)
        self.assertIn("您之前的设备现在运行情况如何", saved_text)
        self.assertNotIn("虚构的", saved_text)
        self.assertNotIn("做得好的部分", saved_text)
        response = self.client.post(url, headers=self.headers(self.user_id), json={
            "profile":{"product":"设备"},
            "background":{"sources":[{"title":"设备保养指南", "summary":"设备需定期检查。", "url":"https://example.com/guide"}]},
            "bubbles":["您想先了解设备的哪些维护项目？"],
            "report":{"summary":"请求中的假总结也应忽略"},
        })
        self.assertEqual(response.status_code, 200, response.text)
        text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(response.content)).pages)
        for expected in ("客户回访建议", "设备保养指南", "您想先了解设备的哪些维护项目"):
            self.assertIn(expected, text)
        for forbidden in ("做得好的部分", "历史回访要点", "训练总结", "虚构的优点", "请求中的假总结"):
            self.assertNotIn(forbidden, text)

        saved_preparation = self.client.post(
            f"/api/v1/customer-tables/follow-up-archives/{table_id}/{row_id}/preparation",
            headers=self.headers(self.user_id),
            json={
                "profile": {"product": "设备"},
                "background": {"sources": [{
                    "title": "设备回访资料检索结果",
                    "summary": "设备回访前需要核对最新维护要求。",
                    "url": "https://example.com/saved-follow-up",
                }]},
            },
        )
        self.assertEqual(saved_preparation.status_code, 204, saved_preparation.text)
        reloaded = self.client.get(url, headers=self.headers(self.user_id))
        self.assertEqual(reloaded.status_code, 200, reloaded.text)
        reloaded_text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(reloaded.content)).pages)
        self.assertIn("设备回访资料检索结果", reloaded_text)


    def test_batch_helpers_confirm_and_delete_rows(self):
        table_id = str(uuid.uuid4())
        row_ids = [str(uuid.uuid4()), str(uuid.uuid4())]
        with self.sessions() as db:
            table = CustomerTable(
                id=table_id,
                user_id=self.user_id,
                name="批量测试",
                columns=[{"key": "col_1", "label": "电话", "semantic_type": "phone", "confidence": 1}],
                row_count=2,
            )
            db.add(table)
            for position, row_id in enumerate(row_ids, start=1):
                db.add(CustomerTableRow(
                    id=row_id,
                    table_id=table_id,
                    position=position,
                    cells={"col_1": f"1380000000{position}"},
                    original_cells={},
                    uncertain=[{
                        "column_key": "col_1",
                        "label": "电话",
                        "value": f"1380000000{position}",
                        "reason": "需要确认",
                        "reviewed": False,
                    }],
                ))
            db.commit()
            table = db.get(CustomerTable, table_id)
            self.assertEqual(_confirm_all_uncertain(db, table), 2)
            self.assertTrue(all(item["reviewed"] for row in table.rows for item in row.uncertain))
            result = _batch_delete_rows(db, table, row_ids)
            self.assertEqual(result.deleted_count, 2)
            self.assertEqual(result.remaining_rows, 0)
            self.assertEqual(db.query(CustomerTableRow).filter(CustomerTableRow.table_id == table_id).count(), 0)
    def test_derive_repeated_pending_fields_adds_columns_and_resolves_cards(self):
        table_id = str(uuid.uuid4())
        rows_data = [
            ("小陈", "2026-11-20"),
            ("小王", "下周再问"),
            ("", "2026-11-19"),
            ("小刘", ""),
            ("小陈", "11月底"),
        ] + [("小张", "下周再问") for _ in range(5)]
        with self.sessions() as db:
            table = CustomerTable(
                id=table_id,
                user_id=self.user_id,
                name="待确认字段整理",
                columns=[{
                    "key": "col_notes",
                    "label": "备注",
                    "source_header": "备注",
                    "semantic_type": "note",
                    "confidence": 0.9,
                }, {
                    "key": "col_receptionist",
                    "label": "接待人",
                    "source_header": "接待人",
                    "semantic_type": "person",
                    "confidence": 0.9,
                }],
                row_count=len(rows_data),
            )
            db.add(table)
            for position, (receptionist, follow_up) in enumerate(rows_data, start=1):
                uncertain = []
                if receptionist:
                    uncertain.append({
                        "column_key": "col_notes",
                        "label": "接待人",
                        "value": receptionist,
                        "reason": "需要确认",
                        "reviewed": False,
                    })
                if follow_up:
                    uncertain.append({
                        "column_key": "col_notes",
                        "label": "下次跟进",
                        "value": follow_up,
                        "reason": "需要确认",
                        "reviewed": False,
                    })
                db.add(CustomerTableRow(
                    id=str(uuid.uuid4()),
                    table_id=table_id,
                    position=position,
                    cells={"col_notes": "", "col_receptionist": ""},
                    original_cells={"col_notes": "", "col_receptionist": ""},
                    uncertain=uncertain,
                ))
            db.commit()

        response = self.client.post(
            f"/api/v1/customer-tables/{table_id}/columns/derive-repeated-fields",
            headers=self.headers(self.user_id),
        )
        self.assertEqual(response.status_code, 200, response.text)
        detail = response.json()
        columns_by_label = {column["label"]: column for column in detail["columns"]}
        self.assertIn("接待人", columns_by_label)
        self.assertIn("下次跟进", columns_by_label)
        self.assertEqual(sum(column["label"] == "接待人" for column in detail["columns"]), 1)
        self.assertEqual(detail["rows"][0]["cells"]["col_receptionist"], "小陈")
        self.assertEqual(detail["rows"][2]["cells"][columns_by_label["下次跟进"]["key"]], "2026-11-19")
        self.assertEqual(detail["uncertain_count"], 0)

    def test_batch_confirm_and_batch_delete_are_transactional_and_owned(self):
        imported = self._import_phone_table()
        table_id = imported["id"]
        row_ids = [row["id"] for row in imported["rows"]]
        column_key = imported["columns"][0]["key"]
        with self.sessions() as db:
            for row_id in row_ids:
                row = db.get(CustomerTableRow, row_id)
                row.uncertain = [{
                    "column_key": column_key,
                    "label": "电话",
                    "value": row.cells[column_key],
                    "reason": "需要确认",
                    "reviewed": False,
                }]
            db.commit()

        denied = self.client.post(
            f"/api/v1/customer-tables/{table_id}/uncertain/confirm-all",
            headers=self.headers(self.other_id),
        )
        self.assertEqual(denied.status_code, 404)

        confirmed = self.client.post(
            f"/api/v1/customer-tables/{table_id}/uncertain/confirm-all",
            headers=self.headers(self.user_id),
        )
        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        self.assertEqual(confirmed.json(), {"confirmed_count": 2, "remaining_count": 0})
        with self.sessions() as db:
            for row_id in row_ids:
                row = db.get(CustomerTableRow, row_id)
                self.assertTrue(row.uncertain[0]["reviewed"])

        denied_delete = self.client.post(
            f"/api/v1/customer-tables/{table_id}/rows/batch-delete",
            json={"row_ids": row_ids},
            headers=self.headers(self.other_id),
        )
        self.assertEqual(denied_delete.status_code, 404)

        deleted = self.client.post(
            f"/api/v1/customer-tables/{table_id}/rows/batch-delete",
            json={"row_ids": row_ids},
            headers=self.headers(self.user_id),
        )
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(deleted.json(), {"deleted_count": 2, "remaining_rows": 0})
        with self.sessions() as db:
            self.assertEqual(db.query(CustomerTableRow).filter(CustomerTableRow.table_id == table_id).count(), 0)
            self.assertEqual(db.get(CustomerTable, table_id).row_count, 0)


if __name__ == "__main__":
    unittest.main()
