"""Tolerant structured extraction and conservative local recovery."""
import json
import re
from app.services.school_context import extract_school
from app.services.learner_details import confirmed_grade, fill_contact_details

ALIASES = {
    'student_name': ['student_name', '学生姓名', '学员姓名'],
    'grade': ['grade', '学段／年级', '年级', '学段'],
    'subject': ['subject', '关注学科', '薄弱学科', '学科'],
    'enrolled_course': ['enrolled_course', '已报课程', '在读课程'],
    'enrollment_intent': ['enrollment_intent', '报名或续班意向', '报名意向', '续班意向'],
    'current_progress': ['current_progress', '当前报名状态', '当前进度'],
    'history_summary': ['history_summary', '家长沟通备注', '沟通记录', '历史沟通摘要'],
    'last_contact': ['last_contact', '最近联系日期'],
    'next_step': ['next_step', '下一步跟进安排'],
    'follow_up_expectation': ['follow_up_expectation', '回访目标', '回访预期'],
    'scale': ['scale', '客户规模', '公司规模', '规模'],
    'customer_name': ['customer_name', '沟通联系人', '家长联系人', '客户姓名'],
    'industry': ['industry', '推销行业', '行业'],
    'product': ['product', '拟推荐课程或服务', '拟推荐课程', '产品或服务', '比较的产品或班型', '推销产品', '产品'],
    'target': ['target', '沟通对象身份', '对象身份／职务', '对象身份/职务', '客户身份／职务', '推销对象', '对象'],
    'organization': ['organization', '就读学校／校区', '关联公司／机构', '客户所属机构／关联人物', '公司', '机构'],
    'needs': ['needs', '学习情况与需求', '学科学习状况', '需求与使用场景', '对象需求', '需求'],
    'preferences': ['preferences', '家长或学生顾虑', '喜好与顾虑', '喜好', '顾虑'],
    'goal': ['goal', '本次沟通目标', '本次练习目标', '练习目标', '目标'],
    'school': ['school', '客户学校', '就读学校', '所在学校', '学校'],
    'price_brand_a': ['price_brand_a', 'A·我方品牌／机构', 'A品牌', '我方品牌'],
    'price_brand_b': ['price_brand_b', 'B·对比品牌／机构', 'B品牌', '对比品牌'],
    'price_brand_c': ['price_brand_c', 'C·其他对比品牌／机构', 'C品牌', '其他对比品牌'],
    'price_comparison_aspect': ['price_comparison_aspect', '价格比较方面'],
    'price_concern': ['price_concern', '客户的具体价格顾虑', '价格顾虑'],
}

SUBJECTS = ('数学', '英语', '语文', '物理', '化学', '生物', '历史', '地理', '政治', '科学')


def subjects_in(text):
    return '、'.join(subject for subject in SUBJECTS if subject in text)


def course_for_subject(subject):
    """Offer a generic editable course only when the subject is recognizable."""
    recognized = subjects_in(subject)
    return f'{recognized}课程' if recognized else ''

def parse_extraction(raw):
    if not isinstance(raw, str):
        raise ValueError('Invalid model output')
    text = re.sub(r'<think>.*?</think>', '', raw, flags=re.S | re.I)
    decoder = json.JSONDecoder()
    for match in re.finditer(r'\{', text):
        try:
            data, _ = decoder.raw_decode(text[match.start():])
        except ValueError:
            continue
        for wrapper in ('profile', 'data', 'information'):
            if isinstance(data.get(wrapper), dict):
                data = data[wrapper]
                break
        result = {}
        for key, aliases in ALIASES.items():
            for alias in aliases:
                if alias not in data:
                    continue
                value = data[alias]
                if isinstance(value, list):
                    value = '；'.join(item for item in value if isinstance(item, str))
                if value is None:
                    value = ''
                if isinstance(value, str):
                    result[key] = value.strip()[:1000]
                    break
        if result:
            return result
    raise ValueError('No structured fields')

