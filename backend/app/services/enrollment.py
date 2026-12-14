"""Map a reviewed CRM row to an editable admissions practice profile."""
import re

from app.services.sales_participants import CUSTOMER_NAME_HEADERS, is_salesperson_column, customer_name_from_columns
from app.services.preparation import PreparationProfile
from app.services.learner_details import confirmed_grade, fill_contact_details


# An enrolled course, an intention and the course being offered are separate facts.
HEADERS = {
    "customer_name": (*CUSTOMER_NAME_HEADERS, "客户"),
    "student_name": ("学生姓名", "学员姓名", "学生", "学员"),
    "target": ("沟通对象", "沟通对象身份", "服务对象", "客户身份", "身份", "职务", "角色", "与学生关系"),
    "grade": ("年级", "所在年级", "就读年级", "学生年级", "学段", "就读学段", "学生学段", "教育阶段", "学段/年级", "学段／年级"),
    "subject": ("学科", "科目", "意向学科", "需求学科", "薄弱学科"),
    "school": ("学校", "客户学校", "就读学校", "所在学校", "学生学校", "孩子学校"),
    "organization": ("学校", "所在学校", "就读学校", "校区", "所在校区", "所属机构", "机构", "客户机构", "公司", "关联公司", "关联机构"),
    "needs": ("学科状况", "学科学习状况", "学习情况", "学习需求", "学习困难", "客户需求", "痛点", "需求"),
    "product": ("拟推荐课程", "意向课程", "课程名称", "推销产品", "产品或服务", "产品名称", "课程", "产品", "班型"),
    "enrolled_course": ("已报课程", "已报名课程", "在读课程", "在读班型"),
    "enrollment_intent": ("报名或续班意向", "报名意向", "续班意向", "续费意向", "意向程度"),
    "current_progress": ("当前报名状态", "报名状态", "跟进状态", "当前进度", "跟进进度", "阶段", "跟进标签", "是否到店", "到店日期", "体验课程日期"),
    "history_summary": ("家长沟通备注", "沟通备注", "沟通记录", "跟进记录", "历史沟通摘要", "历史沟通", "备用信息", "备注"),
    "preferences": ("家长顾虑", "学生顾虑", "家长关注点", "关注点", "顾虑", "偏好"),
    "last_contact": ("最近联系日期", "最近联系时间", "上次联系日期", "最后跟进时间"),
    "next_step": ("下一步跟进安排", "下一步跟进", "下次跟进", "下一步"),
    "goal": ("本次练习目标", "回访目标", "练习目标", "回访预期"),
}
FIELD_BY_HEADER = {header: field for field, headers in HEADERS.items() for header in headers}

# 表头不完全一致时的兜底匹配：按顺序取第一条命中的规则，越具体的规则越靠前。
# 注意：姓名类关键词只写「xx姓名」，不写裸的「学生/家长」，否则「孩子年级」
# 会被误判成学生姓名、「家长顾虑」会被误判成家长姓名。
KEYWORD_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("student_name", ("学生姓名", "学员姓名", "孩子姓名", "学生名字", "学员名字")),
    ("customer_name", ("家长姓名", "家长联系人", "联系人姓名", "客户姓名", "客户名", "姓名", "家长", "联系人")),
    ("needs", ("学科状况", "学习状况", "学习情况", "学习需求", "学习困难", "客户需求", "痛点", "需求")),
    ("grade", ("年级", "学段")),
    ("subject", ("学科", "科目")),
    ("enrollment_intent", ("报名意向", "续班意向", "续费意向", "意向程度", "报名或续班意向")),
    ("enrolled_course", ("已报课程", "在读课程", "在读班型", "已报名课程")),
    ("current_progress", ("当前进度", "跟进状态", "报名状态", "跟进进度", "跟进标签")),
    ("preferences", ("顾虑", "关注点", "偏好")),
    ("history_summary", ("沟通记录", "沟通备注", "跟进记录", "历史沟通", "备注")),
    ("last_contact", ("最近联系", "上次联系", "最后跟进")),
    ("next_step", ("下一步", "下次跟进")),
    ("goal", ("练习目标", "回访目标", "本次目标")),
    ("school", ("学校", "校区", "就读")),
    ("organization", ("机构", "公司", "单位")),
    ("product", ("意向课程", "拟推荐课程", "课程", "产品", "班型")),
    ("target", ("沟通对象", "身份", "角色", "职务")),
)


def _match_by_keyword(text: str) -> str | None:
    for field, keywords in KEYWORD_RULES:
        if any(keyword in text for keyword in keywords):
            return field
    return None


def enrollment_profile(columns, cells, uncertain=()):
    pending = {item.get("column_key") for item in uncertain if not item.get("reviewed")}
    values, extras = {}, []
    for column in columns:
        key = column["key"]
        value = str(cells.get(key) or "").strip()
        labels = [str(column.get(k) or "").strip() for k in ("label", "source_header")]
        label = labels[0] or labels[1] or key
        if not value or is_salesperson_column(column) or re.search("电话|手机|微信|邮箱|住址|员工|销售员|跟进人|负责人姓名", label):
            continue
        field = next((FIELD_BY_HEADER[name] for name in labels if name in FIELD_BY_HEADER), None)
        if not field:
            # 表头写法不标准时（如「孩子年级」「在读班型」）按关键词兜底
            field = _match_by_keyword("".join(labels))
        if not field and any(re.search("沟通记录|跟进记录", name) for name in labels):
            field = "history_summary"
        if key in pending:
            extras.append(f"{label}（待核对）：{value}")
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
    if not profile.get("customer_name") and profile.get("student_name") and profile.get("target") in ("学生", "学生本人"):
        profile["customer_name"] = profile["student_name"]
    if profile.get("school"):
        profile.setdefault("organization", profile["school"])
    if profile.get("organization"):
        profile.setdefault("school", profile["organization"])
    profile.setdefault("target", "学生家长")
    fill_contact_details(profile)
    return PreparationProfile(**profile, industry="教育培训", extras="；".join(extras)[:1000])
