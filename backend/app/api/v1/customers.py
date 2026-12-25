"""Customer management API with dynamic, per-upload table schemas."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from pathlib import PureWindowsPath
from typing import Any, Optional

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.database import get_db
from app.services.enrollment import enrollment_profile
from app.models.customer_table import CustomerTable, CustomerTableRow, FollowUpPreparation
from app.models.practice import PracticeMessage, PracticeReport, PracticeSession, PracticeSummary
from app.models.user import User
from app.services.follow_up_archive_pdf import has_practice_exchange, render_follow_up_archive_pdf
from app.services.preparation import PreparationProfile
from app.services.sales_material import MaterialBackground
from app.services.sales_participants import customer_name_from_columns, is_salesperson_column
from app.services.customer_import import complete_imported_table
from app.services.customer_search import MatchMode, duplicate_counts, filter_rows
from app.services.customer_tables import (
    ALLOWED_TYPES,
    MAX_COLUMNS,
    MAX_UPLOAD_BYTES,
    CustomerTableError,
    _cell_issue,
    _normalized_field_name,
    analyze_tables,
    find_repeated_field_candidates,
    find_repeated_uncertain_field_candidates,
    is_uncertainty_actionable,
    normalize_text,
    refresh_existing_table_schema,
)

router = APIRouter(prefix="/customer-tables", tags=["客户管理"])
DEFAULT_PAGE_SIZE = 5


class ArchivePreparationRequest(BaseModel):
    profile: PreparationProfile = Field(default_factory=PreparationProfile)
    background: MaterialBackground = Field(default_factory=MaterialBackground)
    bubbles: list[str] = Field(default_factory=list, max_length=10)


class CustomerColumnResponse(BaseModel):
    key: str
    label: str
    source_header: Optional[str] = None
    semantic_type: str = "text"
    confidence: float = 0.0
    derived_from: Optional[str] = None


class UncertainItemResponse(BaseModel):
    column_key: str
    label: str
    value: str
    reason: str
    reviewed: bool = False


class CustomerRowResponse(BaseModel):
    id: str
    position: int
    cells: dict[str, str]
    original_cells: dict[str, str]
    uncertain: list[UncertainItemResponse]


class CustomerTableSummary(BaseModel):
    id: str
    name: str
    source_filename: Optional[str]
    source_sheet: Optional[str]
    header_row: Optional[int]
    columns: list[CustomerColumnResponse]
    row_count: int
    uncertain_count: int
    created_at: Any
    updated_at: Any


class CustomerTableDetail(CustomerTableSummary):
    rows: list[CustomerRowResponse]
    total: int
    page: int
    page_size: int


class CustomerTableImportResponse(CustomerTableDetail):
    imported_tables: list[CustomerTableSummary]
    added_rows: int
    filled_cells: int
    synced_tables: int


class ConfirmItemRequest(BaseModel):
    column_key: str
    label: str
    value: str


class RowUpdateRequest(BaseModel):
    expected_cells: dict[str, str] | None = None
    cells: dict[str, str] = Field(default_factory=dict)
    confirm_keys: list[str] = Field(default_factory=list)
    confirm_items: list[ConfirmItemRequest] = Field(default_factory=list, max_length=100)
    confirm_all: bool = False


class FieldChange(BaseModel):
    label: str
    source: str
    target: str
    new_column: bool
    filled: int = 0
    reviewed: int = 0
    skipped: int = 0


class FieldSelection(BaseModel):
    labels: list[str] = Field(min_length=1, max_length=MAX_COLUMNS)


class OrganizationResult(CustomerTableDetail):
    changes: list[FieldChange]


class AddColumnRequest(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    semantic_type: str = "text"
    initial_value: str = ""


class RenameColumnRequest(BaseModel):
    label: str = Field(min_length=1, max_length=80)


class AddRowRequest(BaseModel):
    cells: dict[str, str] = Field(default_factory=dict)


class BatchConfirmResponse(BaseModel):
    confirmed_count: int
    remaining_count: int


class BatchDeleteRequest(BaseModel):
    row_ids: list[str] = Field(min_length=1, max_length=200)


class BatchDeleteResponse(BaseModel):
    deleted_count: int
    remaining_rows: int


class FollowUpArchiveItem(BaseModel):
    """One customer record available from every imported customer table."""

    table_id: str
    row_id: str
    source_table: str
    customer_name: str
    grade: str = ""
    phone: str = ""
    subject: str = ""
    follow_up_count: int = 0
    last_follow_up_at: Optional[Any] = None
    archive_type: str = "advice"


class FollowUpArchiveResponse(BaseModel):
    items: list[FollowUpArchiveItem]
    total: int
    page: int
    page_size: int
    available_grades: list[str]
    available_tables: list[CustomerTableSummary]



def _owned_table(db: Session, table_id: str, user_id: str) -> CustomerTable:
    table = db.query(CustomerTable).filter(
        CustomerTable.id == table_id,
        CustomerTable.user_id == user_id,
    ).first()
    if table is None:
        raise HTTPException(status_code=404, detail="客户表格不存在")
    return table


def _owned_row(db: Session, table_id: str, row_id: str, user_id: str) -> CustomerTableRow:
    _owned_table(db, table_id, user_id)
    row = db.query(CustomerTableRow).filter(
        CustomerTableRow.id == row_id,
        CustomerTableRow.table_id == table_id,
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="客户记录不存在")
    return row


def _get_follow_up_preparation(
    db: Session, user_id: str, table_id: str, row_id: str,
) -> FollowUpPreparation | None:
    return db.query(FollowUpPreparation).filter(
        FollowUpPreparation.user_id == user_id,
        FollowUpPreparation.table_id == table_id,
        FollowUpPreparation.row_id == row_id,
    ).first()


def _follow_up_preparation_payload(record: FollowUpPreparation) -> dict[str, Any]:
    return {
        "profile": record.profile or {},
        "background": record.background or {},
        "bubbles": list(record.bubbles or []),
    }


def _save_follow_up_preparation(
    db: Session,
    user_id: str,
    table_id: str,
    row_id: str,
    preparation: ArchivePreparationRequest,
) -> FollowUpPreparation:
    payload = preparation.model_dump(mode="json")
    record = _get_follow_up_preparation(db, user_id, table_id, row_id)
    if record is None:
        record = FollowUpPreparation(user_id=user_id, table_id=table_id, row_id=row_id)
        db.add(record)
    record.profile = payload.get("profile") or {}
    record.background = payload.get("background") or {}
    record.bubbles = payload.get("bubbles") or []
    db.commit()
    db.refresh(record)
    return record


def _uncertain_count(table: CustomerTable) -> int:
    columns_by_key = {str(column.get("key")): column for column in (table.columns or [])}
    return sum(
        1
        for row in table.rows
        for item in (row.uncertain or [])
        if not item.get("reviewed", False)
        and is_uncertainty_actionable(
            columns_by_key.get(str(item.get("column_key") or "")), row.cells or {}, item
        )
    )


def _summary(table: CustomerTable) -> CustomerTableSummary:
    return CustomerTableSummary(
        id=table.id,
        name=table.name,
        source_filename=table.source_filename,
        source_sheet=table.source_sheet,
        header_row=table.header_row,
        columns=table.columns or [],
        row_count=table.row_count or 0,
        uncertain_count=_uncertain_count(table),
        created_at=table.created_at,
        updated_at=table.updated_at,
    )


def _row_response(row: CustomerTableRow, uncertain_items: Optional[list[dict[str, Any]]] = None) -> CustomerRowResponse:
    return CustomerRowResponse(
        id=row.id,
        position=row.position,
        cells=row.cells or {},
        original_cells=row.original_cells or {},
        uncertain=(row.uncertain or []) if uncertain_items is None else uncertain_items,
    )


def _detail(table: CustomerTable, page: int, page_size: int, search: str = "", pending_only: bool = False,
            column_key: str = "", match: MatchMode = "contains") -> CustomerTableDetail:
    rows = list(table.rows)
    columns_by_key = {str(column.get("key")): column for column in (table.columns or [])}

    def pending_items(row):
        return [item for item in (row.uncertain or []) if not item.get("reviewed", False)
                and is_uncertainty_actionable(columns_by_key.get(str(item.get("column_key") or "")), row.cells or {}, item)]

    if pending_only:
        # Filter before pagination, preserving original order and row numbers.
        rows = [row for row in rows if pending_items(row)]
    if (column_key or match in ("empty", "nonempty", "duplicate")) and column_key not in columns_by_key:
        raise HTTPException(status_code=422, detail="请选择有效的筛选列")
    rows = filter_rows(rows, columns_by_key, search, column_key, match, pending_items)
    total = len(rows)
    page = min(page, max(1, (total + page_size - 1) // page_size))
    start = (page - 1) * page_size
    selected = rows[start:start + page_size]
    return CustomerTableDetail(
        **_summary(table).model_dump(),
        rows=[_row_response(row, uncertain_items=pending_items(row)) if pending_only else _row_response(row)
              for row in selected],
        total=total,
        page=page,
        page_size=page_size,
    )


def _archive_label(value: Any) -> str:
    """Match headers from arbitrary customer sheets without hard-coding a table."""
    return _normalized_field_name(str(value or "")).replace(" ", "")


def _archive_value(table: CustomerTable, row: CustomerTableRow, aliases: set[str]) -> str:
    """Get the first non-empty cell whose inferred/original header matches aliases."""
    cells = row.cells or {}
    for column in table.columns or []:
        if is_salesperson_column(column):
            continue
        labels = (column.get("label"), column.get("source_header"))
        if not any(_archive_label(label) in aliases for label in labels):
            continue
        value = normalize_text(cells.get(str(column.get("key") or ""), ""))
        if value:
            return value
    return ""


_ARCHIVE_GRADE_HEADERS = {
    _archive_label(label) for label in ("客户等级", "客户级别", "客户分级", "等级", "级别")
}
_ARCHIVE_PHONE_HEADERS = {
    _archive_label(label) for label in ("联系电话", "客户电话", "电话", "手机号", "手机")
}


def _archive_customer(table: CustomerTable, row: CustomerTableRow) -> dict[str, Any]:
    """Create a compact, schema-agnostic archive projection for one table row."""
    profile = enrollment_profile(table.columns or [], row.cells or {}, row.uncertain or [])
    return {
        "table_id": table.id,
        "row_id": row.id,
        "table_name": table.name,
        "name": profile.customer_name or f"第 {row.position} 条客户记录",
        "grade": _archive_value(table, row, _ARCHIVE_GRADE_HEADERS),
        "phone": _archive_value(table, row, _ARCHIVE_PHONE_HEADERS),
        "subject": profile.subject or profile.needs,
        "profile": profile.model_dump(),
    }


def _linked_follow_up_sessions(
    db: Session,
    user_id: str,
    known_sources: set[tuple[str, str]],
) -> dict[tuple[str, str], list[PracticeSession]]:
    """Map owned follow-up sessions to their stable table+row source.

    A name/phone match is intentionally not used: two imported tables can have
    the same name, and the stable source IDs prevent historical records from
    being attached to the wrong customer.
    """
    grouped: dict[tuple[str, str], list[PracticeSession]] = {}
    sessions = db.query(PracticeSession).filter(
        PracticeSession.user_id == user_id,
    ).order_by(PracticeSession.ended_at.desc(), PracticeSession.created_at.desc()).all()
    for session in sessions:
        context = session.customer_context or {}
        if context.get("training_mode") != "follow_up" and not context.get("follow_up"):
            continue
        source = (session.user_context or {}).get("follow_up_source") or {}
        key = (str(source.get("tableId") or ""), str(source.get("rowId") or ""))
        if key not in known_sources:
            continue
        grouped.setdefault(key, []).append(session)
    return grouped


def _completed_follow_up_sessions(db, user_id, known_sources):
    grouped = _linked_follow_up_sessions(db, user_id, known_sources)
    completed = [session for group in grouped.values() for session in group if session.status == "completed"]
    if not completed:
        return {}
    messages: dict[str, list[dict[str, Any]]] = {}
    for message in db.query(PracticeMessage).filter(PracticeMessage.session_id.in_([session.id for session in completed])).order_by(
        PracticeMessage.created_at, PracticeMessage.id,
    ).all():
        messages.setdefault(message.session_id, []).append({"role": message.role, "content": message.content})
    return {key: valid for key, group in grouped.items()
            if (valid := [session for session in group if session.status == "completed" and has_practice_exchange(messages.get(session.id, []))])}


def _archive_preparations_payload(sessions):
    return [{"profile": (session.customer_context or {}).get("preparation") or {},
             "background": (session.customer_context or {}).get("preparation_background") or {},
             "bubbles": (session.user_context or {}).get("follow_up_bubbles") or []}
            for session in sessions]


def _archive_sessions_payload(db: Session, sessions: list[PracticeSession]) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for session in sessions:
        report = db.query(PracticeReport).filter(
            PracticeReport.session_id == session.id
        ).order_by(PracticeReport.created_at.desc()).first()
        summary = db.query(PracticeSummary).filter(
            PracticeSummary.session_id == session.id
        ).order_by(PracticeSummary.created_at.desc()).first()
        context = session.customer_context or {}
        user_context = session.user_context or {}
        payload.append({
            "ended_at": session.ended_at or session.created_at,
            "profile": context.get("preparation") or user_context.get("follow_up_profile") or {},
            "bubbles": list(user_context.get("follow_up_bubbles") or []),
            "background": context.get("preparation_background") or {},
            "report": {
                "summary": report.summary if report else "",
                "key_points": list(report.key_points or []) if report else [],
                "improvements": list(report.improvements or []) if report else [],
            },
            "summary": {
                "good_points": list(summary.good_points or []) if summary else [],
                "improvements": list(summary.improvements or []) if summary else [],
                "suggestions": list(summary.suggestions or []) if summary else [],
            },
        })
    return payload


def _archive_date_boundary(value: Optional[str], label: str, is_end: bool = False) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{label}格式应为 YYYY-MM-DD") from exc
    return parsed + timedelta(days=1) if is_end and len(value) == 10 else parsed


def _organize_repeated_table_fields(
    table: CustomerTable, *, preview: bool = False, labels: Optional[set[str]] = None,
    report: Optional[list[FieldChange]] = None,
) -> bool:
    """Move repeated missing fields into columns without changing user values."""
    columns = list(table.columns or [])
    rows = list(table.rows)
    manual = preview or labels is not None
    candidates = find_repeated_field_candidates(columns, [
        [normalize_text((row.cells or {}).get(str(column.get("key")))) for column in columns]
        for row in rows
    ], manual=manual)
    # Merge the scans: some rows have only labelled text and others only cards.
    # Reconciling cards must not omit the rows that had no review card.
    pending = find_repeated_uncertain_field_candidates(
        columns, [list(row.uncertain or []) for row in rows], manual=manual,
    )
    extracted = {_normalized_field_name(candidate["label"]): candidate for candidate in candidates}
    for candidate in pending:
        other = extracted.get(_normalized_field_name(candidate["label"]))
        if other:
            candidate["source_label"] += "、" + other["source_label"]
            candidate["values"] = [pending_value or text_value for pending_value, text_value in zip(candidate["values"], other["values"])]
    pending_names = {_normalized_field_name(candidate["label"]) for candidate in pending}
    candidates = [candidate for candidate in candidates if _normalized_field_name(candidate["label"]) not in pending_names] + pending
    changed = False
    for candidate in candidates:
        if labels is not None and candidate["label"] not in labels:
            continue
        key = str(candidate.get("target_column_key") or "")
        if not key:
            if not preview and len(columns) >= MAX_COLUMNS:
                if manual:
                    raise HTTPException(status_code=422, detail=f"单张表最多支持 {MAX_COLUMNS} 列，请减少所选字段")
                continue
            key = f"col_{uuid.uuid4().hex[:12]}"
            columns.append({
                "key": key, "label": candidate["label"], "source_header": candidate["label"],
                "semantic_type": candidate["semantic_type"], "confidence": candidate["confidence"],
                "derived_from": candidate["source_label"],
            })
            changed = True
        target = next(column for column in columns if column["key"] == key)
        change = FieldChange(label=candidate["label"], source=candidate["source_label"],
                             target=target["label"], new_column=not candidate.get("target_column_key"))
        for row, value in zip(rows, candidate["values"]):
            if not value:
                continue
            cells = dict(row.cells or {})
            originals = dict(row.original_cells or {})
            current = normalize_text(cells.get(key))
            manually_cleared = key in cells and not current and bool(normalize_text(originals.get(key)))
            if manually_cleared or (current and current != value):
                change.skipped += 1
                continue
            if not current:
                change.filled += 1
                if not preview:
                    cells[key] = value
                    row.cells = cells
                    changed = True
            if not preview and key not in originals and (not manual or not current):
                originals[key] = value
                row.original_cells = originals
                changed = True
            if candidate.get("source_kind") != "uncertain":
                continue
            reviewed_items = []
            for item in row.uncertain or []:
                updated = dict(item)
                if (not item.get("reviewed", False)
                        and _normalized_field_name(str(item.get("label") or "")) == candidate["uncertain_label"]
                        and normalize_text(item.get("value")) == value):
                    issue = _cell_issue(target, value)
                    updated["column_key"] = key
                    if issue:
                        updated["reason"] = issue
                    else:
                        updated["reviewed"] = True
                        change.reviewed += 1
                reviewed_items.append(updated)
            if not preview and reviewed_items != (row.uncertain or []):
                row.uncertain = reviewed_items
                changed = True
        if report is not None and (change.filled or change.reviewed):
            report.append(change)
    if not preview and columns != (table.columns or []):
        table.columns = columns
    return changed


def _repair_customer_table_schema(table: CustomerTable) -> bool:
    """Use all stored rows to repair types and consolidate repeated fields."""
    rows = list(table.rows)
    columns, uncertainties = refresh_existing_table_schema(
        list(table.columns or []),
        [dict(row.cells or {}) for row in rows],
        [list(row.uncertain or []) for row in rows],
    )
    changed = columns != (table.columns or [])
    for row, uncertain in zip(rows, uncertainties):
        if uncertain != (row.uncertain or []):
            row.uncertain = uncertain
            changed = True
    if columns != (table.columns or []):
        table.columns = columns
    return _organize_repeated_table_fields(table) or changed


def _refresh_legacy_table_schema(db: Session, table: CustomerTable) -> None:
    """Persist automatic repairs when an existing table is opened."""
    if _repair_customer_table_schema(table):
        db.commit()
        db.refresh(table)


def _validate_cells(table: CustomerTable, cells: dict[str, str]) -> dict[str, str]:
    column_keys = {str(column.get("key")) for column in (table.columns or [])}
    unknown = set(cells) - column_keys
    if unknown:
        raise HTTPException(status_code=422, detail="包含不存在的列")
    return {str(key): str(value) for key, value in cells.items()}


def _confirm_all_uncertain(db: Session, table: CustomerTable) -> int:
    confirmed_count = 0
    for row in table.rows:
        updated_items = []
        for item in (row.uncertain or []):
            value = dict(item)
            if not value.get("reviewed", False):
                value["reviewed"] = True
                confirmed_count += 1
            updated_items.append(value)
        row.uncertain = updated_items
    table.updated_at = datetime.utcnow()
    db.commit()
    return confirmed_count


def _batch_delete_rows(db: Session, table: CustomerTable, row_ids: list[str]) -> BatchDeleteResponse:
    unique_ids = list(dict.fromkeys(row_ids))
    rows = db.query(CustomerTableRow).filter(
        CustomerTableRow.table_id == table.id,
        CustomerTableRow.id.in_(unique_ids),
    ).all()
    if len(rows) != len(unique_ids):
        raise HTTPException(status_code=404, detail="部分客户记录不存在或不属于当前表格")
    deleted_count = len(rows)
    for row in rows:
        db.delete(row)
    table.row_count = max(0, (table.row_count or deleted_count) - deleted_count)
    table.updated_at = datetime.utcnow()
    db.commit()
    return BatchDeleteResponse(deleted_count=deleted_count, remaining_rows=table.row_count)


@router.get("", response_model=list[CustomerTableSummary])
async def list_customer_tables(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tables = db.query(CustomerTable).filter(
        CustomerTable.user_id == current_user.id
    ).order_by(CustomerTable.updated_at.desc(), CustomerTable.created_at.desc()).all()
    for table in tables:
        _refresh_legacy_table_schema(db, table)
    return [_summary(table) for table in tables]


@router.post("/import", response_model=CustomerTableImportResponse, status_code=status.HTTP_201_CREATED)
async def import_customer_table(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    filename = PureWindowsPath(file.filename or "").name
    if not filename:
        raise HTTPException(status_code=400, detail="请选择要上传的表格文件")
    contents = await file.read(MAX_UPLOAD_BYTES + 1)
    await file.close()
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件不能超过 10 MB")

    existing_tables = db.query(CustomerTable).filter(
        CustomerTable.user_id == current_user.id
    ).order_by(CustomerTable.updated_at.desc()).all()
    latest = existing_tables[0] if existing_tables else None
    template_columns = latest.columns if latest else None
    try:
        analyzed_tables = await analyze_tables(filename, contents, template_columns=template_columns)
    except CustomerTableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="表格分析失败，请稍后重试") from exc

    imported_tables = []
    added_rows, filled_cells, synced_tables = 0, 0, 0
    for analyzed in analyzed_tables:
        existing = next((table for table in existing_tables
                         if (table.source_filename or '').casefold() == filename.casefold()
                         and (table.source_sheet or '') == analyzed['source_sheet']), None)
        if existing:
            added, filled = complete_imported_table(existing, analyzed)
            _repair_customer_table_schema(existing)
            added_rows += added
            filled_cells += filled
            synced_tables += 1
            imported_tables.append(existing)
            continue
        table = CustomerTable(
            id=str(uuid.uuid4()), user_id=current_user.id, name=analyzed['name'],
            source_filename=filename, source_sheet=analyzed['source_sheet'],
            header_row=analyzed['header_row'], columns=analyzed['columns'], row_count=len(analyzed['rows']),
        )
        for item in analyzed['rows']:
            table.rows.append(CustomerTableRow(id=str(uuid.uuid4()), position=item['position'],
                                              cells=item['cells'], original_cells=item['original_cells'], uncertain=item['uncertain']))
        db.add(table)
        _repair_customer_table_schema(table)
        imported_tables.append(table)
        added_rows += len(analyzed['rows'])
    db.commit()
    return CustomerTableImportResponse(
        **_detail(imported_tables[0], page=1, page_size=DEFAULT_PAGE_SIZE).model_dump(),
        imported_tables=[_summary(table) for table in imported_tables], added_rows=added_rows,
        filled_cells=filled_cells, synced_tables=synced_tables,
    )


@router.get("/follow-up-archives", response_model=FollowUpArchiveResponse)
async def list_follow_up_archives(
    table_id: str = Query("", max_length=36),
    keyword: str = Query("", max_length=200),
    grade: str = Query("", max_length=80),
    archive_status: str = Query("all", pattern="^(all|practiced|unpracticed)$"),
    follow_up_from: Optional[str] = Query(None, max_length=32),
    follow_up_to: Optional[str] = Query(None, max_length=32),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List every imported customer with an archive/PDF availability flag.

    This is deliberately a separate view from the editable table: it is a
    searchable historical index rather than another editable customer sheet.
    """
    start_at = _archive_date_boundary(follow_up_from, "开始日期")
    end_at = _archive_date_boundary(follow_up_to, "结束日期", is_end=True)
    if start_at and end_at and start_at >= end_at:
        raise HTTPException(status_code=422, detail="结束日期必须晚于开始日期")

    tables = db.query(CustomerTable).filter(
        CustomerTable.user_id == current_user.id
    ).order_by(CustomerTable.updated_at.desc(), CustomerTable.created_at.desc()).all()
    available_tables = [_summary(table) for table in tables]
    if table_id:
        tables = [table for table in tables if table.id == table_id]
        if not tables:
            raise HTTPException(status_code=404, detail="客户表格不存在")
    for table in tables:
        _refresh_legacy_table_schema(db, table)

    customer_rows: list[tuple[dict[str, Any], CustomerTableRow]] = []
    for table in tables:
        for row in table.rows:
            customer_rows.append((_archive_customer(table, row), row))
    source_ids = {(customer["table_id"], customer["row_id"]) for customer, _ in customer_rows}
    sessions_by_source = _completed_follow_up_sessions(db, current_user.id, source_ids)
    available_grades = sorted({customer["grade"] for customer, _ in customer_rows if customer["grade"]})

    needle = keyword.strip().casefold()
    selected_grade = grade.strip().casefold()
    items: list[FollowUpArchiveItem] = []
    for customer, _row in customer_rows:
        key = (customer["table_id"], customer["row_id"])
        sessions = sessions_by_source.get(key, [])
        archive_type = "memo" if sessions else "advice"
        last_follow_up_at = (sessions[0].ended_at or sessions[0].created_at) if sessions else None
        if archive_status == "practiced" and not sessions:
            continue
        if archive_status == "unpracticed" and sessions:
            continue
        if start_at and (last_follow_up_at is None or last_follow_up_at < start_at):
            continue
        if end_at and (last_follow_up_at is None or last_follow_up_at >= end_at):
            continue
        searchable = " ".join([
            customer["name"], customer["grade"], customer["phone"], customer["subject"], customer["table_name"],
        ]).casefold()
        if needle and needle not in searchable:
            continue
        if selected_grade and selected_grade != customer["grade"].casefold():
            continue
        items.append(FollowUpArchiveItem(
            table_id=customer["table_id"],
            row_id=customer["row_id"],
            source_table=customer["table_name"],
            customer_name=customer["name"],
            grade=customer["grade"],
            phone=customer["phone"],
            subject=customer["subject"],
            follow_up_count=len(sessions),
            last_follow_up_at=last_follow_up_at,
            archive_type=archive_type,
        ))

    # Keep latest completed follow-ups first while retaining stable ordering for
    # customers who have not started a follow-up yet.
    items.sort(
        key=lambda item: (item.last_follow_up_at is not None, item.last_follow_up_at or datetime.min),
        reverse=True,
    )
    total = len(items)
    start = (page - 1) * page_size
    return FollowUpArchiveResponse(
        items=items[start:start + page_size],
        total=total,
        page=page,
        page_size=page_size,
        available_grades=available_grades,
        available_tables=available_tables,
    )