def extract_explicit_information(message):
    """Only recover explicit labelled values and narrow sales sentence patterns."""
    result = {}
    mentioned_subjects = subjects_in(message)
    if mentioned_subjects:
        result['subject'] = mentioned_subjects
    school_name = extract_school(message)
    if school_name:
        result['school'] = school_name
        result['organization'] = school_name
    clauses = re.split(r'[,，;；。\n]+', message)
    grades = []
    for clause in clauses:
        clause = clause.strip()
        if not clause:
            continue
        contact = re.sub(r'^(?:沟通联系人|家长联系人|联系人)(?:是|为|[:：])\s*', '', clause)
        candidate = {'customer_name': contact}
        fill_contact_details(candidate)
        if candidate.get('student_name'):
            result.setdefault('customer_name', contact)
        grade_phrase = re.fullmatch(r'(?:孩子|学生|学员)?(?:目前|现在|今年)?(?:就读于|就读|在读|读|上)?'
                                    r'(小学|初中|高中)?([一二三四五六七八九十\d]{1,3}年级|初[一二三]|高[一二三])', clause)
        if grade_phrase:
            grades.append(''.join(grade_phrase.groups(default='')))
        embedded_grade = re.search(r'(小学|初中|高中)[一二三四五六七八九十\d]{1,2}年级|[初高][一二三]', clause)
        if embedded_grade:
            grades.append(embedded_grade[0])
        conversation = re.match(r'^(?:与|跟|向)(.+?)(?:沟通|交流|介绍|推荐|推销)', clause)
        if conversation and re.search(r'家长|爸爸|妈妈|学生|客户', conversation[1]):
            result.setdefault('target', conversation[1].strip())
        learning = re.match(r'^(?:孩子|学生|学员)(.+(?:较弱|薄弱|困难|跟不上|需提高|需要提高|想提高|想提升|需要提升).*)$', clause)
        if learning:
            result.setdefault('needs', clause)
        practice_goal = re.match(r'^(?:本次|这次)(?:沟通)?(?:想|希望|计划|准备|目标(?:是|为|[:：]))\s*(.+)$', clause)
        if practice_goal:
            result.setdefault('goal', practice_goal[1].strip())
        for key, aliases in ALIASES.items():
            for alias in aliases:
                match = re.match(re.escape(alias) + r'\s*[:：]\s*(.+)$', clause)
                if match:
                    result[key] = match[1].strip()[:1000]
                    if key == 'grade':
                        grades.append(result[key])
        product = re.match(r'^(?:我(?:想|要|准备)?|我们(?:想|要|准备)?)?(?:推销|销售|介绍)(?!对象)(?:的产品是|的是)?\s*(.+)$', clause)
        if product:
            result.setdefault('product', product[1].strip())
        target = re.match(r'^(?:推销对象|销售对象|对象|客户)(?:是|为)\s*(.+)$', clause)
        if target:
            value = target[1]
            school = re.match(r'就读于(.+?(?:学校|中学|小学|大学))的(.+)$', value)
            if school:
                result.setdefault('organization', school[1])
                result.setdefault('school', school[1])
                value = school[2]
            result.setdefault('target', value)
        need = re.match(r'^(?:家长|客户|对方)(?:想让|希望|需要|想要)(.+)$', clause)
        if need:
            result.setdefault('needs', need[1].strip())
        for key, patterns in (
            ('price_brand_a', (r'^(?:A|我方)\s*(?:品牌|机构)?\s*(?:是|为)\s*(.+)$',)),
            ('price_brand_b', (r'^(?:B|对比)\s*(?:品牌|机构)?\s*(?:是|为)\s*(.+)$',)),
            ('price_brand_c', (r'^(?:C|其他对比)\s*(?:品牌|机构)?\s*(?:是|为)\s*(.+)$',)),
        ):
            for pattern in patterns:
                match = re.match(pattern, clause)
                if match:
                    result.setdefault(key, match[1].strip())
        aspect = re.search(r'在(.+?)(?:方面)?(?:有|存在).*?顾虑', clause)
        if aspect:
            result.setdefault('price_comparison_aspect', aspect[1].strip())
        concern = re.search(r'^(?:(?:客户|对方)(?:认为|觉得|担心|表示)|(?:认为|觉得|担心|表示))\s*(.+)$', clause)
        if concern:
            result.setdefault('price_concern', concern[1].strip())
    if re.search(r'(数学|英语|语文|物理|化学).*(课|辅导)', result.get('product', '')):
        result.setdefault('industry', '教育培训')
    if grades:
        result['grade'] = confirmed_grade(*grades)
    return {key: value[:1000] for key, value in result.items()}
