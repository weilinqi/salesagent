"""
SalesAgent Application Entry Point
"""
import os
import re
import json
import time
import base64
import asyncio
import logging
import ssl
import uuid
import wave
import io
from pathlib import Path
import websockets
from datetime import datetime
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from contextlib import asynccontextmanager
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

# 配置 logging 显示 INFO（默认 WARNING 会吞掉 scheduler/cron 日志）
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("salesagent.scheduler")
from pydantic import BaseModel
from typing import List, Dict, Optional

from app.config import settings
from app.api.v1 import router as api_v1_router
from app.websocket.manager import manager, session_manager, ConversationState
from app.database import engine, Base, SessionLocal
from app.models.practice import PracticeMessage, PracticeSession, Scenario
from app.models.user import User
from app.core.security import get_current_user, get_user_id_from_token
from app.services.audio.files import convert_audio_to_pcm, purge_debug_audio
from sqlalchemy import text
from app.services.llm import get_minimax_service
from app.services.voice_selection import resolve_voice
from app.services.knowledge.service import get_knowledge_service
from app.services.audio.backchannel import backchannel_manager

# Tables are initialized during startup, never as a side effect of importing a module.

scheduler = AsyncIOScheduler(timezone="Asia/Shanghai")


async def _daily_brief_push():
    """每日 8:30 UTC 跑一遍：所有活跃用户的订阅 → 抓真实新闻 → 推送通知。"""
    from app.database import SessionLocal
    from app.models import User, Notification, IndustryBrief
    from app.services.real_brief import generate_real_brief
    from datetime import datetime as _dt

    db = SessionLocal()
    try:
        users = db.query(User).filter(User.brief_subscriptions.isnot(None)).all()
        logger.info(f"[cron] daily brief push: {len(users)} users")
        for u in users:
            if not u.brief_subscriptions:
                continue
            created = 0
            for sub in u.brief_subscriptions:
                industry = sub.get("industry", "通用")
                keywords = sub.get("keywords", "")
                try:
                    data = await generate_real_brief(
                        industry=industry, keywords=keywords, max_news=8, hours=48,
                    )
                    if data.get("news_count", 0) == 0:
                        continue
                    brief = IndustryBrief(
                        title=data["title"],
                        industry=industry,
                        keywords=keywords,
                        summary=data.get("summary", ""),
                        items=data.get("items", []),
                        key_takeaways=data.get("key_takeaways", []),
                        news_count=data.get("news_count", 0),
                        brief_date=_dt.utcnow(),
                        status="ready",
                        generated_by=u.id,
                    )
                    db.add(brief)
                    db.flush()
                    created += 1
                except Exception as e:
                    logger.warning(f"[cron] {u.id}/{industry} failed: {e}")
                    continue

            if created > 0:
                notif = Notification(
                    user_id=u.id,
                    type="brief_ready",
                    title=f"📰 今日 {created} 份行业简报已生成",
                    body=f"点击查看 {u.brief_subscriptions[0].get('industry', '')} 等行业今日动态",
                    link="/briefs",
                )
                db.add(notif)
                db.commit()
                logger.info(f"[cron] user {u.id} ({u.email}) got {created} briefs")
            else:
                db.rollback()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    from app.api.v1.knowledge import recover_interrupted_ingestions
    recover_interrupted_ingestions()
    debug_dir = Path(__file__).resolve().parent / "data" / "asr_debug"
    purge_debug_audio(debug_dir, settings.AUDIO_DEBUG_RETENTION_HOURS)
    if settings.ENABLE_SCHEDULER:
        scheduler.add_job(_daily_brief_push, trigger=CronTrigger(hour=8, minute=30, timezone="Asia/Shanghai"),
                          id="daily_brief_push", replace_existing=True, max_instances=1)
        scheduler.add_job(lambda: purge_debug_audio(debug_dir, settings.AUDIO_DEBUG_RETENTION_HOURS),
                          trigger="interval", hours=1, id="audio_debug_cleanup", replace_existing=True)
        scheduler.start()
    tasks = []
    if settings.ENABLE_MODEL_WARMUP:
        def warm_embedding():
            from app.services.knowledge.embedding import get_embedding_model
            get_embedding_model().embed_query("warmup")
        def warm_whisper():
            import faster_whisper
        async def warmup(function):
            try:
                await asyncio.to_thread(function)
            except Exception:
                logger.warning("Optional model warmup failed; model will load on demand")
        tasks = [asyncio.create_task(warmup(warm_embedding)), asyncio.create_task(warmup(warm_whisper))]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if scheduler.running:
            scheduler.shutdown(wait=False)


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="AI Sales Agent - 话术对练、行业简报、SPIN拜访准备、PPT生成、商务文件",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API v1 router
app.include_router(api_v1_router, prefix="/api/v1")


# =============================================================================
# Health endpoints
# =============================================================================

@app.get("/")
async def root():
    """Health check endpoint"""
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "healthy"
    }


@app.get("/health")
async def health_check():
    """Health check"""
    return {"status": "ok"}


