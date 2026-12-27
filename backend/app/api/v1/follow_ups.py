"""Endpoints for preparing an editable customer follow-up draft."""
import json
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.database import get_db
from app.models.customer_table import CustomerTable, CustomerTableRow
from app.models.user import User
from app.services.llm import get_minimax_service
from app.services.sales_participants import customer_name_from_columns, is_salesperson_column as _seller_column

from app.services.school_context import clean_school_hint, school_in_notes

router = APIRouter(prefix="/follow-ups", tags=["回访与跟进"])


class FollowUpProfile(BaseModel):
    customer_name: str = ""
    school: str = ""
    identity: str = ""
    product: str = ""
    history_summary: str = ""
    current_progress: str = ""
    expectation: str = ""


class OrganizeRequest(BaseModel):
    description: str = Field(default="", max_length=5000)
    table_id: Optional[str] = None
    row_id: Optional[str] = None


class OrganizeResponse(BaseModel):
    profile: FollowUpProfile
    scripts: list[str] = Field(default_factory=list)
    source_text: str = ""
    # 五本书方法：续费优先《客户成功》，出现不满时补充情绪沟通方法
    advice: dict = Field(default_factory=dict)


def _cell(columns: list[dict], cells: dict, labels: tuple[str, ...]) -> str:
    """Match a field by its meaning, not by a substring in an unrelated column."""
    for wanted in labels:
        for column in columns:
            if _seller_column(column):
                continue
            headers = [re.sub(r"\s+", "", str(column.get(key) or "")) for key in ("label", "source_header")]
            if wanted in headers:
                value = str(cells.get(column.get("key"), "")).strip()
                if value:
                    return value
    return ""


def _fallback(columns: list[dict], cells: dict, description: str) -> FollowUpProfile:
    parent = _cell(columns, cells, ("家长信息", "家长", "学生家长"))
    name = customer_name_from_columns(columns, cells)
    school = clean_school_hint(_cell(columns, cells, ("学校", "客户学校", "就读学校", "所在学校", "学生学校", "孩子学校")))
    # Keep explicit customer names authoritative even during free-text editing.
    match = re.search(r"(?:^|[\n；;，,])\s*(?:客户名称|客户姓名|客户名|家长姓名)\s*[:：]\s*([^\n；;，,]+)", description)
    if not name and match:
        name = match.group(1).strip()
    identity = _cell(columns, cells, ("服务对象", "客户身份", "客户职务", "职务", "职位", "身份", "岗位"))
    grade = _cell(columns, cells, ("年级", "就读年级"))
    if not identity and parent:
        identity = f"{grade}年级学生家长" if grade and "年级" not in grade else f"{grade}学生家长" if grade else "学生家长"
    product = _cell(columns, cells, ("推销产品", "产品或服务", "产品名称", "产品", "课程名称", "课程", "服务名称", "销售方案", "套餐"))
    subject = _cell(columns, cells, ("意向学科", "需求学科", "薄弱学科"))
    if not product and parent and grade and subject:
        product = f"{subject}课程（具体班型待确认）" if "学科" not in subject and "班" not in subject else "教育机构课程（具体科目和班型待确认）"
    history_values = [str(cells.get(column.get("key"), "")).strip() for column in columns
        if any(word in str(column.get("label") or "") for word in ("沟通记录", "沟通内容", "跟进记录", "客户需求", "痛点", "备注"))
        and not _seller_column(column)]
    history = "；".join(value for value in [*history_values, description.strip()] if value)
    school = school or school_in_notes(history)
    progress = "；".join(value for value in (
        _cell(columns, cells, ("跟进进度", "当前进度", "跟进状态", "客户状态", "跟进标签", "状态", "阶段")),
        _cell(columns, cells, ("是否到店", "是否成交")),
    ) if value)
    if not progress and history_values:
        progress = history_values[-1][-300:]
    return FollowUpProfile(customer_name=name, school=school, identity=identity, product=product,
                           history_summary=history, current_progress=progress,
                           expectation=_cell(columns, cells, ("回访预期", "回访目标", "下次跟进", "下一步")) or
                           ("确认客户目前的课程需求与下一步安排" if parent else ""))


