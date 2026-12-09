"""去标识（#2647）。演练里的人物都是虚构的，这里去掉的是能指向真实账号、设备和联系方式的内容。"""
import re

RULES = (
    (re.compile(r'G2C\s*[@＠]\s*\d+'), '[测试账号]'),
    (re.compile(r'[\w.+-]+@[\w-]+(\.[\w-]+)+'), '[邮箱]'),
    (re.compile(r'\b[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\b', re.I), '[设备号]'),
    (re.compile(r'(?<!\d)(\+?\d[\d -]{9,}\d)(?!\d)'), '[号码]'),
    (re.compile(r'\b[A-Z]{1,2}\d{7,9}\b'), '[证件号]'),
    (re.compile(r'\bD\d-[0-9a-f]{12}\.[\w-]+'), '[邀请码]'),
)


def scrub(text):
    for pattern, replacement in RULES:
        text = pattern.sub(replacement, text)
    return text


def findings(text):
    return [m.group(0) for pattern, _ in RULES for m in pattern.finditer(text)]