@router.post("/follow-up-archives/{table_id}/{row_id}/preparation", status_code=status.HTTP_204_NO_CONTENT)
def save_follow_up_preparation(
    table_id: str,
    row_id: str,
    body: ArchivePreparationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_row(db, table_id, row_id, current_user.id)
    _save_follow_up_preparation(db, current_user.id, table_id, row_id, body)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/follow-up-archives/{table_id}/{row_id}/pdf")
@router.post("/follow-up-archives/{table_id}/{row_id}/pdf")
async def get_follow_up_archive_pdf(
    table_id: str,
    row_id: str,
    body: Optional[ArchivePreparationRequest] = Body(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create the current customer's one consolidated memo/advice PDF."""
    table = _owned_table(db, table_id, current_user.id)
    row = _owned_row(db, table_id, row_id, current_user.id)
    customer = _archive_customer(table, row)
    sessions = _completed_follow_up_sessions(
        db, current_user.id, {(table_id, row_id)}
    ).get((table_id, row_id), [])
    saved = _linked_follow_up_sessions(db, current_user.id, {(table_id, row_id)}).get((table_id, row_id), [])
    historical_ids = {session.id for session in sessions}
    preparations = _archive_preparations_payload([session for session in saved if session.id not in historical_ids])
    if body:
        _save_follow_up_preparation(db, current_user.id, table_id, row_id, body)
    stored_preparation = _get_follow_up_preparation(db, current_user.id, table_id, row_id)
    if stored_preparation:
        preparations.insert(0, _follow_up_preparation_payload(stored_preparation))
    pdf_bytes = render_follow_up_archive_pdf(customer, _archive_sessions_payload(db, sessions), preparations)
    filename = "follow-up-memo.pdf" if sessions else "follow-up-advice.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "Content-Length": str(len(pdf_bytes)),
            "Cache-Control": "no-store",
        },
    )
@router.get("/{table_id}", response_model=CustomerTableDetail)
async def get_customer_table(
    table_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=200),
    search: str = Query("", max_length=200),
    pending_only: bool = Query(False),
    column_key: str = Query("", max_length=100),
    match: MatchMode = Query("contains"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    table = _owned_table(db, table_id, current_user.id)
    _refresh_legacy_table_schema(db, table)
    return _detail(table, page=page, page_size=page_size, search=search,
                   pending_only=pending_only, column_key=column_key, match=match)


@router.get("/{table_id}/rows/{row_id}/practice-profile")
def get_practice_profile(table_id: str, row_id: str, db: Session = Depends(get_db),
                         current_user: User = Depends(get_current_user)):
    row = _owned_row(db, table_id, row_id, current_user.id)
    table = db.get(CustomerTable, table_id)
    return {"table_name": table.name,
            "profile": enrollment_profile(table.columns or [], row.cells or {}, row.uncertain or []).model_dump()}


@router.patch("/{table_id}/rows/{row_id}", response_model=CustomerRowResponse)
async def update_customer_row(
    table_id: str,
    row_id: str,
    payload: RowUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    table = _owned_table(db, table_id, current_user.id)
    changes = _validate_cells(table, payload.cells)
    query = db.query(CustomerTableRow).filter_by(id=row_id, table_id=table_id)
    if db.get_bind().dialect.name == "sqlite":
        # SQLite ignores FOR UPDATE. Acquire the writer lock before reading JSON.
        query.update({CustomerTableRow.updated_at: CustomerTableRow.updated_at}, synchronize_session=False)
    row = query.populate_existing().with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="客户记录不存在")
    cells = dict(row.cells or {})
    if payload.expected_cells is not None:
        for key, value in changes.items():
            current = cells.get(key) or ""
            if current != payload.expected_cells.get(key) and current != value:
                db.rollback()
                raise HTTPException(status_code=409, detail={"column": key, "current": current})
    cells.update(changes)
    row.cells = cells

    reviewed_keys = set(payload.confirm_keys)
    reviewed_items = {(item.column_key, item.label, item.value) for item in payload.confirm_items}
    uncertain = []
    for item in (row.uncertain or []):
        value = dict(item)
        item_identity = (str(value.get("column_key") or ""), str(value.get("label") or ""), str(value.get("value") or ""))
        if payload.confirm_all or value.get("column_key") in reviewed_keys or item_identity in reviewed_items:
            value["reviewed"] = True
        uncertain.append(value)
    row.uncertain = uncertain
    db.commit()
    db.refresh(row)
    return _row_response(row)


@router.delete("/{table_id}/rows/{row_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_customer_row(
    table_id: str,
    row_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    table = _owned_table(db, table_id, current_user.id)
    row = _owned_row(db, table_id, row_id, current_user.id)
    db.delete(row)
    table.row_count = max(0, (table.row_count or 1) - 1)
    db.commit()
    return None


@router.post("/{table_id}/uncertain/confirm-all", response_model=BatchConfirmResponse)
async def confirm_all_uncertain_items(
    table_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    table = _owned_table(db, table_id, current_user.id)
    confirmed_count = _confirm_all_uncertain(db, table)
    db.refresh(table)
    return BatchConfirmResponse(
        confirmed_count=confirmed_count,
        remaining_count=_uncertain_count(table),
    )


@router.post("/{table_id}/rows/batch-delete", response_model=BatchDeleteResponse)
async def delete_customer_rows_batch(
    table_id: str,
    payload: BatchDeleteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    table = _owned_table(db, table_id, current_user.id)
    return _batch_delete_rows(db, table, payload.row_ids)


@router.post("/{table_id}/rows", response_model=CustomerRowResponse, status_code=status.HTTP_201_CREATED)
async def add_customer_row(
    table_id: str,
    payload: AddRowRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    table = _owned_table(db, table_id, current_user.id)
    cells = {str(column.get("key")): "" for column in (table.columns or [])}
    cells.update(_validate_cells(table, payload.cells))
    next_position = max((row.position for row in table.rows), default=0) + 1
    row = CustomerTableRow(
        id=str(uuid.uuid4()),
        table_id=table.id,
        position=next_position,
        cells=cells,
        original_cells={},
        uncertain=[],
    )
    db.add(row)
    table.row_count = (table.row_count or 0) + 1
    db.commit()
    db.refresh(row)
    return _row_response(row)


@router.post("/{table_id}/columns", response_model=CustomerTableDetail, status_code=status.HTTP_201_CREATED)
async def add_customer_column(
    table_id: str,
    payload: AddColumnRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    table = _owned_table(db, table_id, current_user.id)
    if len(table.columns or []) >= 80:
        raise HTTPException(status_code=422, detail="单张表最多支持 80 列")
    semantic_type = payload.semantic_type if payload.semantic_type in ALLOWED_TYPES else "text"
    key = f"col_{uuid.uuid4().hex[:12]}"
    columns = list(table.columns or [])
    columns.append({
        "key": key,
        "label": payload.label.strip(),
        "source_header": None,
        "semantic_type": semantic_type,
        "confidence": 1.0,
        "is_extra": True,
    })
    table.columns = columns
    for row in table.rows:
        cells = dict(row.cells or {})
        cells[key] = payload.initial_value
        row.cells = cells
    db.commit()
    db.refresh(table)
    return _detail(table, page=1, page_size=DEFAULT_PAGE_SIZE)


@router.get("/{table_id}/columns/derive-repeated-fields")
async def preview_repeated_customer_fields(
    table_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    table = _owned_table(db, table_id, current_user.id)
    changes: list[FieldChange] = []
    _organize_repeated_table_fields(table, preview=True, report=changes)
    duplicates = []
    for column in table.columns or []:
        counts = duplicate_counts(table.rows, column)
        if counts:
            duplicates.append({"key": column["key"], "label": column["label"],
                               "groups": len(counts), "rows": sum(counts.values())})
    return {"changes": changes, "duplicates": duplicates}


@router.post("/{table_id}/columns/derive-repeated-fields", response_model=OrganizationResult)
async def derive_repeated_customer_fields(
    table_id: str,
    payload: Optional[FieldSelection] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    table = _owned_table(db, table_id, current_user.id)
    changes: list[FieldChange] = []
    if payload is None:
        # Older clients request the conservative automatic pass.
        _refresh_legacy_table_schema(db, table)
    else:
        labels = set(payload.labels)
        _organize_repeated_table_fields(table, labels=labels, report=changes)
        if {item.label for item in changes} != labels:
            db.rollback()
            raise HTTPException(status_code=409, detail="可整理的字段已变化，请重新扫描")
        db.commit()
        db.refresh(table)
    detail = _detail(table, page=1, page_size=DEFAULT_PAGE_SIZE)
    return OrganizationResult(**detail.model_dump(), changes=changes)


@router.patch("/{table_id}/columns/{column_key}", response_model=CustomerTableSummary)
async def rename_customer_column(
    table_id: str,
    column_key: str,
    payload: RenameColumnRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    table = _owned_table(db, table_id, current_user.id)
    columns = list(table.columns or [])
    for column in columns:
        if column.get("key") == column_key:
            column["label"] = payload.label.strip()
            table.columns = columns
            db.commit()
            db.refresh(table)
            return _summary(table)
    raise HTTPException(status_code=404, detail="列不存在")


@router.delete("/{table_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_customer_table(
    table_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    table = _owned_table(db, table_id, current_user.id)
    db.delete(table)
    db.commit()
    return None
