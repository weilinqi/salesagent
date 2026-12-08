"""Pending review is a paginated view; confirmations never remove customers."""
import copy
import unittest
import uuid

import test_customer_tables as support
from app.models import CustomerTable, CustomerTableRow


class PendingReviewApiTests(unittest.TestCase):
    setUp = support.CustomerTableApiTests.setUp
    tearDown = support.CustomerTableApiTests.tearDown
    headers = support.CustomerTableApiTests.headers

    def seed(self):
        table_id = str(uuid.uuid4())
        positions = {2, 5, 9, 11, 13, 17, 18}
        ids, originals = [], []
        with self.sessions() as db:
            table = CustomerTable(id=table_id, user_id=self.user_id, name="待确认分页",
                                  row_count=18, columns=[
                                      {"key": "name", "label": "客户姓名", "source_header": "客户姓名", "semantic_type": "person", "confidence": 0.9},
                                      {"key": "phone", "label": "客户电话", "source_header": "客户电话", "semantic_type": "phone", "confidence": 0.9},
                                      {"key": "email", "label": "邮箱", "source_header": "邮箱", "semantic_type": "email", "confidence": 0.9},
                                  ])
            db.add(table)
            for position in range(1, 19):
                row_id = str(uuid.uuid4())
                ids.append(row_id)
                cells = {"name": f"客户{position}", "phone": "号码待补" if position in positions else "13812345678", "email": "邮箱待补" if position == 2 else "one@example.com"}
                pending = [{"column_key": "phone", "label": "客户电话", "value": cells["phone"], "reason": "需要确认", "reviewed": False}] if position in positions else []
                if position == 2:
                    pending.append({"column_key": "email", "label": "邮箱", "value": cells["email"], "reason": "需要确认", "reviewed": False})
                # A reviewed card must never create a pending row.
                if position == 3:
                    pending = [{"column_key": "phone", "label": "客户电话", "value": cells["phone"], "reason": "需要确认", "reviewed": True}]
                originals.append(copy.deepcopy(cells))
                table.rows.append(CustomerTableRow(id=row_id, position=position, cells=cells, original_cells=copy.deepcopy(cells), uncertain=pending))
            db.commit()
        return table_id, ids, originals

    def get(self, table_id, **params):
        response = self.client.get(f"/api/v1/customer-tables/{table_id}", headers=self.headers(self.user_id), params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_filter_precedes_pagination_and_retains_original_positions_and_values(self):
        table_id, ids, originals = self.seed()
        first = self.get(table_id, pending_only=True, page=1, page_size=5)
        self.assertEqual(first["total"], 7)
        self.assertEqual(first["row_count"], 18)
        self.assertEqual(first["uncertain_count"], 8)
        self.assertEqual([row["position"] for row in first["rows"]], [2, 5, 9, 11, 13])
        last = self.get(table_id, pending_only=True, page=2, page_size=5)
        self.assertEqual([row["position"] for row in last["rows"]], [17, 18])
        self.assertEqual(last["rows"][0]["cells"], originals[16])
        self.assertEqual(self.get(table_id, pending_only=True, search="客户17")["total"], 1)
        normal = self.get(table_id, page_size=100)
        self.assertEqual([row["id"] for row in normal["rows"]], ids)
        self.assertEqual([row["cells"] for row in normal["rows"]], originals)
        denied = self.client.get(f"/api/v1/customer-tables/{table_id}", headers=self.headers(self.other_id), params={"pending_only": True})
        self.assertEqual(denied.status_code, 404)

    def test_confirm_removes_only_completed_pending_rows_and_clamps_empty_last_page(self):
        table_id, ids, originals = self.seed()
        row_url = f"/api/v1/customer-tables/{table_id}/rows/{ids[1]}"
        response = self.client.patch(row_url, headers=self.headers(self.user_id), json={"confirm_keys": ["phone"]})
        self.assertEqual(response.status_code, 200, response.text)
        first = self.get(table_id, pending_only=True)
        self.assertEqual(first["total"], 7)
        self.assertEqual(first["uncertain_count"], 7)
        self.assertEqual([item["column_key"] for item in first["rows"][0]["uncertain"]], ["email"])
        self.client.patch(row_url, headers=self.headers(self.user_id), json={"confirm_all": True})
        self.assertNotIn(ids[1], [row["id"] for row in self.get(table_id, pending_only=True, page_size=100)["rows"]])
        # Removing the sole remaining second-page row returns page 1, with
        # other pending customers still visible rather than an empty view.
        self.client.patch(f"/api/v1/customer-tables/{table_id}/rows/{ids[17]}", headers=self.headers(self.user_id), json={"confirm_all": True})
        remaining = self.get(table_id, pending_only=True, page=2, page_size=5)
        self.assertEqual((remaining["total"], remaining["page"]), (5, 1))
        done = self.client.post(f"/api/v1/customer-tables/{table_id}/uncertain/confirm-all", headers=self.headers(self.user_id))
        self.assertEqual(done.status_code, 200, done.text)
        empty = self.get(table_id, pending_only=True, page=2)
        self.assertEqual((empty["rows"], empty["total"], empty["page"], empty["uncertain_count"]), ([], 0, 1, 0))
        normal = self.get(table_id, page_size=100)
        self.assertEqual([row["id"] for row in normal["rows"]], ids)
        self.assertEqual([row["cells"] for row in normal["rows"]], originals)
        self.assertEqual([row["original_cells"] for row in normal["rows"]], originals)

    def test_confirming_one_extracted_item_does_not_confirm_other_items_from_same_column(self):
        table_id, ids, _ = self.seed()
        with self.sessions() as db:
            row = db.get(CustomerTableRow, ids[1])
            pending = list(row.uncertain)
            pending.append({"column_key": "phone", "label": "备用电话", "value": "另一个号码", "reason": "需核实", "reviewed": False})
            row.uncertain = pending
            db.commit()
        response = self.client.patch(f"/api/v1/customer-tables/{table_id}/rows/{ids[1]}", headers=self.headers(self.user_id),
                                     json={"confirm_items": [{"column_key": "phone", "label": "客户电话", "value": "号码待补"}]})
        self.assertEqual(response.status_code, 200, response.text)
        still_pending = self.get(table_id, pending_only=True)["rows"][0]["uncertain"]
        self.assertEqual({item["label"] for item in still_pending}, {"备用电话", "邮箱"})


if __name__ == "__main__":
    unittest.main()
