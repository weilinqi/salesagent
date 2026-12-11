"""Exercise the prepared checklist through a text conversation and its final review."""
import json
import os
import tempfile
import unittest
import uuid
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "spin-practice-test-secret-longer-than-thirty-two")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main
from app.core.security import create_access_token
from app.database import Base, get_db
from app.models import CustomerTable, CustomerTableRow, Scenario, User
from app.services.conversation import streaming


class SpinPracticeFlowTests(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        directory = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch.object(main.settings, "PRACTICE_MATERIALS_DIR", Path(directory) / "materials"))
        engine = create_engine("sqlite:///" + str(Path(directory) / "flow.db"),
                               connect_args={"check_same_thread": False})
        stack.callback(engine.dispose)
        Base.metadata.create_all(engine)
        sessions = sessionmaker(bind=engine)
        self.sessions = sessions
        self.user_id, self.scenario_id = str(uuid.uuid4()), str(uuid.uuid4())
        with sessions() as db:
            db.add(User(id=self.user_id, email="flow@example.com", username="flow", hashed_password="unused"))
            db.add(Scenario(id=self.scenario_id, name="客户拜访", type="销售", status="approved"))
            db.commit()

        def database():
            with sessions() as db:
                yield db

        async def reply(*args, **kwargs):
            yield "目前排期最难协调。"

        model = SimpleNamespace(api_key="test", chat_stream=reply, text_to_speech=AsyncMock(return_value=b""))
        self.evaluate = AsyncMock(return_value=json.dumps({
            "overall_score": 30, "situation_score": 8, "problem_score": 8, "implication_score": 7,
            "need_payoff_score": 7, "situation_analysis": "问清了当前做法。", "key_strengths": ["问清现状"],
        }))
        for target, replacement in [
            ("app.database.SessionLocal", sessions),
            ("app.main.SessionLocal", sessions),
            ("app.main.get_minimax_service", lambda: model),
            ("app.services.llm.get_minimax_service", lambda: SimpleNamespace(api_key="")),
            ("app.services.conversation.handler.get_conversation_handler",
             lambda: SimpleNamespace(evaluate_conversation=self.evaluate)),
            ("app.main._init_persona_and_first_message", AsyncMock()),
            ("app.main._schedule_spin_guidance_update", lambda _: None),
            ("app.main._schedule_deal_progress", lambda _: None),
        ]:
            stack.enter_context(patch(target, replacement))
        stack.enter_context(patch.object(streaming, "parallel_context_assembly", AsyncMock(return_value={
            "messages": [], "emotion": "neutral", "voice_modify": {}, "breath_tag": "", "knowledge_refs": [],
        })))
        stack.enter_context(patch.object(streaming, "sentence_to_audio_stream", AsyncMock(return_value=b"")))
        stack.enter_context(patch.dict(main.app.dependency_overrides, {get_db: database}))
        self.client = TestClient(main.app)
        self.client.headers.update({"Authorization": "Bearer " + create_access_token(self.user_id)})
        stack.callback(self.client.close)

    def seed_enrollment_row(self):
        cells = {"家长联系人": "王晨爸爸", "学生姓名": "王晨", "学科": "数学", "年级": "初二",
                 "当前报名状态": "未报名", "已报课程": "无", "报名或续班意向": "暂无报名意向",
                 "学科学习状况": "应用题读题困难", "家长沟通备注": "先参加校内答疑", "联系电话": "表内联系方式"}
        with self.sessions() as db:
            table = CustomerTable(user_id=self.user_id, name="招生跟进示例", row_count=1,
                                  columns=[{"key": k, "label": k, "source_header": k} for k in cells])
            row = CustomerTableRow(table=table, position=0, cells=cells)
            db.add(row)
            db.commit()
            return table.id, row.id

    def test_enrollment_table_to_practice_material(self):
        table, row = self.seed_enrollment_row()
        endpoint = f"/api/v1/customer-tables/{table}/rows/{row}/practice-profile"
        result = self.client.get(endpoint)
        self.assertEqual(result.status_code, 200, result.text)
        p = result.json()["profile"]
        self.assertEqual((p["customer_name"], p["student_name"], p["target"]), ("王晨爸爸", "王晨", "学生家长"))
        self.assertEqual((p["product"], p["enrolled_course"], p["enrollment_intent"]), ("", "无", "暂无报名意向"))
        self.assertEqual((p["needs"], p["history_summary"]), ("应用题读题困难", "先参加校内答疑"))
        self.assertNotIn("表内联系方式", str(p))
        p.update(product="数学学习测评", goal="了解是否愿意参加测评")
        research = AsyncMock(return_value={})
        with patch("app.services.sales_material.research", research):
            public = self.client.post("/api/v1/practice/preparation/background", json={
                "public_only": True, "product": p["product"], "grade": p["grade"], "subject": p["subject"],
                "target": p["customer_name"], "needs": p["history_summary"]}).json()
        research.assert_awaited_once_with("", p["product"], "数学", "初二", "full", "", "", "", "", school="", admissions=True)
        topics_url = "/api/v1/practice/preparation/topics"
        self.assertEqual(self.client.post(topics_url, json={"profile": {**p, "grade": "高三"},
                                                           "background": public}).status_code, 422)
        preview = self.client.post(topics_url, json={"profile": p, "background": public})
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertIn("初二", str(preview.json()["topics"]))
        from app.services.preparation import build_prepared_persona
        self.assertIn("先参加校内答疑", build_prepared_persona(p)["background"])
        start = self.client.post("/api/v1/practice/sessions", json={
            "scenario_id": self.scenario_id, "prepared_topics": preview.json()["topics"],
            "role_config": {"position_level": "middle", "personality": "rational", "decision_style": "analytical"},
            "customer_context": {"preparation": p, "preparation_background": public}})
        self.assertEqual(start.status_code, 200, start.text)
        url = f"/api/v1/practice/sessions/{start.json()['session_id']}/preparation/material.pdf"
        first = self.client.get(url)
        self.assertEqual(first.status_code, 200)
        self.assertTrue(first.content.startswith(b"%PDF"))
        with patch("app.api.v1.practice.render_material", side_effect=AssertionError("duplicate render")):
            self.assertEqual(self.client.get(url).content, first.content)

    def test_direct_start_generates_once_without_preview(self):
        base = "/api/v1/practice"
        response = self.client.post(base + "/sessions", json={
            "scenario_id": self.scenario_id,
            "role_config": {"position_level": "middle", "personality": "rational", "decision_style": "analytical"},
            "customer_context": {"training_mode": "rejection", "preparation": {
                "product": "设备维护", "target": "工厂经理", "goal": "了解拒绝原因",
            }},
        })
        self.assertEqual(response.status_code, 200, response.text)
        url = f"{base}/sessions/{response.json()['session_id']}/topics"
        self.assertEqual(self.client.get(url).json()["total"], 0)
        initial = self.client.post(url + "/generate").json()
        self.assertTrue(initial["generated"])
        self.assertEqual({topic["stage"] for topic in initial["topics"]}, set("SPIN"))
        self.assertEqual(self.client.post(url + "/generate").json()["topics"], initial["topics"])

    def test_saved_duplicate_questions_share_completion_on_resume(self):
        from app.models.practice import PracticeTopic
        base = "/api/v1/practice"
        session = self.client.post(base + "/sessions", json={
            "scenario_id": self.scenario_id,
            "role_config": {"position_level": "middle", "personality": "rational", "decision_style": "analytical"},
        }).json()["session_id"]
        with self.sessions() as db:
            for index, question in enumerate(["哪部分最困难？", "哪部分最困难?"]):
                db.add(PracticeTopic(session_id=session, sort_order=index, code=f"custom_{index}",
                                     question=question, answered=bool(index)))
            db.commit()
        url = f"{base}/sessions/{session}/topics"
        data = self.client.get(url).json()
        self.assertEqual(data["total"], 1)
        only = data["topics"][0]
        self.assertTrue(only["answered"])
        self.client.patch(f"{base}/topics/{only['id']}", json={"answered": False}).raise_for_status()
        self.assertFalse(self.client.post(url + "/generate").json()["topics"][0]["answered"])

    def test_preview_chat_resume_finish_and_export(self):
        base = "/api/v1/practice"
        profile = {"product": "排期软件", "target": "生产经理", "goal": "预约演示", "scale": "200 人"}
        background = {"search_key": "\n排期软件\n\n生产经理"}
        material = {"profile": profile, "background": background}
        response = self.client.post(base + "/preparation/topics", json=material)
        self.assertEqual(response.status_code, 200, response.text)
        topics = response.json()["topics"]
        self.assertEqual({topic["stage"] for topic in topics}, set("SPIN"))
        response = self.client.post(base + "/sessions", json={
            "scenario_id": self.scenario_id,
            "role_config": {"position_level": "middle", "personality": "rational", "decision_style": "analytical"},
            "customer_context": {"preparation": profile}, "prepared_topics": topics,
        })
        self.assertEqual(response.status_code, 200, response.text)
        session_id = response.json()["session_id"]
        url = f"{base}/sessions/{session_id}"
        material_saved = self.client.post(url + "/preparation/material", json=material)
        self.assertEqual(material_saved.status_code, 200, material_saved.text)
        self.assertTrue(self.client.get(url + "/preparation/material.pdf").content.startswith(b"%PDF"))
        with patch("app.api.v1.practice.prepare_topics", side_effect=AssertionError("duplicate generation")):
            saved = self.client.post(url + "/topics/generate").json()["topics"]
        self.assertEqual([t["question"] for t in saved], [t["question"] for t in topics])
        with self.client.websocket_connect("/ws/practice/" + session_id,
                                          subprotocols=["salesagent", "bearer." + create_access_token(self.user_id)]) as ws:
            ws.send_json({"type": "user_message", "content": saved[0]["question"], "id": "turn-1"})
            while True:
                event = ws.receive_json()
                if event["type"] == "ai_streaming_end":
                    self.assertIn("排期", event["content"])
                    break
                self.assertNotIn(event["type"], ("error", "ai_streaming_error"))
        messages = self.client.get(url + "/messages").json()
        self.assertEqual([m["role"] for m in messages], ["user", "ai"])
        self.assertEqual(messages[0]["content"], topics[0]["question"])
        self.assertEqual(self.client.patch(f"{base}/topics/{saved[0]['id']}", json={"answered": True}).status_code, 200)
        self.assertTrue(self.client.get(url + "/topics").json()["topics"][0]["answered"])
        self.assertEqual(self.client.post(url + "/end").json()["overall_score"], 75)
        summary = self.client.get(url + "/summary").json()
        stats = self.client.get("/api/v1/users/me/stats").json()
        self.assertEqual(stats["average_scores"]["opening"], 80)
        self.assertEqual(stats["display_scores"]["opening"], 8)
        history = self.client.get(base + "/sessions-list").json()
        self.assertEqual(history["data"][0]["score"], 75)
        self.assertEqual(summary["situation"]["analysis"], "问清了当前做法。")
        self.assertEqual(self.client.get(url).json()["status"], "completed")
        pdf = self.client.get(url + "/report/pdf")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.evaluate.assert_awaited_once()