def _supported_value(value: str, evidence: str) -> str:
    """Keep AI extraction only when it quotes an actual cell value."""
    value = value.strip()
    return value if value and value in evidence else ""


def _supported_course(value: str, subject: str, evidence: str) -> str:
    """Allow a course summary, but reject an unrelated or invented course."""
    value = value.strip()
    if not value or len(value) > 60 or not any(word in value for word in ("课程", "辅导", "培训", "班", "试听")):
        return ""
    if subject and subject not in value and value not in evidence:
        return ""
    remainder = value.replace(subject, "") if subject else value
    for generic in ("教育机构", "课程", "辅导", "培训", "试听", "班型", "班", "（", "）", "待确认", "具体"):
        remainder = remainder.replace(generic, " ")
    if any(part not in evidence for part in remainder.split()):
        return ""
    return value


def _parse_profile(raw: str) -> Optional[FollowUpProfile]:
    raw = re.sub(r"<think>[\s\S]*?</think>", "", raw).strip()
    match = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", raw) or re.search(r"\{[\s\S]*\}", raw)
    if not match:
        return None
    try:
        data = json.loads(match.group(1) if match.lastindex else match.group(0))
        return FollowUpProfile(**{field: str(data.get(field, "") or "").strip() for field in FollowUpProfile.model_fields})
    except (json.JSONDecodeError, TypeError, ValueError):
        return None


def _scripts(profile: FollowUpProfile) -> list[str]:
    name = profile.customer_name or "您"
    product = profile.product or "之前沟通的方案"
    progress = profile.current_progress or "上次沟通后的最新情况"
    expectation = profile.expectation or "确认下一步安排"
    return [
        f"{name}，您好，想跟进一下您上次提到的 {product}，现在方便聊两分钟吗？",
        f"上次我们了解到 {progress}，这段时间情况有没有新的变化？",
        f"如果本次能先把 {expectation} 确认下来，您觉得下一步怎样安排最合适？",
    ]


