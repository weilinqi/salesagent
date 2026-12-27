"""Resolve admissions fields from explicit contact and grade data."""
import re


def fill_contact_details(values):
    contact = values.get("customer_name", "").strip()
    target = values.get("target", "")
    if not contact:
        return
    father = r"爸爸|父亲|爸$|\b(?:dad|father)\b"
    mother = r"妈妈|母亲|妈$|\b(?:mom|mum|mother)\b"
    dad = bool(re.search(father, contact, re.I))
    mom = bool(re.search(mother, contact, re.I))
    if target in ("父亲", "爸爸", "母亲", "妈妈"):
        values["target"] = "学生爸爸" if target in ("父亲", "爸爸") else "学生妈妈"
    elif target in ("", "家长", "学生家长"):
        values["target"] = ("学生爸爸" if dad else "学生妈妈") if dad != mom else "学生家长"
    if values.get("student_name") or (dad and mom) or target in ("学生", "学生本人"):
        return
    name_pattern = r"([\u3400-\u9fff]{2,4}?|[A-Za-z]+(?:[ -][A-Za-z]+){0,2}?)"
    relation = r"(?:爸爸|妈妈|父亲|母亲|家长|爸|妈|\b(?:dad|father|mom|mum|mother|parent))"
    match = re.fullmatch(name_pattern + r"(?:的|['’]s)?\s*" + relation, contact, re.I)
    if not match:
        match = re.fullmatch(relation + r"\s+of\s+" + name_pattern, contact, re.I)
    if match:
        name = match[1].removesuffix("的")
        if len(name) >= 2 and not re.search(r"孩子|学生|学员|同学|家长|爸爸|妈妈|先生|女士|年级|家里|我是|某某|未知|[一二三四五六七八九]班", name):
            values["student_name"] = name


NUMBERS = ("一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二")


def confirmed_grade(*parts):
    stages, grades = set(), set()
    for part in parts:
        part = re.sub(r'^[：:\s]+|(?:了|培优)$', '', part or '')
        if re.fullmatch(r'\d{4}[/.-]\d{1,2}[/.-]\d{1,2}.*', part):
            continue
        part = re.sub(r'年[纪及]', '年级', part)
        part = re.sub(r'^(?:开学|新)(?=[小初高一二三四五六七八九十1-9])', '', part)
        part = re.sub(r'^小([一二三四五六1-6])$', r'小学\1年级', part)
        part = re.sub(r'^([高初])([123])$', lambda m: m[1] + NUMBERS[int(m[2])-1], part)
        for token in re.split(r"[；;、/／,，]|或者|或", part or ""):
            token = token.strip()
            if not token or re.search(r"未知|不详|待确认|待补充|不清楚|可能|疑似|[?？]", token):
                continue
            match = re.fullmatch(r"(小学|初中|高中|幼儿园)?\s*(\d{1,2}|[一二三四五六七八九十]{1,2})?(?:年级)?", token)
            if match:
                stage, number = match.groups()
                if stage:
                    stages.add(stage)
                if number:
                    if number in NUMBERS:
                        grades.add(NUMBERS.index(number) + 1)
                    elif number.isdigit():
                        grades.add(int(number))
            else:
                grades.add(token)
    stage = next(iter(stages)) if len(stages) == 1 else ""
    if len(grades) != 1:
        return stage
    grade = grades.pop()
    number = NUMBERS[grade-1] if isinstance(grade, int) and 1 <= grade <= 12 else str(grade)
    if number in NUMBERS:
        if stage:
            return stage + number + "年级"
        if any("年级" in part or number in part for part in parts if part):
            return number + "年级"
    grade = str(grade)
    if stage and grade.startswith({"小学": "小", "初中": "初", "高中": "高", "幼儿园": "幼"}[stage]):
        return grade
    return grade if not stage else stage
