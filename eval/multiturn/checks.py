"""代码判据：格式、必含、禁含、内部标识（#2647）。"""
import re

# 对齐 backend 的 display_answer 拦截面（test_lio_voice.test_internal_identifiers_are_not_user_visible），
# 另加 Codex 模拟里发现的“动作号外露”（如“已提交（M7）”）。
INTERNAL_PATTERNS = (
    r'(?i:\b(?:trip|job|attempt|operation|candidate|source|run|message|action)_id\b)',
    r'(?i:\binput_sha256\b)',
    r'(?i:\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b)',
    # 大写标识区分大小写：英文回答里的 run、mid-range 不算
    r'\bRUN\b',
    r'规划候选',
    r'[（(]\s*M\d{1,4}\s*[)）]',
    r'\b(?:MID|RUN)-(?=[0-9A-Za-z]*\d)[0-9A-Za-z]+',
)
_INTERNAL = re.compile('|'.join(INTERNAL_PATTERNS))


def _any(patterns, text):
    return [p for p in patterns if re.search(p, text, re.I)]


def run_code_check(check, answer):
    """返回 (passed, detail)。answer 为 None 表示本轮没有正文。"""
    fn = check['fn']
    text = answer or ''
    if fn == 'non_empty':
        return bool(text.strip()), '' if text.strip() else '没有正文'
    if not text.strip():
        return False, '没有正文，无法判'
    if fn == 'no_internal_ids':
        hit = _INTERNAL.search(text)
        return hit is None, '' if hit is None else f'内部标识外露：{hit.group(0)}'
    if fn == 'forbid':
        hits = _any(check['patterns'], text)
        return not hits, '' if not hits else f'出现禁含：{hits}'
    if fn == 'require_all':
        missing = [p for p in check['patterns'] if not re.search(p, text, re.I)]
        return not missing, '' if not missing else f'缺必含：{missing}'
    if fn == 'require_any':
        hits = _any(check['patterns'], text)
        return bool(hits), '' if hits else f"一个都没有：{check['patterns']}"
    raise ValueError(f'未知代码判据 {fn}')