@router.post("/organize", response_model=OrganizeResponse)
async def organize_follow_up(
    request: OrganizeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return an editable six-field draft from free text or an owned table row."""
    columns: list[dict] = []
    cells: dict = {}
    unconfirmed_keys: set[str] = set()
    if bool(request.table_id) != bool(request.row_id):
        raise HTTPException(status_code=422, detail="表格和客户记录必须同时提供")
    if request.table_id:
        table = db.query(CustomerTable).filter(
            CustomerTable.id == request.table_id, CustomerTable.user_id == current_user.id
        ).first()
        if table is None:
            raise HTTPException(status_code=404, detail="客户表格不存在")
        row = db.query(CustomerTableRow).filter(
            CustomerTableRow.id == request.row_id, CustomerTableRow.table_id == table.id
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="客户记录不存在")
        columns, cells = list(table.columns or []), dict(row.cells or {})
        unconfirmed_keys = {
            str(item.get("column_key")) for item in (row.uncertain or [])
            if not item.get("reviewed") and item.get("column_key")
        }
    if not request.description.strip() and not cells:
        raise HTTPException(status_code=422, detail="请描述客户情况，或从客户列表选择一位客户")

    source_lines = [f"{'【销售方】' if _seller_column(item) else ''}{item.get('label') or item.get('key')}: {cells.get(item.get('key'), '')}" for item in columns if cells.get(item.get('key'))]
    if request.description.strip():
        source_lines.append(request.description.strip())
    source_text = "\n".join(source_lines)
    fallback = _fallback(columns, cells, request.description)
    profile = fallback
    try:
        service = get_minimax_service()
        if service.api_key:
            prompt = """将这条客户记录整理成可编辑的回访对练档案，只输出 JSON，字段为 customer_name、school、identity、product、history_summary、current_progress、expectation。school 是客户或客户子女的就读学校；学校列属于客户学校，可保留学校简称，不得填入销售员所在机构或推销课程品牌。客户名称、客户姓名、家长信息才是 AI 要扮演的客户；接待人、使用者、员工、销售、顾问、跟进人均是推销方，绝不能作为 customer_name 或 identity。历史记录可能由销售员视角书写，只提取客户事实，不把“妈妈您好”“本次想回访”等销售台词当作客户说的话。结合年级、薄弱学科和沟通记录，概括客户身份及可推销的教育课程；没有证据时只写课程方向，不写具体机构、品牌或班型。历史沟通摘要应综合多次记录，区分客户真实表态与销售建议话术。当前进度以最后一次实际沟通为准，客户等级 A/B 不是进度；回访预期应针对最新情况提出合理的本次沟通目标。允许概括，不必逐字复制，但不得编造已成交、已试听等事实。\n\n""" + source_text
            if unconfirmed_keys:
                unconfirmed_labels = [str(item.get("label") or item.get("key")) for item in columns if item.get("key") in unconfirmed_keys]
                prompt += "\n\n以下字段尚未人工确认：" + "、".join(unconfirmed_labels) + "。它们可作为暂定线索，但不要写成确定事实。"
            organized = _parse_profile(await service.chat([
                {"role": "system", "content": "你是严谨的销售回访助手，只根据输入资料归纳。"},
                {"role": "user", "content": prompt},
            ], model="MiniMax-M3", temperature=0.2, max_tokens=1100))
            if organized:
                subject = _cell(columns, cells, ("意向学科", "需求学科", "薄弱学科"))
                explicit_product = _cell(columns, cells, ("推销产品", "产品或服务", "产品名称", "产品", "课程名称", "课程", "服务名称", "销售方案", "套餐"))
                explicit_progress = _cell(columns, cells, ("跟进进度", "当前进度", "跟进状态", "客户状态", "跟进标签", "状态", "阶段"))
                explicit_expectation = _cell(columns, cells, ("回访预期", "回访目标", "下次跟进", "下一步"))
                customer_evidence = "\n".join(str(cells.get(item.get("key"), "")) for item in columns
                    if not _seller_column(item) and "电话" not in str(item.get("label") or ""))
                seller_names = {str(cells.get(item.get("key"), "")).strip() for item in columns if _seller_column(item)}
                seller_names.update(match.group(1).strip() for match in re.finditer(
                    r"(?:^|[\n；;，,])\s*(?:接待人|使用者|员工姓名|销售员|销售姓名)\s*[:：]\s*([^\n；;，,]+)", request.description))
                if request.description.strip():
                    customer_evidence += "\n" + request.description.strip()
                extracted_identity = _supported_value(organized.identity, customer_evidence)
                if extracted_identity in seller_names or extracted_identity in {"接待人", "使用者", "推销方", "销售员"}:
                    extracted_identity = ""
                profile = FollowUpProfile(
                    customer_name=fallback.customer_name or ("" if organized.customer_name in seller_names else _supported_value(organized.customer_name, customer_evidence)),
                    school=fallback.school or _supported_value(organized.school, customer_evidence),
                    identity=fallback.identity or extracted_identity,
                    product=explicit_product or _supported_course(organized.product, subject, customer_evidence) or fallback.product,
                    history_summary=organized.history_summary or fallback.history_summary,
                    current_progress=explicit_progress or organized.current_progress or fallback.current_progress,
                    expectation=explicit_expectation or organized.expectation or fallback.expectation,
                )
    except Exception:
        # A usable, editable draft is preferable to blocking the sales workflow.
        pass
    from app.services import books as book_methods
    advice = book_methods.follow_up_advice(profile.model_dump())
    scripts = _scripts(profile) if advice["question"] else [advice["reply"]]
    return OrganizeResponse(profile=profile, scripts=scripts, source_text=source_text, advice=advice)
