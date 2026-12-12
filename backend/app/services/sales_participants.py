"""Keep seller-side table fields separate from the simulated customer."""
import re

CUSTOMER_NAME_HEADERS = ("家长联系人", "沟通联系人", "客户名称", "客户姓名", "客户名", "家长姓名", "家长信息", "家长", "学生家长", "联系人姓名", "联系人", "姓名")
SELLER_HEADERS = (
    "接待人", "接待员", "接待人员", "员工", "员工姓名", "使用者", "使用人", "操作人", "操作员",
    "销售", "推销", "接待", "销售员", "销售人员", "销售姓名", "销售经理", "推销员", "推销方", "业务员", "顾问", "课程顾问",
    "跟进人", "负责人", "经办人", "客户经理",
)


def is_salesperson_column(column: dict) -> bool:
    for key in ("label", "source_header"):
        label = re.sub(r"\s+", "", str(column.get(key) or "")).split("（", 1)[0].split("(", 1)[0]
        if any(label == role or label in {role + suffix for suffix in ("姓名", "名称", "电话", "联系方式", "手机")}
               for role in SELLER_HEADERS):
            return True
    return False


def customer_name_from_columns(columns: list[dict], cells: dict) -> str:
    for header in CUSTOMER_NAME_HEADERS:
        for column in columns:
            if is_salesperson_column(column):
                continue
            labels = [re.sub(r"\s+", "", str(column.get(key) or "")) for key in ("label", "source_header")]
            value = str(cells.get(column.get("key")) or "").strip()
            if header in labels and value:
                return value
    return ""
