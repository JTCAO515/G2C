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

# 回答用哪种文字写（#2648 E-3：格式由代码判，不交给评委）。数汉字和拉丁字母，网址不算；
# 中文回答夹着英文专名、英文回答里教几句中文，都不会翻车，所以阈值取宽。
_URL = re.compile(r'https?://[\x21-\x7e]+')
_HAN = re.compile('[\u4e00-\u9fff]')
_LATIN = re.compile('[A-Za-z]')
LANGUAGE_DEFAULT_SHARE = {'zh': 0.3, 'en': 0.85}  # 汉字占比至少 30%；拉丁字母占比至少 85%
LANGUAGE_MIN_LETTERS = 8  # 字母总数少于这个数，看不出语言，不判不通过


def language_share(text):
    """(汉字数, 拉丁字母数)。"""
    plain = _URL.sub(' ', text)
    return len(_HAN.findall(plain)), len(_LATIN.findall(plain))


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
    if fn == 'length':
        size = len(text.strip())
        low, high = check.get('min_chars', 0), check.get('max_chars')
        if size < low:
            return False, f'回答只有 {size} 字，少于 {low}'
        if high is not None and size > high:
            return False, f'回答 {size} 字，超过 {high}'
        return True, ''
    if fn == 'language':
        han, latin = language_share(text)
        total = han + latin
        if total < LANGUAGE_MIN_LETTERS:
            return True, ''
        want = check['lang']
        share = (han if want == 'zh' else latin) / total
        need = check.get('min_share', LANGUAGE_DEFAULT_SHARE[want])
        name = {'zh': '中文', 'en': '英文'}[want]
        return share >= need, '' if share >= need else f'回答应以{name}为主，实际{name}字符占 {share:.1%}，低于 {need:.0%}'
    if fn == 'max_questions':
        # 数问号（中英），不数没带问号的疑问句；用来拦“连环追问”，不判追问该不该问（那是评委的事）
        count = len(re.findall(r'[?？]', re.sub(r'https?://[\x21-\x7e]+', '', text)))  # 链接里的 ? 不算
        return count <= check['limit'], '' if count <= check['limit'] else f"问号 {count} 个，超过 {check['limit']}"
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