@app.get("/ready")
async def readiness_check():
    """Local readiness only: does not call AI providers or download models."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(status_code=503, content={"status": "not_ready", "database": "unavailable"})
    knowledge_root = settings.KNOWLEDGE_DATA_DIR
    return {"status": "ready", "database": "ok",
            "knowledge_directory": "configured" if knowledge_root.is_dir() else "missing",
            "ai_provider": "configured" if settings.MINIMAX_API_KEY else "not_configured",
            "external_services": "not_checked"}


# =============================================================================
# WebSocket helpers (module-level, no nested functions)
# =============================================================================

async def safe_send_message(session_id: str, message: dict) -> bool:
    """Send a JSON message; swallow errors if WS is already closed."""
    try:
        await manager.send_message(session_id, message)
        return True
    except Exception:
        return False


async def safe_send_status(session_id: str, state, metadata: dict = None) -> None:
    """Send a status update; swallow errors if WS is already closed."""
    try:
        await manager.send_status(session_id, state, metadata)
    except Exception:
        pass


def save_message_to_db(session_id: str, role: str, content: str,
                       audio_bytes: bytes = None, audio_mime: str = None,
                       message_id: str = None) -> Optional[str]:
    """Persist a chat message and its optional replayable audio file."""
    db = None
    audio_path = None
    try:
        db = SessionLocal()
        message = (db.query(PracticeMessage).filter(
            PracticeMessage.id == message_id,
            PracticeMessage.session_id == session_id,
        ).first() if message_id else None)
        if message is None:
            message = PracticeMessage(id=message_id or str(uuid.uuid4()), session_id=session_id,
                                      role=role, content=content)
            db.add(message)
        else:
            message.content = content
        if audio_bytes:
            extension = {
                "audio/webm": "webm", "audio/ogg": "ogg", "audio/wav": "wav",
                "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/mp4": "m4a",
                "audio/x-m4a": "m4a",
            }.get((audio_mime or "").split(";", 1)[0].strip().lower())
            if extension:
                session_directory = str(uuid.UUID(session_id))
                audio_root = Path(settings.PRACTICE_AUDIO_DIR).resolve()
                audio_path = audio_root / session_directory / f"{message.id}.{extension}"
                audio_path.parent.mkdir(parents=True, exist_ok=True)
                audio_path.write_bytes(audio_bytes)
                message.audio_url = audio_path.relative_to(audio_root).as_posix()
        db.commit()
        return message.id
    except Exception as e:
        print(f"[DB] Failed to save message: {e}")
        if audio_path is not None:
            try:
                audio_path.unlink(missing_ok=True)
            except OSError:
                pass
        return None
    finally:
        if db is not None:
            db.close()


async def send_ai_audio(websocket, session_id: str, text: str,
                         emotion: str = "neutral", voice_modify: dict = None,
                         voice: str = "male-qn-qingse") -> None:
    """Generate TTS audio for an AI response and send it as binary."""
    minimax = get_minimax_service()
    try:
        audio_bytes = await minimax.text_to_speech(
            text=text,
            model="speech-2.8-hd",
            voice=voice,
            speed=1.0,
            volume=1.0,
            pitch=1.0,
            format="mp3",
            emotion=emotion,
            voice_modify=voice_modify
        )
        await manager.send_audio_chunk(session_id, audio_bytes)
    except Exception as e:
        print(f"[TTS] Failed to send audio: {e}")


# =============================================================================
# LLM-backed helpers
# =============================================================================

async def generate_persona_for_session(scenario_name: str, role_config: dict) -> dict:
    """Generate a concrete customer persona using LLM. Falls back to a
    hard-coded persona on failure.
    """
    from app.services.conversation.persona_generator import generate_persona
    return await generate_persona(
        scenario_name=scenario_name,
        role_config=role_config
    )


async def generate_opening_message(scenario_name: str, scenario_id: str,
                                   role_config: dict,
                                   persona: Optional[dict] = None) -> str:
    from app.services.conversation.customer_voice import generate_customer_opening
    from app.services.llm import get_minimax_service
    return await generate_customer_opening(persona, get_minimax_service().chat)


# =============================================================================
# User message processing (background task)
# =============================================================================

async def _safe_update_spin_guidance(session_id: str, context: Optional[list[dict]] = None) -> None:
    started_at = time.perf_counter()
    context = context if context is not None else session_manager.get_context(session_id)
    latest_reply = next((row for row in reversed(context)
                         if row.get("role") in ("ai", "assistant")), {})
    reply_id = latest_reply.get("id", "")
    try:
        await manager.send_message(session_id, {
            "type": "spin_guidance_status", "data": {"status": "updating", "reply_id": reply_id}
        })
        from app.services.conversation.spin_guidance import update_guidance
        try:
            update = update_guidance(session_id, context)
        except TypeError:
            update = update_guidance(session_id)
        guidance = await asyncio.wait_for(update, timeout=12)
        if not guidance:
            raise RuntimeError("empty_result")
        duration_ms = round((time.perf_counter() - started_at) * 1000)
        await manager.send_message(session_id, {
            "type": "spin_guidance_status",
            "data": {"status": "updated", "reply_id": reply_id, "duration_ms": duration_ms},
        })
    except asyncio.TimeoutError as error:
        logger.warning("SPIN guidance update timed out for session")
        duration_ms = round((time.perf_counter() - started_at) * 1000)
        await manager.send_message(session_id, {
            "type": "spin_guidance_status",
            "data": {"status": "error", "reply_id": reply_id, "reason": "timeout", "duration_ms": duration_ms},
        })
    except Exception as error:
        logger.exception("SPIN guidance agent unavailable")
        duration_ms = round((time.perf_counter() - started_at) * 1000)
        await manager.send_message(session_id, {
            "type": "spin_guidance_status",
            "data": {
                "status": "error",
                "reply_id": reply_id,
                "reason": "empty_result" if str(error) == "empty_result" else type(error).__name__,
                "http_status": getattr(error, "http_status", None),
                "duration_ms": duration_ms,
            },
        })


def _schedule_spin_guidance_update(session_id: str) -> Optional[asyncio.Task]:
    """Keep only the newest pending analysis for a session to avoid stale/racing updates."""
    context = session_manager.get_context(session_id)
    last_reply = next((i for i in reversed(range(len(context)))
                       if context[i]["role"] in ("ai", "assistant")), None)
    if last_reply is None or not context[last_reply].get("id"):
        return None
    snapshot = [row.copy() for row in context[:last_reply + 1]]
    tasks = getattr(manager, "_spin_guidance_tasks", None)
    if not isinstance(tasks, dict):
        manager._spin_guidance_tasks = tasks = {}

    previous = tasks.get(session_id)
    if previous and not previous.done():
        previous.cancel()

    task = asyncio.create_task(_safe_update_spin_guidance(session_id, snapshot))
    tasks[session_id] = task

    def discard_finished(completed: asyncio.Task) -> None:
        if tasks.get(session_id) is completed:
            tasks.pop(session_id, None)

    task.add_done_callback(discard_finished)
    return task


async def _safe_update_deal_progress(session_id: str) -> None:
    """对练推进分析的安全壳：失败只记日志，绝不影响对话本身。"""
    try:
        from app.services.conversation.deal_graph import analyze_session
        await asyncio.wait_for(analyze_session(session_id), timeout=40)
    except asyncio.CancelledError:
        raise
    except asyncio.TimeoutError:
        logger.warning("deal progress analysis timed out")
    except Exception:
        logger.exception("deal progress analysis failed")


def _schedule_deal_progress(session_id: str) -> asyncio.Task:
    """同一会话只保留最新一次推进分析，避免旧的覆盖新的。"""
    tasks = getattr(manager, "_deal_tasks", None)
    if not isinstance(tasks, dict):
        manager._deal_tasks = tasks = {}

    previous = tasks.get(session_id)
    if previous and not previous.done():
        previous.cancel()

    task = asyncio.create_task(_safe_update_deal_progress(session_id))
    tasks[session_id] = task

    def discard_finished(completed: asyncio.Task) -> None:
        if tasks.get(session_id) is completed:
            tasks.pop(session_id, None)

    task.add_done_callback(discard_finished)
    return task


async def _transcribe_voice_turn(audio_data: bytes, audio_mime: str) -> str:
    """Transcribe a realtime voice turn so coaching sees the same text as typed turns."""
    minimax = get_minimax_service()
    try:
        text = await asyncio.wait_for(
            minimax.speech_to_text_realtime(audio_data, audio_mime=audio_mime), timeout=6.0
        )
        if text and text.strip():
            return text.strip()
    except Exception as error:
        logger.info("Realtime voice transcript unavailable (%s); trying fallback", type(error).__name__)
    try:
        text = await asyncio.wait_for(
            minimax.speech_to_text(audio_data, audio_mime=audio_mime), timeout=8.0
        )
        if text and text.strip():
            return text.strip()
    except Exception as error:
        logger.info("Cloud voice transcript unavailable (%s); trying local fallback", type(error).__name__)
    try:
        text = await asyncio.wait_for(
            minimax.speech_to_text_local(audio_data, audio_mime=audio_mime), timeout=25.0
        )
        return text.strip() if text else ""
    except Exception as error:
        logger.warning("Voice transcript unavailable (%s)", type(error).__name__)
        return ""

async def process_user_message(websocket, session_id: str, content: str,
                              audio_data: str = None,
                              audio_mime: str = None,
                              client_id: str = None) -> None:
    """Process a user message: ASR (optional) → LLM (with persona) → TTS → send.

    Args:
        content: User-typed text (used as fallback if ASR fails).
        audio_data: Base64-encoded recorded audio (webm/opus from browser).
        client_id: Optional id of the local user message, so the frontend can
            match the ASR ack to its placeholder bubble.
    """
    minimax = get_minimax_service()
    await safe_send_status(session_id, ConversationState.PROCESSING)

    # ASR: transcribe audio if provided.
    # Strategy (in order of accuracy):
    #   1. MiniMax Realtime WebSocket API (asr-01 model) — most accurate
    #   2. MiniMax cloud REST ASR (currently 404 on this key)
    #   3. Local faster-whisper (small) — offline fallback
    user_text = content
    asr_ok = False
    user_audio_bytes = None
    if audio_data:
        try:
            audio_bytes = base64.b64decode(audio_data)
            user_audio_bytes = audio_bytes
            mime = audio_mime or "audio/webm"
            print(f"[ASR] decoding {len(audio_bytes)} bytes, mime={mime}")
            est_seconds = len(audio_bytes) / 32000
            print(f"[ASR] est_duration={est_seconds:.1f}s")
            transcribed = ""
            # Path 1: MiniMax Realtime API (best accuracy)
            try:
                # 加 timeout：Realtime API 偶尔 hang，必须 fallback
                transcribed = await asyncio.wait_for(
                    minimax.speech_to_text_realtime(audio_bytes, audio_mime=mime),
                    timeout=5.0,
                )
                print(f"[ASR] realtime result: {transcribed!r}")
            except Exception as rt_err:
                print(f"[ASR] realtime failed: {rt_err}")
            # Path 2: Cloud REST (if realtime returned empty or failed)
            if not transcribed or not transcribed.strip():
                try:
                    transcribed = await minimax.speech_to_text(
                        audio_bytes, audio_mime=mime
                    )
                    print(f"[ASR] cloud result: {transcribed!r}")
                except Exception as cloud_err:
                    print(f"[ASR] cloud failed: {cloud_err}")
            # Path 3: Local faster-whisper (last resort)
            if not transcribed or not transcribed.strip():
                print("[ASR] falling back to local faster-whisper")
                transcribed = await minimax.speech_to_text_local(
                    audio_bytes, audio_mime=mime
                )
                print(f"[ASR] local result: {transcribed!r}")
            if transcribed and transcribed.strip():
                user_text = transcribed.strip()
                asr_ok = True
            else:
                print(f"[ASR] no transcript — sending 'didn't hear' notice")
                user_text = "[系统：没听清你刚才说的内容，请重新说一遍或改用文字输入]"
        except Exception as e:
            print(f"[ASR] error: {e}")
            user_text = "[系统：语音识别出错，请重新说一遍或改用文字输入]"

    # Echo back what we understood the user said so the frontend can replace
    # any placeholder text with the canonical ASR transcript.
    if client_id:
        await safe_send_message(session_id, {
            "type": "user_message_ack",
            "id": client_id,
            "asr_text": user_text,
            "asr_ok": asr_ok,
            "timestamp": datetime.utcnow().isoformat()
        })

    session_manager.add_message(session_id, "user", user_text)
    save_message_to_db(session_id, "user", user_text, user_audio_bytes, audio_mime)

    if not minimax.api_key:
        await _send_mock_response(session_id, "抱歉，我现在无法回答。请确保API密钥已正确配置。")
        return

    # Build context
    context = session_manager.get_context(session_id)
    session_info = session_manager.get_session_info(session_id) or {}
    role_config = session_info.get("role_config", {})
    persona = session_info.get("persona")
    # 销售员自填的练习档案（注入到 LLM prompt，让 AI 客户"看人下菜碟"）
    user_context = session_info.get("user_context")

    personality_map = {
        "rational": "analytical", "emotional": "expressive",
        "hesitant": "amiable", "decisive": "assertive"
    }
    customer_type = personality_map.get(
        role_config.get("personality", "decisive"), "assertive"
    )
    scenario = session_info.get("scenario_id", "general")

    conversation_history = context[-10:]
    for msg in conversation_history:
        if msg.get("role") == "ai":
            msg["role"] = "assistant"

    try:
        from app.services.conversation.handler import get_conversation_handler
        from app.services.conversation.streaming import stream_pipeline
        handler = get_conversation_handler()
        print(f"[STREAM] starting pipeline for {session_id}, text_len={len(user_text)}")

        # === 流式 pipeline（Day 1 改进）===
        # LLM stream + 句子级 TTS 推送，目标首响 1.5-2s
        async def ws_send_json(d):
            await safe_send_message(session_id, d)

        async def ws_send_binary(b: bytes):
            try:
                await manager.send_audio_chunk(session_id, b)
            except Exception as e:
                print(f"[STREAM] send_audio_chunk error: {e}")

        result = await stream_pipeline(
            websocket_send=ws_send_json,
            websocket_send_binary=ws_send_binary,
            session_id=session_id,
            user_text=user_text,
            user_audio_data=audio_data,
            user_audio_mime=audio_mime,
            client_id=client_id,
            minimax=minimax,
            handler=handler,
            persona=persona,
            user_context=user_context,
        )

        full_response = result.get("full_response", "")
        ai_audio_data = result.get("audio_data") or ""
        refs = result.get("knowledge_refs", [])
        if refs:
            if not hasattr(manager, '_knowledge_refs'):
                manager._knowledge_refs = {}
            manager._knowledge_refs.setdefault(session_id, []).extend(refs)
        if full_response:
            reply_id = result.get("message_id") or str(uuid.uuid4())
            session_manager.add_message(session_id, "ai", full_response, reply_id)
            try:
                ai_audio_bytes = base64.b64decode(ai_audio_data) if ai_audio_data else None
            except (ValueError, TypeError):
                ai_audio_bytes = None
            save_message_to_db(session_id, "ai", full_response, ai_audio_bytes, "audio/mpeg", reply_id)
            _schedule_spin_guidance_update(session_id)
            _schedule_deal_progress(session_id)
        await _maybe_transition_phase(session_id)
    except Exception as e:
        print(f"[LLM] error: {e}")
        import traceback
        traceback.print_exc()
        await _send_mock_response(session_id, "抱歉，我现在无法回答。请确保API密钥已正确配置。")


async def _send_mock_response(session_id: str, content: str) -> None:
    """Send a fallback AI response when LLM is unavailable."""
    session_manager.add_message(session_id, "system", content)
    save_message_to_db(session_id, "system", content)
    await safe_send_message(session_id, {
        "type": "ai_message",
        "id": str(uuid.uuid4()),
        "data": {"guidance_expected": False},
        "content": content,
        "audio_data": "",
        "timestamp": datetime.utcnow().isoformat()
    })
    await safe_send_status(session_id, ConversationState.IDLE)


async def _maybe_transition_phase(session_id: str) -> None:
    """阶段推进已改由对练推进模型（deal_graph）负责。

    历史上这里按消息数 (3/6/9/12) 强行切 SPIN 阶段，导致销售员聊到一半
    被"赶"到下一阶段。现在阶段由 ``services/conversation/deal_state``
    按"信息是否收集到 + 是否已介绍课程 + 是否已处理异议"判定，
    门槛满足才推进、每轮最多前进一阶、且允许跳过没发生的异议阶段，
    因此这里不再做任何硬切。保留函数只为兼容旧调用方。
    """
    return


# =============================================================================
# First-message flow (background task)
# =============================================================================

async def _init_persona_and_first_message(websocket, session_id: str,
                                           scenario_name: str, scenario_id: str,
                                           role_config: dict) -> None:
    """Generate persona + opening message + TTS audio in background.

    If the session has an investigation_result (from SPIN pre-visit), use that
    as the persona directly instead of re-generating via LLM. This preserves
    the user's real-world research (e.g. 黄仁勋@NVIDIA).
    """
    try:
        # Check for pre-existing investigation_result (from SPIN flow)
        session_info = session_manager.get_session_info(session_id) or {}
        investigation_result = session_info.get("investigation_result")
        from app.services.preparation import restore_prepared_persona
        persona = restore_prepared_persona(session_info.get('customer_context'), session_info.get('persona'))
        prepared = (session_info.get("customer_context") or {}).get("preparation")
        if not persona and prepared:
            from app.services.preparation import build_prepared_persona
            persona = build_prepared_persona(prepared, (session_info.get("customer_context") or {}).get("preparation_background"))
        elif not persona and investigation_result and investigation_result.get("name"):
            # Convert investigation_result to persona shape. Pull every field
            # the SPIN investigation endpoint returned so the LLM has full
            # context for role-playing (recent_news, media_reports, etc).
            ir = investigation_result
            recent_news = ir.get("recent_news") or ir.get("recent_activities") or []
            if isinstance(recent_news, str):
                recent_news = [recent_news]
            extra = ir.get("extra_info") or {}
            extra_lines = []
            if extra.get("leader_info"):
                extra_lines.append(f"高管/创始人信息：{extra['leader_info']}")
            if extra.get("media_reports"):
                mr = extra["media_reports"]
                if isinstance(mr, list):
                    extra_lines.append("媒体报道：" + "；".join(mr[:3]))
                else:
                    extra_lines.append(f"媒体报道：{mr}")
            if extra.get("funding_status"):
                extra_lines.append(f"融资/财务：{extra['funding_status']}")
            competitors = ir.get("competitors") or []
            background_full = ir.get("background", "")
            if competitors:
                background_full += "\n\n主要竞品：" + "、".join(competitors[:5])
            if extra_lines:
                background_full += "\n\n" + "\n".join(extra_lines)

            # Try to derive a more specific speaking_style by mapping the
            # person's title and seniority. For C-level executives we use a
            # sharp/exacting style; otherwise neutral.
            title = (ir.get("title", "") or "").lower()
            is_executive = any(kw in title for kw in [
                "ceo", "cto", "cfo", "总裁", "总监", "vp", "创始人", "founder", "chief"
            ])
            personality_picked = role_config.get("personality", "rational")
            personality_to_speaking_style = {
                "rational": "语气直接、逻辑清晰，会先质疑方案的逻辑链再决定是否接受。常用'等等'、'我想问一下'、'挺有意思的'这类口头禅。",
                "emotional": "语气温暖、有热情，会表达自己的兴奋或不满，会主动分享个人经历。常用'说实话'、'我跟你说'这类开场。",
                "hesitant": "语气谨慎、会有保留，会反复确认细节。常用'你确定吗'、'这个我得想想'。",
                "decisive": "语气干脆、决断快，会直入主题追问重点。常用'直接说'、'重点是'、'我要的是'。"
            }
            base_style = personality_to_speaking_style.get(personality_picked, personality_to_speaking_style["rational"])
            if is_executive:
                speaking_style = (
                    f"{base_style} 作为企业高管，会从战略层面和成本角度审视每个提议。"
                    f"喜欢反问，喜欢用'我们公司'/'我们团队'/'我们这个领域'的视角，"
                    f"会主动提到自己公司的产品、技术路线、合作伙伴生态。"
                )
            else:
                speaking_style = base_style

            persona = {
                "name": ir.get("name", ""),
                "gender": ir.get("gender", ""),
                "age_range": ir.get("age_range", ""),
                "title": ir.get("title", ""),
                "company": ir.get("company", ""),
                "industry": ir.get("industry", ""),
                "company_size": ir.get("company_size", ""),
                "background": background_full,
                "current_situation": ir.get("current_situation", ""),
                "pain_points": ir.get("potential_pains") or [],
                "concerns": ir.get("concerns") or [],
                "personality_traits": ir.get("personality_traits", ""),
                "speaking_style": speaking_style,
                "scenario_context": f"销售主动联系{ir.get('name', '客户')}讨论{scenario_name}相关业务",
                "recent_activities": "; ".join(recent_news[:5]) if recent_news else ""
            }
            print(f"[WS] Using investigation_result as persona: {persona.get('name')} - {persona.get('title')}@{persona.get('company')}")
        elif not persona:
            print(f"[WS] Generating persona for {session_id}...")
            persona = await generate_persona_for_session(scenario_name, role_config)
            print(f"[WS] Persona ready: {persona.get('name')} - {persona.get('title')}@{persona.get('company')}")

        training_mode = (session_info.get('customer_context') or {}).get('training_mode')
        if training_mode and training_mode != 'full':
            persona['training_mode'] = training_mode
        session_manager.update_session_field(session_id, "persona", persona)
        # Save the generated persona in the existing JSON snapshot so restart or
        # another browser does not generate a different customer for this session.
        with SessionLocal() as db:
            persisted = db.get(PracticeSession, session_id)
            if persisted is not None:
                persisted.role_config = {**(persisted.role_config or {}), '__persona': persona}
                db.commit()

        first_text = await generate_opening_message(
            scenario_name=scenario_name,
            scenario_id=scenario_id,
            role_config=role_config,
            persona=persona
        )
        print(f"[WS] First message: {first_text}")

        # Add breath tags based on customer personality so TTS reads natural emotion
        try:
            from app.services.conversation.handler import add_breath_tags_to_response, detect_emotion
            # Map role_config.personality to emotion
            personality_to_emotion = {
                "rational": "neutral", "emotional": "happy",
                "hesitant": "fearful", "decisive": "angry",
            }
            opening_emotion = personality_to_emotion.get(
                role_config.get("personality", "rational"), "neutral"
            )
            print(f"[WS] DEBUG: calling add_breath_tags with emotion={opening_emotion}, text_len={len(first_text)}")
            first_text_with_tags = add_breath_tags_to_response(first_text, opening_emotion)
            print(f"[WS] First message with tags: {first_text_with_tags}")
        except Exception as e:
            import traceback
            print(f"[WS] Failed to add breath tags: {e}")
            traceback.print_exc()
            first_text_with_tags = first_text

        first_msg_id = _opening_message_id(session_id)
        session_manager.add_message(session_id, "ai", first_text_with_tags, first_msg_id)
        save_message_to_db(session_id, "ai", first_text_with_tags, message_id=first_msg_id)

        await safe_send_message(session_id, {
            "type": "ai_message",
            "id": first_msg_id,
            "content": first_text_with_tags,
            "audio_data": "",
            "persona": persona,
            "timestamp": datetime.utcnow().isoformat()
        })

        _schedule_spin_guidance_update(session_id)
        # Background TTS - send audio update later (use tagged text so TTS reads emotion)
        try:
            minimax = get_minimax_service()
            # opening_emotion is computed earlier (line ~590) from personality.
            # Pass it to TTS so the opening audio reflects the customer's mood.
            audio_bytes = await minimax.text_to_speech(
                text=first_text_with_tags,
                model="speech-2.8-hd",
                voice=resolve_voice(role_config, session_info.get("customer_context")),
                speed=1.0,
                volume=1.0,
                pitch=1.0,
                format="mp3",
                emotion=opening_emotion,
                voice_modify=None,
            )
            save_message_to_db(session_id, "ai", first_text_with_tags,
                               audio_bytes, "audio/mpeg", first_msg_id)
            await safe_send_message(session_id, {
                "type": "ai_message_audio",
                "id": first_msg_id,
                "audio_data": base64.b64encode(audio_bytes).decode()
            })
            print(f"[WS] First message audio sent: {len(audio_bytes)} bytes")
        except Exception as tts_err:
            print(f"[WS] First message TTS failed: {tts_err}")
    except Exception as e:
        print(f"[WS] Persona/first_message generation failed: {e}")
        import traceback
        traceback.print_exc()
        first_msg_id = _opening_message_id(session_id)
        content = "嗯...你稍等一下。"
        session_manager.add_message(session_id, "ai", content, first_msg_id)
        save_message_to_db(session_id, "ai", content, message_id=first_msg_id)
        await safe_send_message(session_id, {
            "type": "ai_message",
            "id": first_msg_id,
            "content": content,
            "audio_data": "",
            "timestamp": datetime.utcnow().isoformat()
        })
        _schedule_spin_guidance_update(session_id)


def _opening_message_id(session_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"practice/{session_id}/opening"))


# =============================================================================
# WebSocket endpoint
# =============================================================================

@app.websocket("/ws/practice/{session_id}")
async def practice_websocket(websocket: WebSocket, session_id: str):
    """WebSocket endpoint for practice chat sessions.

    Flow:
    1. Accept connection, send "preparing" status
    2. Load or create session, fire-and-forget persona + opening message
    3. Send immediate fallback message so the UI has something to show
    4. Enter receive loop and dispatch incoming client messages
    """
    header = websocket.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else None
    if not header:
        tokens = [protocol[7:] for protocol in websocket.scope.get("subprotocols", [])
                  if protocol.startswith("bearer.")]
        token = tokens[0] if len(tokens) == 1 else None
    origin = websocket.headers.get("origin")
    from app.core.websocket_origin import allowed_websocket_origin
    if origin and not allowed_websocket_origin(origin, settings.CORS_ORIGINS, settings.ENVIRONMENT):
        await websocket.close(code=1008, reason="Origin not allowed")
        return
    user_id = get_user_id_from_token(token) if token else None
    if not user_id:
        await websocket.close(code=1008, reason="Authentication required")
        return
    with SessionLocal() as db:
        user = db.get(User, user_id)
        persisted = db.get(PracticeSession, session_id)
        if not user or not user.is_active or not persisted or persisted.user_id != user.id or persisted.status != "active":
            await websocket.close(code=1008, reason="Session access denied")
            return
        role_config = persisted.role_config or {}
        scenario_id = persisted.scenario_id or ""
        customer_context = persisted.customer_context
        investigation_result = persisted.investigation_result
        user_context = persisted.user_context
        scenario = db.get(Scenario, scenario_id) if scenario_id else None
        scenario_name = scenario.name if scenario else "AI客户"
        saved_phase = persisted.current_phase or 'opening'
        # Older preparation schemas dropped customer_name. Recover only from
        # this user's stable table/row reference, never from the receptionist.
        prepared = (customer_context or {}).get('preparation')
        source = (user_context or {}).get('follow_up_source') or {}
        if prepared and not prepared.get('customer_name') and source.get('tableId') and source.get('rowId'):
            from app.models.customer_table import CustomerTable, CustomerTableRow
            from app.services.sales_participants import customer_name_from_columns
            table = db.get(CustomerTable, str(source['tableId']))
            row = db.get(CustomerTableRow, str(source['rowId']))
            if table and row and table.user_id == user.id and row.table_id == table.id:
                customer_context = {**customer_context, 'preparation': {**prepared, 'customer_name': customer_name_from_columns(table.columns or [], row.cells or {})}}
        from app.services.preparation import restore_prepared_persona
        saved_persona = restore_prepared_persona(customer_context, role_config.get('__persona'))
        history = [(row.role, row.content, row.id) for row in db.query(PracticeMessage)
                   .filter(PracticeMessage.session_id == session_id)
                   .order_by(PracticeMessage.created_at, PracticeMessage.id).all()]
    await manager.connect(websocket, session_id)
    await safe_send_status(session_id, ConversationState.IDLE, {"phase": "preparing_persona"})
    if not session_manager.get_session_info(session_id):
        session_manager.create_session(session_id, scenario_id, role_config,
                                       customer_context, investigation_result, user_context)
        session_manager.update_phase(session_id, saved_phase)
        if saved_persona:
            session_manager.update_session_field(session_id, 'persona', saved_persona)
    if not session_manager.get_context(session_id):
        for role, content, message_id in history:
            session_manager.add_message(session_id, role, content, message_id)
    saved_guidance = getattr(manager, "_spin_guidance", {}).get(session_id)
    latest_reply = next((row for row in reversed(session_manager.get_context(session_id))
                         if row["role"] in ("ai", "assistant")), {})
    if saved_guidance and saved_guidance.get("reply_id") == latest_reply.get("id"):
        await manager.send_message(session_id, {"type": "spin_guidance", "data": saved_guidance})
    elif latest_reply:
        _schedule_spin_guidance_update(session_id)
    is_new_conversation = not session_manager.get_context(session_id)
    tasks = set()
    def spawn(coroutine):
        task = asyncio.create_task(coroutine)
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        return task

    # ------------------------------------------------------------------
    # Fire-and-forget persona + opening message (slow LLM)
    # ------------------------------------------------------------------
    if is_new_conversation:
        spawn(_init_persona_and_first_message(
            websocket, session_id, scenario_name, scenario_id, role_config
        ))

    # ------------------------------------------------------------------
    # Send immediate placeholder so the UI has something to show
    # ------------------------------------------------------------------
    # Send immediate placeholder so the UI has something to show.
    # Run through add_breath_tags so even the placeholder gets a natural emotion tag.
    # ------------------------------------------------------------------
    placeholder_text = "你好，请稍等，我正在准备与你交流。"
    print(f"[WS] DEBUG placeholder: personality={role_config.get('personality')!r}, role_config keys={list(role_config.keys())}")
    try:
        from app.services.conversation.handler import add_breath_tags_to_response
        personality_to_emotion = {
            "rational": "neutral", "emotional": "happy",
            "hesitant": "fearful", "decisive": "angry",
        }
        placeholder_emotion = personality_to_emotion.get(
            role_config.get("personality", "rational"), "neutral"
        )
        print(f"[WS] DEBUG placeholder: emotion={placeholder_emotion}, text_len={len(placeholder_text)}")
        placeholder_text = add_breath_tags_to_response(placeholder_text, placeholder_emotion)
        print(f"[WS] DEBUG placeholder with tags: {placeholder_text}")
    except Exception as e:
        import traceback
        print(f"[WS] DEBUG placeholder ERROR: {e}")
        traceback.print_exc()

    if is_new_conversation:
        await safe_send_message(session_id, {
            "type": "ai_message",
            "id": _opening_message_id(session_id),
            "data": {"guidance_expected": False},
            "content": placeholder_text,
            "audio_data": "",
            "timestamp": datetime.utcnow().isoformat()
        })

    # ------------------------------------------------------------------
    # Receive loop (single, well-defined)
    # 支持 text (JSON) + binary (audio chunks) 帧
    # ------------------------------------------------------------------
    # P5 simplified: 用 MiniMax Realtime 多模态 API 边推 audio 边收 audio delta
    # 实测 5s 中文 → 2.1s 收到 first audio delta（豆包级延迟）
    # 流程：voice_start 启动 realtime_voice_chat task
    #       binary 帧 → ffmpeg 转 wav → 推 realtime
    #       realtime audio delta → 推 WS binary frame 到客户端
    # MiniMax Realtime 多模态语音对话 — 边推 audio 边收 audio delta
    # 实测 5s 中文 → 2.1s 收到 first audio delta（豆包级延迟）
    pcm_queue: asyncio.Queue = asyncio.Queue()
    stream_buffer: List[bytes] = []
    recording_buffer: List[bytes] = []
    stream_mime: str = "audio/webm"
    stream_client_id: Optional[str] = None
    stream_lock = asyncio.Lock()
    realtime_task: Optional[asyncio.Task] = None
    voice_active: bool = False
    realtime_turn = {"text": "", "audio": b"", "id": ""}
    # 优化：累积到 16KB audio 才 ffmpeg 转码一次（避免启动开销）
    # 16KB webm/opus ≈ 1-2s 音频（取决于编码），转码后 ≈ 48KB 24kHz PCM
    _FFMPEG_BATCH_BYTES = 4000  # 4KB ≈ 0.25-0.5s 音频（短句也能转码）

    _ffmpeg_to_pcm = convert_audio_to_pcm

    async def _realtime_voice_chat_runner():
        from app.services.llm.minimax import get_minimax_service
        svc = get_minimax_service()
        realtime_audio_parts: List[bytes] = []
        reply_id = str(uuid.uuid4())
        try:
            async def pcm_source():
                while True:
                    pcm = await pcm_queue.get()
                    if pcm is None:
                        break
                    yield pcm
            async def on_text_delta(text):
                try:
                    await safe_send_message(session_id, {
                        'type': 'ai_text_delta',
                        'content': text,
                        'timestamp': time.time(),
                    })
                except Exception: pass
            async def on_audio_delta(audio_bytes):
                realtime_audio_parts.append(bytes(audio_bytes))
                try:
                    await manager.send_audio_chunk(session_id, audio_bytes)
                except Exception: pass
            print(f"[Realtime] starting voice chat...")
            final_text = await svc.realtime_voice_chat(
                pcm_source(), on_text_delta, on_audio_delta,
                voice=resolve_voice(role_config, customer_context),
                system_instruction='你扮演客户李总，45岁制造业总经理。简短的回复1-2句话。',
            )
            print(f"[Realtime] done, final: {final_text!r}")
            if final_text:
                pcm_audio = b"".join(realtime_audio_parts)
                if pcm_audio:
                    wav_buffer = io.BytesIO()
                    with wave.open(wav_buffer, "wb") as wav_file:
                        wav_file.setnchannels(1)
                        wav_file.setsampwidth(2)
                        wav_file.setframerate(24000)
                        wav_file.writeframes(pcm_audio)
                    realtime_turn["audio"] = wav_buffer.getvalue()
                realtime_turn["text"] = final_text
                realtime_turn["id"] = reply_id
            try:
                await safe_send_message(session_id, {
                    'type': 'ai_streaming_end',
                    'id': reply_id,
                    'content': final_text,
                    'timestamp': time.time(),
                })
            except Exception: pass
        except Exception as e:
            print(f"[Realtime] error: {e}")
            import traceback; traceback.print_exc()

    try:
        while True:
            try:
                raw = await websocket.receive()
            except WebSocketDisconnect:
                break
            except Exception as e:
                print(f"[WS] Error receiving frame: {e}")
                break

            if raw.get("type") == "websocket.disconnect":
                break
            if raw.get("type") != "websocket.receive":
                continue
            if manager.active_connections.get(session_id) is not websocket:
                break
            command = None
            if raw.get("text"):
                try:
                    command = json.loads(raw["text"])
                except (ValueError, TypeError):
                    continue
                if not isinstance(command, dict):
                    continue
                if command.get("type") == "auth_refresh":
                    renewed = command.get("access_token")
                    if not isinstance(renewed, str) or get_user_id_from_token(renewed) != user_id:
                        await websocket.close(code=1008, reason="Invalid renewed credentials")
                        break
                    token = renewed
            with SessionLocal() as db:
                user = db.get(User, user_id)
                active = db.get(PracticeSession, session_id)
                valid = (get_user_id_from_token(token) == user_id and user and user.is_active
                         and active and active.user_id == user_id and active.status == "active")
            if not valid:
                await websocket.close(code=1008, reason="Session access denied")
                break

            if command and command.get("type") == "auth_refresh":
                continue

            # Binary 帧 = audio chunk → 累积 + 批量转码 + 推 Realtime
            # 优化：累积到 _FFMPEG_BATCH_BYTES 才转码一次（避免 53 个 ffmpeg 启动开销）
            if "bytes" in raw and raw["bytes"]:
                audio_bytes = bytes(raw["bytes"])
                async with stream_lock:
                    stream_buffer.append(audio_bytes)
                    if voice_active:
                        recording_buffer.append(audio_bytes)
                    cur_size = sum(len(c) for c in stream_buffer)
                if voice_active and cur_size >= _FFMPEG_BATCH_BYTES:
                    # 批量转码：取累积的所有 audio
                    async with stream_lock:
                        batch = b"".join(stream_buffer)
                        stream_buffer.clear()
                    mime = stream_mime
                    pcm = await _ffmpeg_to_pcm(batch, mime)
                    if pcm:
                        await pcm_queue.put(pcm)
                continue

            # Text 帧 = JSON 命令
            text = raw.get("text")
            if not text: continue
            data = command or {}
            msg_type = data.get("type")

            if msg_type == "user_message":
                spawn(process_user_message(
                    websocket, session_id,
                    data.get("content", ""),
                    data.get("audio_data", ""),
                    data.get("audio_mime", "audio/webm"),
                    data.get("id")
                ))
            elif msg_type == "stop_playback":
                await safe_send_status(session_id, ConversationState.IDLE)
                await safe_send_message(session_id, {"type": "playback_stopped"})
            elif msg_type == "voice_start":
                async with stream_lock:
                    stream_buffer.clear()
                    recording_buffer.clear()
                    stream_mime = data.get("audio_mime", "audio/webm")
                    stream_client_id = data.get("id")
                voice_active = True
                # 清空 pcm_queue
                while not pcm_queue.empty():
                    try: pcm_queue.get_nowait()
                    except: break
                await safe_send_status(session_id, ConversationState.USER_SPEAKING)
                # 启动 Realtime voice chat task
                if realtime_task and not realtime_task.done():
                    realtime_task.cancel()
                realtime_task = spawn(_realtime_voice_chat_runner())
            elif msg_type == "voice_end":
                voice_active = False
                await safe_send_status(session_id, ConversationState.IDLE)
                # Flush the final audio BEFORE the terminal queue marker.
                async with stream_lock:
                    all_audio = b"".join(stream_buffer)
                    stream_buffer.clear()
                    recorded_audio = b"".join(recording_buffer)
                    recording_buffer.clear()
                pcm = await _ffmpeg_to_pcm(all_audio, stream_mime) if all_audio else None
                if pcm:
                    await pcm_queue.put(pcm)
                await pcm_queue.put(None)
                # 等 realtime_task 完（最多 30s）
                if realtime_task and not realtime_task.done():
                    try: await asyncio.wait_for(realtime_task, timeout=30)
                    except: pass
                if recorded_audio:
                    transcript = await _transcribe_voice_turn(recorded_audio, stream_mime)
                    user_text = transcript or "语音消息（转写暂不可用）"
                    session_manager.add_message(session_id, "user", user_text)
                    save_message_to_db(session_id, "user", user_text, recorded_audio, stream_mime)
                if realtime_turn["text"]:
                    session_manager.add_message(session_id, "ai", realtime_turn["text"], realtime_turn["id"])
                    save_message_to_db(
                        session_id, "ai", realtime_turn["text"],
                        realtime_turn["audio"] or None,
                        "audio/wav" if realtime_turn["audio"] else None,
                        realtime_turn["id"],
                    )
                    _schedule_spin_guidance_update(session_id)
                    _schedule_deal_progress(session_id)
                realtime_turn["text"] = ""
                realtime_turn["audio"] = b""
                if session_manager.should_insert_backchannel(session_id):
                    bt = backchannel_manager.generate_backchannel_text()
                    await safe_send_message(session_id, {'type': 'backchannel', 'content': bt})

            if session_manager.should_trigger_summary(session_id):
                await safe_send_message(session_id, {
                    "type": "summary_trigger",
                    "message": "建议进行阶段性总结"
                })
    except WebSocketDisconnect:
        pass
    finally:
        for task in list(tasks):
            task.cancel()
        if tasks:
            await asyncio.gather(*list(tasks), return_exceptions=True)
        manager.disconnect(websocket)
        # Transport loss does not finish a practice; the explicit end API does.


# =============================================================================
# Standalone TTS / ASR / chat endpoints (for testing)
# =============================================================================

class TTSRequest(BaseModel):
    text: str
    voice: str = "male-qn-qingse"


@app.post("/api/v1/tts")
async def text_to_speech(request: TTSRequest, current_user: User = Depends(get_current_user)):
    minimax = get_minimax_service()
    if not minimax.api_key:
        return {"error": "MINIMAX_API_KEY not configured"}
    try:
        audio_bytes = await minimax.text_to_speech(
            text=request.text, voice=request.voice
        )
        return StreamingResponse(
            iter([audio_bytes]),
            media_type="audio/mp3",
            headers={"Content-Disposition": "attachment; filename=tts.mp3"}
        )
    except Exception as e:
        return {"error": str(e)}


@app.post("/api/v1/asr")
async def speech_to_text(audio: UploadFile = File(...), current_user: User = Depends(get_current_user)):
    minimax = get_minimax_service()
    if not minimax.api_key:
        return {"error": "MINIMAX_API_KEY not configured"}
    try:
        audio_data = await audio.read()
        text = await minimax.speech_to_text(audio_data)
        return {"text": text}
    except Exception as e:
        return {"error": str(e)}


class ChatRequest(BaseModel):
    messages: List[Dict[str, str]]
    model: str = "M2.7"


@app.post("/api/v1/chat")
async def chat(request: ChatRequest, current_user: User = Depends(get_current_user)):
    minimax = get_minimax_service()
    if not minimax.api_key:
        return {"error": "MINIMAX_API_KEY not configured"}
    try:
        response = await minimax.chat(messages=request.messages, model=request.model)
        return {"response": response}
    except Exception as e:
        return {"error": str(e)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=settings.PORT,
    )
