"""Map a reviewed CRM row to an editable admissions practice profile."""
import re

from app.services.sales_participants import CUSTOMER_NAME_HEADERS, is_salesperson_column, customer_name_from_columns
from app.services.books import mask_personal
from app.services.school_context import clean_school_hint, school_in_notes, is_school
from app.services.preparation import PreparationProfile
from app.services.learner_details import confirmed_grade, fill_contact_details


# An enrolled course, an intention and the course being offered are separate facts.
HEADERS = {
    "customer_name": (*CUSTOMER_NAME_HEADERS, "客户"),
    "student_name": ("学生姓名", "学员姓名", "学生名字", "学员名字", "孩子姓名", "学生", "学员"),
    "target": ("沟通对象", "沟通对象身份", "服务对象", "客户身份", "身份", "职务", "角色", "与学生关系"),
    "grade": ("年级", "所在年级", "就读年级", "学生年级", "学段", "就读学段", "学生学段", "教育阶段", "学段/年级", "学段／年级"),
    "subject": ("学科", "科目", "意向学科", "需求学科", "薄弱学科"),
    "school": ("学校", "客户学校", "就读学校", "所在学校", "学生学校", "孩子学校", "在读学校", "学校名称", "学生就读学校", "就读校名", "所在院校"),
    "organization": ("校区", "所在校区", "所属机构", "机构", "客户机构", "公司", "关联公司", "关联机构"),
    "needs": ("学科状况", "学科学习状况", "学习情况", "学习需求", "学习困难", "客户需求", "痛点", "需求"),
    "product": ("拟推荐课程", "意向课程", "课程名称", "推销产品", "产品或服务", "产品名称", "课程", "产品", "班型"),
    "enrolled_course": ("已报课程", "已报名课程", "在读课程", "在读班型"),
    "enrollment_intent": ("报名或续班意向", "报名意向", "续班意向", "续费意向", "意向程度"),
    "current_progress": ("当前报名状态", "报名状态", "跟进状态", "回访状态", "当前进度", "回访进度", "当前跟进进度", "最新进展", "跟进进度", "阶段", "跟进标签", "是否到店", "到店日期", "体验课程日期"),
    "history_summary": ("家长沟通备注", "沟通备注", "沟通记录", "跟进记录", "历史沟通摘要", "历史沟通", "历史记录", "沟通历史", "历史跟进", "备用信息", "备注"),
    "preferences": ("家长顾虑", "学生顾虑", "家长关注点", "关注点", "顾虑", "偏好"),
    "last_contact": ("最近联系日期", "最近联系时间", "上次联系日期", "最后跟进时间"),
    "next_step": ("下一步跟进安排", "下一步跟进", "下次跟进", "下一步"),
    "goal": ("本次练习目标", "回访目标", "练习目标", "回访预期"),
}
FIELD_BY_HEADER = {header: field for field, headers in HEADERS.items() for header in headers}


# 原表头优先，兼容 Excel 的换行、重复列后缀及“第 2 次回访内容”等表头。
_HISTORY = re.compile(r"(?:沟通|回访|跟进|跟踪|联系|电访|外呼)(?:记录|内容|情况|结果|备注|纪要|详情|反馈)|电话回访$|第[一二三四五六七八九十0-9]+次(?:回访|跟进|沟通)$")
_CONTACT = re.compile(r"电话|手机|联系方式|微信|邮箱|住址")
_STAFF = re.compile(r"员工|销售员|跟进人|负责人姓名|分配顾问|分配老师|^TMK(?:姓名|人员|老师|负责人)?$", re.I)


def _field(label):
    if _HISTORY.search(label):
        return "history_summary"
    return FIELD_BY_HEADER.get(re.sub(r"[（(]\d+[）)]$", "", label))


def enrollment_profile(columns, cells, uncertain=()):
    return enrollment_details(columns, cells, uncertain)[0]


def enrollment_details(columns, cells, uncertain=()):
    """仅编辑页读取额外的核对信息，号码和长记录不进入对练参数。"""
    pending = {item.get("column_key") for item in uncertain if not item.get("reviewed")}
    values, extras = {}, []
    contact_hint = ""
    pending_labels = []
    for column in columns:
        key = column["key"]
        value = str(cells.get(key) or "").strip()
        labels = [re.sub(r"\s+", "", str(column.get(k) or "")) for k in ("source_header", "label")]
        label = labels[0] or labels[1] or key
        if not value or is_salesperson_column(column) or any(_STAFF.search(name) for name in labels):
            continue
        field = _field(labels[0]) or _field(labels[1])
        if field != "history_summary" and (column.get("semantic_type") in ("phone", "email") or
                                            any(_CONTACT.search(name) for name in labels)):
            if not contact_hint and key not in pending and re.fullmatch(
                    r"(?:家长|客户|学生|学员|联系人)?(?:联系电话|联系方式|手机号|手机号码|电话|手机)", label):
                digits = re.sub(r"[\s()-]", "", value)
                if re.fullmatch(r"(?:\+86)?\d{7,12}", digits):
                    contact_hint = "尾号 " + digits[-4:]
            continue
        if field in ("customer_name", "student_name", "school") and value in {
            "未知", "待补充", "待确认", "不详", "无", "-", "不清楚", "不知道", "待了解"
        }:
            continue
        value = mask_personal(value) if field not in ("customer_name", "student_name") else value
        if key in pending:
            if field:
                pending_labels.append(label)
            else:
                extras.append(f"{label}（待核对）：{value}")
            continue
        if field == "school":
            value = clean_school_hint(value)
            if not value:
                continue
        if field == "product" and re.search(r"(暂无|尚无|没有|无|暂不).*(意向|报名|续班)", value):
            field = "enrollment_intent"
        if field:
            entries = values.setdefault(field, [])
            if value not in entries:
                entries.append(value)
        else:
            extras.append(f"{label}：{value}")
    profile = {field: "；".join(items)[:1000] for field, items in values.items()}
    profile["grade"] = confirmed_grade(*values.get("grade", []))
    if len(values.get("customer_name", [])) > 1:
        reviewed = [column for column in columns if column["key"] not in pending]
        profile["customer_name"] = customer_name_from_columns(reviewed, cells) or values["customer_name"][0]
    students = values.get("student_name", [])
    if not profile.get("customer_name") and len(students) == 1:
        student = students[0]
        role = profile.get("target", "学生家长")
        if len(student) <= 50 and not re.search(r"[、；;，,／/]|\d{7}", student):
            if role in ("学生", "学生本人", "学员", "本人"):
                profile["customer_name"] = student
            elif role in ("家长", "学生家长", "爸爸", "父亲", "妈妈", "母亲", "学生爸爸", "学生妈妈"):
                suffix = role.removeprefix("学生")
                profile["customer_name"] = student if student.endswith(("家长", "爸爸", "妈妈")) else student + suffix
    history = "；".join(values.get("history_summary", []))
    if not profile.get("school") and not any(_field(label) == "school" for label in pending_labels):
        school = school_in_notes(history)
        if school:
            profile["school"] = school
        elif is_school(profile.get("organization", "")):
            profile["school"] = profile["organization"]
    if profile.get("school"):
        profile.setdefault("organization", profile["school"])
    profile.setdefault("target", "学生家长")
    fill_contact_details(profile)
    prepared = PreparationProfile(**profile, industry="教育培训", extras="；".join(extras)[:1000])
    return prepared, {
        "contact_hint": contact_hint,
        "full_history": history if len(history) > 1000 else "",
        "pending_labels": pending_labels,
    }
