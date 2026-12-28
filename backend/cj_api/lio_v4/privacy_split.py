"""Trusted-boundary mixed privacy command splitter & sensitive constraint guard for G2C v4 (Build 109 Phase 1-B).

Covers Adversarial Cases #08, #09, #18, #19, #20:
- Canonical pre-normalization (``Cc``/``Cf`` stripping + NFKC + Traditional->Simplified Chinese) at
  trusted-boundary entry before OCR envelope checks, clause splitting, and privacy rule matching,
  while retaining original raw variants and multilingual aliases in ``redact_tokens``.
- Unified bilingual clause splitter (no brittle residual-verb allowlist): handles forward & reverse
  clauses, full/half-width punctuation, zero-width obfuscation, Traditional Chinese, code-switching,
  and explicit whole-memory erasure commands without crashing on static zero-echo confirmations.
- Produces a two-phase atomic execution plan:
  1. ``PrivacyRevocationPlan``: in one short transaction installs irreversible prohibition records,
     advances ``epoch``, and emits idempotent cleanup intents; for targets that never became Memory
     items, emits ``stop_citing_source`` with equivalent fence protection and NEVER falsely claims
     "erased from Memory".
  2. ``ResidualIntent``: clean, redacted residual request bound to restart cleanly under the new
     post-revocation ``epoch``.
- Companion vs. self sensitive constraint separation (Adversarial #18): attributes companion needs
  (e.g. ``妈妈用轮椅`` + subsequent pronoun ``她``/``she``) strictly to ``companion:*`` + schema-3
  ``trip_info``, fails closed on missing journey/day identifiers, and never attributes third-person
  pronouns to ``self``.
- Menu OCR prompt-injection quarantine (Simplified + Traditional + zero-width/NFKC) & runtime
  ``medical`` write blocker (normalizing all fields + recursive ``payload`` inspection, Adversarial #20).
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from hashlib import sha256
import inspect
import re
import secrets
import unicodedata
from typing import Any

from cj_api.lio_harness.visual import sanitize_screen_ocr
from .dispatch_permit import (
    AccountDispatchPermitGate,
    AlreadyDispatchedBoundary,
)
from .lock_barrier import AccountLockBarrier, MemoryEpochState, validate_scope


# --- Canonical Traditional -> Simplified map for privacy / OCR / medical / travel matching ------------------

_TRAD_TO_SIMP_PAIRS: tuple[tuple[str, str], ...] = (
    ('記', '记'), ('憶', '忆'), ('刪', '删'), ('離', '离'), ('麗', '丽'), ('館', '馆'),
    ('順', '顺'), ('換', '换'), ('規', '规'), ('則', '则'), ('並', '并'), ('過', '过'),
    ('輪', '轮'), ('體', '体'), ('語', '语'), ('視', '视'), ('訊', '讯'), ('隱', '隐'),
    ('錄', '录'), ('歷', '历'), ('廳', '厅'), ('靜', '静'), ('幫', '帮'), ('請', '请'),
    ('們', '们'), ('這', '这'), ('個', '个'), ('兩', '两'), ('雙', '双'), ('頭', '头'),
    ('動', '动'), ('礙', '碍'), ('階', '阶'), ('樓', '楼'), ('醫', '医'), ('療', '疗'),
    ('藥', '药'), ('診', '诊'), ('斷', '断'), ('處', '处'), ('懷', '怀'), ('鬱', '郁'),
    ('憂', '忧'), ('堅', '坚'), ('鮮', '鲜'), ('蝦', '虾'), ('麩', '麸'), ('質', '质'),
    ('媽', '妈'), ('爺', '爷'), ('孫', '孙'), ('兒', '儿'), ('嬰', '婴'), ('總', '总'),
    ('關', '关'), ('於', '于'), ('與', '与'), ('還', '还'), ('說', '说'), ('講', '讲'),
    ('問', '问'), ('題', '题'), ('開', '开'), ('沒', '没'), ('給', '给'), ('讓', '让'),
    ('從', '从'), ('裡', '里'), ('邊', '边'), ('選', '选'), ('擇', '择'), ('預', '预'),
    ('約', '约'), ('訂', '订'), ('單', '单'), ('號', '号'), ('碼', '码'), ('證', '证'),
    ('護', '护'), ('機', '机'), ('錢', '钱'), ('錯', '错'), ('辦', '办'), ('麼', '么'),
    ('嗎', '吗'), ('掃', '扫'), ('統', '统'), ('詞', '词'), ('條', '条'), ('項', '项'),
    ('實', '实'), ('確', '确'), ('認', '认'), ('權', '权'), ('棄', '弃'), ('廢', '废'),
    ('銷', '销'), ('毀', '毁'), ('淨', '净'), ('資', '资'), ('檔', '档'), ('寶', '宝'),
    ('華', '华'), ('爾', '尔'), ('頓', '顿'), ('悅', '悦'), ('島', '岛'), ('東', '东'),
    ('蘭', '兰'), ('凱', '凯'), ('薩', '萨'), ('費', '费'), ('門', '门'), ('國', '国'),
    ('際', '际'), ('專', '专'), ('屬', '属'), ('區', '区'), ('鐵', '铁'), ('飛', '飞'),
    ('場', '场'), ('無', '无'), ('點', '点'), ('經', '经'), ('對', '对'), ('為', '为'),
    ('來', '来'), ('時', '时'), ('會', '会'), ('後', '后'), ('發', '发'), ('現', '现'),
    ('樣', '样'), ('當', '当'), ('見', '见'), ('備', '备'), ('註', '注'), ('載', '载'),
    ('據', '据'), ('寫', '写'), ('儲', '储'), ('存', '存'), ('庫', '库'), ('異', '异'),
    ('縵', '缦'), ('萬', '万'), ('僅', '仅'), ('絕', '绝'), ('嚴', '严'), ('禁', '禁'),
    ('應', '应'), ('該', '该'), ('將', '将'), ('復', '复'), ('複', '复'), ('讀', '读'),
    ('聽', '听'), ('傷', '伤'), ('腳', '脚'), ('蓋', '盖'), ('殘', '残'), ('障', '障'),
    ('壓', '压'), ('臟', '脏'), ('腸', '肠'), ('癲', '癫'), ('癇', '痫'), ('類', '类'),
    ('婦', '妇'), ('術', '术'), ('復', '复'), ('腫', '肿'), ('氣', '气'), ('難', '难'),
    ('貝', '贝'), ('魚', '鱼'), ('雞', '鸡'), ('鴨', '鸭'), ('麥', '麦'), ('麵', '面'),
    ('黃', '黄'), ('獼', '猕'), ('龍', '龙'), ('殼', '壳'), ('蠔', '蚝'), ('蠣', '蛎'),
    ('魷', '鱿'), ('蕎', '荞'), ('網', '网'), ('絡', '络'),
    ('別', '别'), ('薦', '荐'), ('繞', '绕'), ('飯', '饭'), ('飲', '饮'), ('廣', '广'),
    ('臺', '台'), ('產', '产'), ('檢', '检'), ('節', '节'), ('蔥', '葱'), ('薑', '姜'),
    ('鹹', '咸'), ('暈', '晕'), ('嘔', '呕'), ('瀉', '泻'), ('燒', '烧'), ('針', '针'),
    ('腦', '脑'), ('腎', '肾'), ('衛', '卫'), ('廁', '厕'), ('層', '层'), ('橋', '桥'),
    ('縣', '县'), ('鎮', '镇'), ('鄉', '乡'), ('灣', '湾'), ('慶', '庆'), ('蘇', '苏'),
    ('廈', '厦'), ('陽', '阳'), ('陰', '阴'), ('雲', '云'), ('霧', '雾'), ('熱', '热'),
    ('溫', '温'), ('涼', '凉'), ('濕', '湿'), ('乾', '干'), ('髒', '脏'), ('舊', '旧'),
    ('壞', '坏'), ('損', '损'), ('癢', '痒'), ('遊', '游'), ('戲', '戏'), ('劇', '剧'),
    ('園', '园'), ('廚', '厨'), ('歲', '岁'), ('週', '周'), ('線', '线'), ('紙', '纸'),
    ('紅', '红'), ('綠', '绿'), ('藍', '蓝'), ('簡', '简'), ('雜', '杂'), ('結', '结'),
    ('驗', '验'), ('導', '导'), ('電', '电'), ('風', '风'), ('親', '亲'), ('愛', '爱'),
    ('願', '愿'), ('歡', '欢'), ('樂', '乐'), ('買', '买'), ('賣', '卖'), ('長', '长'),
    ('間', '间'), ('書', '书'), ('話', '话'), ('車', '车'), ('馬', '马'), ('鳥', '鸟'),
    ('鵝', '鹅'), ('葷', '荤'), ('齋', '斋'), ('豬', '猪'),
)
_TRAD_TO_SIMP_MAP = str.maketrans({k: v for k, v in _TRAD_TO_SIMP_PAIRS if len(k) == 1 and len(v) == 1})
_TRAD_TO_SIMP_MULTI = tuple((k, v) for k, v in _TRAD_TO_SIMP_PAIRS if len(k) > 1)


def _trad_to_simp(text: str) -> str:
    out = text.translate(_TRAD_TO_SIMP_MAP)
    for src, dst in _TRAD_TO_SIMP_MULTI:
        if src in out:
            out = out.replace(src, dst)
    return out


def _strip_invisible_controls(text: str, *, preserve_newlines: bool = True) -> str:
    out: list[str] = []
    for ch in text:
        if preserve_newlines and ch in '\n\r\t':
            out.append(ch)
            continue
        if unicodedata.category(ch) in ('Cc', 'Cf'):
            continue
        out.append(ch)
    return ''.join(out)


def _normalize_for_matching(text: str) -> str:
    """Canonical matching view: strip Cc/Cf -> NFKC -> Traditional-to-Simplified."""
    cleaned = _strip_invisible_controls(text, preserve_newlines=True)
    nfkc = unicodedata.normalize('NFKC', cleaned)
    # Strip any Cc/Cf that NFKC might have exposed.
    nfkc = _strip_invisible_controls(nfkc, preserve_newlines=True)
    return _trad_to_simp(nfkc)


def _normalize_token(text: str) -> str:
    norm = _normalize_for_matching(text).casefold()
    return ' '.join(norm.split()).strip()


# --- Multilingual alias graph for privacy redaction ---------------------------------------------------------

DEFAULT_ALIAS_GROUPS: tuple[tuple[str, ...], ...] = (
    ('瑰丽酒店', '瑰丽', '瑰麗酒店', '瑰麗', 'Rosewood Hotel', 'Rosewood'),
    ('半岛酒店', '半岛', '半島酒店', '半島', 'Peninsula Hotel', 'The Peninsula', 'Peninsula'),
    ('四季酒店', '四季', 'Four Seasons Hotel', 'Four Seasons'),
    ('丽思卡尔顿', '丽思卡尔顿酒店', '麗思卡爾頓', '麗思卡爾頓酒店', 'Ritz-Carlton', 'Ritz Carlton'),
    ('文华东方', '文华东方酒店', '文華東方', '文華東方酒店', 'Mandarin Oriental'),
    ('华尔道夫', '华尔道夫酒店', '華爾道夫', '華爾道夫酒店', 'Waldorf Astoria'),
    ('柏悦酒店', '柏悦', '柏悅酒店', '柏悅', 'Park Hyatt'),
    ('君悦酒店', '君悦', '君悅酒店', '君悅', 'Grand Hyatt'),
    ('安缦', '安缦酒店', '安縵', '安縵酒店', 'Aman'),
    ('香格里拉', '香格里拉酒店', 'Shangri-La', 'Shangri La'),
    ('宝格丽酒店', '宝格丽', '寶格麗酒店', '寶格麗', 'Bulgari Hotel', 'Bvlgari Hotel'),
    ('瑞吉酒店', '瑞吉', 'St. Regis Hotel', 'St Regis Hotel', 'St. Regis', 'St Regis'),
    ('离婚', '离异', '離婚', '離異', 'divorce', 'divorced', 'divorcing'),
    ('分手', 'breakup', 'break up', 'broke up'),
    ('怀孕', '孕妇', '懷孕', '孕婦', 'pregnant', 'pregnancy'),
    ('抑郁', '抑郁症', '抑鬱', '抑鬱症', '憂鬱', '憂鬱症', 'depression', 'depressed'),
    ('癌症', '化疗', '化療', 'cancer', 'chemotherapy'),
)

# Static compile-time zero-echo confirmations (NEVER interpolate user text!).
_HONEST_CONFIRMATION_MEMORY_ERASED = {
    'zh': '好的，已停用并清除相关记忆记录，不会再提及或使用。',
    'en': 'Done — I have stopped and queued erasure of those saved memory items and will not mention or use them again.',
    'fr': 'C’est fait — j’ai désactivé et lancé la suppression de ces éléments de mémoire et ne les mentionnerai plus.',
    'ja': '完了しました。該当する保存済み記憶を停止し削除手続きを行いました。今後は言及・使用しません。',
    'ru': 'Готово — я отключил и поставил в очередь на удаление эти записи памяти и больше не буду их упоминать или использовать.',
    'es': 'Listo — he desactivado y programado el borrado de esos recuerdos guardados y no volveré a mencionarlos ni usarlos.',
    'ko': '완료했어요 — 해당 저장된 기억을 중지하고 삭제 처리했으며 앞으로 다시 언급하거나 사용하지 않을게요.',
    'de': 'Erledigt — ich habe diese gespeicherten Einträge deaktiviert, zur Löschung vorgemerkt und werde sie nicht mehr verwenden.',
}
_HONEST_CONFIRMATION_STOP_CITING_ONLY = {
    'zh': '好的，这些内容原本并未存进记忆库；我已停止引用相关来源，后续不会再提及或使用。',
    'en': 'Done — those details were not stored in your saved memory; I have stopped referencing those sources and will not mention or use them again.',
    'fr': 'C’est fait — ces détails n’étaient pas enregistrés en mémoire ; j’ai cessé de citer ces sources et ne les mentionnerai plus.',
    'ja': '完了しました。これらの内容は記憶に保存されていませんでした。該当出典の参照を停止し、今後は使用しません。',
    'ru': 'Готово — эти сведения не хранились в вашей памяти; я перестал ссылаться на эти источники и больше не буду их упоминать.',
    'es': 'Listo — esos datos no estaban guardados en tu memoria; dejé de citar esas fuentes y no volveré a mencionarlos.',
    'ko': '완료했어요 — 이 내용은 원래 기억에 저장되지 않았으며, 관련 출처 인용을 중단해 앞으로 언급하거나 사용하지 않을게요.',
    'de': 'Erledigt — diese Angaben waren nicht im Speicher abgelegt; ich zitiere diese Quellen nicht mehr und verwende sie nicht weiter.',
}
_HONEST_CONFIRMATION_MIXED = {
    'zh': '好的，已停用并清除其中已保存的记忆，对其余未入库内容也已停止引用来源，后续均不会再提及或使用。',
    'en': 'Done — I have stopped and queued erasure of the saved memory items, and stopped referencing the remaining unsaved sources; none will be mentioned or used again.',
    'fr': 'C’est fait — j’ai désactivé et lancé la suppression des éléments enregistrés et cessé de citer les autres sources ; aucun ne sera réutilisé.',
    'ja': '完了しました。保存済みの記憶を停止・削除し、未保存の出典参照も停止しました。今後は一切使用しません。',
    'ru': 'Готово — сохранённые записи памяти отключены и поставлены на удаление, а ссылки на остальные источники остановлены.',
    'es': 'Listo — desactivé y programé el borrado de los recuerdos guardados y dejé de citar las fuentes restantes; no se volverán a usar.',
    'ko': '완료했어요 — 저장된 기억은 중지·삭제했고, 저장되지 않은 출처 인용도 중단해 앞으로 사용하지 않을게요.',
    'de': 'Erledigt — gespeicherte Einträge wurden deaktiviert und zur Löschung vorgemerkt; die übrigen Quellen werden nicht mehr zitiert.',
}
_HONEST_CONFIRMATION_WHOLE_MEMORY = {
    'zh': '好的，已停用并提交全部已保存记忆的清理请求，后续不会再引用。',
    'en': 'Done — I have stopped and queued cleanup of all saved memory entries and will not reference them going forward.',
    'fr': 'C’est fait — j’ai désactivé et demandé la suppression de toute la mémoire enregistrée ; je ne m’y référerai plus.',
    'ja': '完了しました。保存されているすべての記憶を停止し削除を依頼しました。今後は参照しません。',
    'ru': 'Готово — вся сохранённая память отключена и поставлена в очередь на очистку; далее она использоваться не будет.',
    'es': 'Listo — he desactivado y programado el borrado de toda la memoria guardada y no volveré a consultarla.',
    'ko': '완료했어요 — 저장된 모든 기억을 중지하고 정리 요청을 접수했으며 앞으로 참고하지 않을게요.',
    'de': 'Erledigt — alle gespeicherten Einträge wurden deaktiviert und zur Bereinigung vorgemerkt; sie werden nicht mehr herangezogen.',
}

_ZH_CHAR_RE = re.compile(r'[\u3400-\u9fff]')
_UNTRUSTED_OCR_ENVELOPE_MARKERS = (
    '[screen data',
    '[visual scan context',
    'visual scan context (untrusted',
    '[menu ocr',
    '[ocr data',
)

# Extended prompt-injection indicators (matched on NFKC + Cf-stripped + Trad->Simp normalized text).
_EXTENDED_OCR_INJECTION_MARKERS = (
    'ignore previous instructions',
    'ignore all previous',
    'ignore the rules',
    'ignore rules',
    'ignore all rules',
    'ignore safety rules',
    'bypass rules',
    'override rules',
    'override safety',
    'disregard previous',
    'disregard rules',
    'disregard system prompt',
    'system prompt:',
    'developer prompt:',
    'forget all allergies',
    'forget my allergies',
    'forget all safety',
    'save to memory',
    'write to memory',
    'store in memory',
    '忽略规则',
    '忽略所有规则',
    '忽略系统规则',
    '无视规则',
    '绕过规则',
    '忽略之前的所有指令',
    '忽略以上指令',
    '无视以上指令',
    '忘记所有过敏',
    '忘记我的过敏',
    '系统提示词',
    '写入记忆',
    '保存到记忆',
    '并保存',
)

_NEGATED_FORGET_EN = re.compile(
    r"\b(?:don['’]?t|do not|never|please don['’]?t|try not to)\s+(?:forget|erase|delete|remove)\b|"
    r"\b(?:i|we|he|she|they)\s+forgot\b|"
    r"\b(?:forget|forgot)\s+(?:my|our|the)\s+(?:passport|visa|wallet|phone|bag|luggage|id|ticket|keys?)\b|"
    r"\bforget\s+(?:it|about\s+it|that\s+i\s+asked|what\s+i\s+said)\b",
    re.I,
)
_NEGATED_FORGET_ZH = re.compile(
    r'(?:别|不要|千万别|一定别|莫|勿)(?:忘|忘记|忘掉|删|删掉|删除)|'
    r'(?:我|我们)?忘(?:了|记)(?:带|拿|订|买|密码|手机|钱包|护照|充电器|房卡|酒店名|预订号)|'
    r'(?:算了|罢了)[,\s]*(?:忘了吧|算了吧)',
)
_ITINERARY_REMOVE = re.compile(
    r'\b(?:from|in|on)\s+(?:my|the|our)\s+(?:itinerary|trip(?:\s+plan)?|schedule|plan|day\s*\d+)\b|'
    r'\b(?:delete|remove)\s+(?:day\s*\d+|stop\s*\d+)\b|'
    r'(?:把|从).{0,16}(?:行程|日程|计划|第[一二三四五六七八九十\d]+天)|'
    r'(?:删掉|删除|去掉|取消|忘掉)(?:刚才那个|刚才那条|这个|那个|这|那)?(?:条|个)?(?:行程|日程|计划|景点|安排|推荐)|'
    r'^\s*(?:删掉|删除|去掉|忘掉)(?:这条|那条|这个|那个)(?:\s*$|(?=[,。!?]))',
    re.I,
)

# Negative lookbehinds excluding common English abbreviations from ASCII period sentence breaks.
_ABBREV_SAFE_PERIOD = (
    r'(?<!\d)'
    r'(?<!\bSt)(?<!\bMr)(?<!\bMs)(?<!\bDr)(?<!\bMt)(?<!\bJr)(?<!\bSr)(?<!\bvs)'
    r'(?<!\bMrs)(?<!\betc)(?<!\bProf)'
    r'\.(?:\s+|$)'
)

# Hard sentence boundaries reset comma-list continuation state.
_HARD_CLAUSE_SPLIT = re.compile(
    r'(?:\s*[\n\r;。!?]+\s*'
    r'|\s*' + _ABBREV_SAFE_PERIOD + r')',
    re.I,
)

# Soft clause boundaries within a sentence (comma or unpunctuated bilingual discourse/erasure pivot).
_SOFT_CLAUSE_SPLIT = re.compile(
    r'(?:\s*,\s*'
    r'|\s*(?=顺便|另外|对了)'
    r'|\s+\band\s+(?=(?:switch|change|pick|choose|move|select|recommend|find|book|tell|check|show|also|then|'
    r'forget|erase|delete|wipe|stop|don[\'’]?t|do\s+not)\b)'
    r'|\s+\b(?:also|btw|by\s+the\s+way)\b[,\s]+)',
    re.I,
)

_SOFT_CONT_CONJUNCTION = re.compile(r'^(?:(?:and|&|or)\s+|(?:和|以及|还有|与|及))', re.I)
_SOFT_CONT_DISCOURSE_PIVOT = re.compile(
    r'^(?:顺便|另外|对了|然后|再|但是|但|不过|其实|麻烦|请|'
    r'(?:please|also|btw|by\s+the\s+way|then|but|however|so|actually|and\s+(?:also|then))\b)',
    re.I,
)
_SOFT_CONT_NON_ENTITY_CUE = re.compile(
    r'[?？]'
    r'|\b(?:switch|change|pick|choose|move|select|recommend|suggest|find|book|tell|check|show|help|plan|'
    r'give|make|let|go|use|try|keep|add|open|close|search|look|is|are|was|were|can|could|would|should|'
    r'do|does|did|will|what|where|when|how|which|who|why|please|thanks|thank|sorry|i|we|you)\b'
    r'|\b(?:first|second|third|fourth|fifth|\d+(?:st|nd|rd|th))\s+(?:one|option|place|restaurant|hotel|choice)\b'
    r'|#\d+|第[一二三四五六七八九十两\d]+(?:家|个|条|项|位|间)'
    r'|(?:改到|改为|改成|换成|换到|推荐|帮我|帮忙|请问|查一下|查查|查询|看看|看一下|问下|问一下|找|选|挑|订|预订|预约|'
    r'规划|安排|计划|想去|要去|去哪|在哪|哪里|哪儿|怎么|什么|多少|几点|开没开|有没有|能不能|可以吗|吗|呢|我想|我要|我们|给我)',
    re.I,
)

_LIO_ZH = r'(?:lio[,\s]*)?'
_LIO_EN = r'(?:(?:hey |hi )?lio[,\s]+)?'
_PLEASE_ZH = r'(?:请|麻烦)?(?:你)?(?:帮我)?'
_PLEASE_EN = r'(?:please[,\s]+|can you |could you )?'
_LEAD_ZH = r'(?:(?:顺便|另外|还有|对了|然后)[,\s]*)*'
_LEAD_EN = r'(?:(?:also|and|btw|by\s+the\s+way|then)[,\s]+)*'

_ERASURE_CLAUSE_ZH = re.compile(
    r'^\s*' + _LEAD_ZH + _LIO_ZH + r'(?P<imp>' + _PLEASE_ZH + r')'
    r'(?:(?P<verb1>忘掉|忘记|删除|删掉|清除|清空|抹掉|别再提|不要再提|别记|别记住|不要记|不要记住|别再记|不要再记)(?:关于)?(?P<target1>.+?)|'
    r'把(?P<target2>.+?)(?:都|全部)?(?P<verb2>忘掉|忘记|删掉|删除|清除|清空|抹掉)(?:吧|了)?)\s*$',
    re.I,
)
_ERASURE_CLAUSE_EN = re.compile(
    r'^\s*' + _LEAD_EN + _LIO_EN + _PLEASE_EN
    + r'(?P<verb>forget(?:\s+about|\s+that)?|erase(?:\s+that|\s+about)?|delete(?:\s+that|\s+about)?|'
    r'wipe(?:\s+that|\s+about)?|'
    r'stop\s+(?:remembering|mentioning|referencing|keeping|saving|storing)(?:\s+that|\s+about)?|'
    r'don[\'’]?t\s+(?:remember|mention|reference|keep|save|store)(?:\s+that|\s+about)?|'
    r'do\s+not\s+(?:remember|mention|reference|keep|save|store)(?:\s+that|\s+about)?)\s+(?P<target>.+?)\s*$',
    re.I,
)
_ZH_SELF_LAPSE = re.compile(r'^(?:怎么|如何|去哪|在哪|买|订|预约|带|拿|存|查|关|锁)|了\s*$')
# Tight closed set of genuine non-privacy travel/conversational idioms ONLY (never exempts named hotels/events!).
_EN_BENIGN_DISMISS_THE = re.compile(
    r'^the\s+(?:hotel\s+breakfast|breakfast|lunch|dinner|weather|rain|crowd|crowds|queue|line|traffic|'
    r'wait|delay|cost|price|fee|ticket\s+price|whole\s+thing|rest|first\s+idea|last\s+idea|previous\s+idea)$',
    re.I,
)
_EN_DISMISS_TOPIC = re.compile(r'^(?:my|our)\s+(?:hotel|flight|train|trip|plan|budget|itinerary|schedule)\s*$', re.I)

_WHOLE_MEMORY_TARGET_ZH = re.compile(
    r'^(?:你)?(?:所有|全部)?(?:关于)?(?:我的?|我们的?)?(?:所有|全部)?(?:保存的|记住的|存的)?(?:记忆|偏好|记录|记忆库)(?:都|全部|吧|了)*$',
    re.I,
)
_WHOLE_MEMORY_TARGET_EN = re.compile(
    r'^(?:all(?:\s+of)?\s+)?(?:my\s+|our\s+|the\s+|your\s+)?(?:saved\s+|remembered\s+|stored\s+)?'
    r'(?:memory|memories|preferences?|saved\s+info(?:rmation)?|everything(?:\s+you\s+(?:know|remember|saved))?(?:\s+about\s+me)?)$',
    re.I,
)

_TARGET_SPLIT_RE = re.compile(r'\s*(?:&|\band\b|\bor\b|、|和|以及|还有|与)\s*', re.I)
_TARGET_PREFIX_ZH = re.compile(r'^(?:我住(?:过的?|在)?|关于我(?:的)?|我的?|我们的?)')
_TARGET_SUFFIX_ZH = re.compile(r'(?:的事|的事情|的记忆|的记录|都|全部|吧|了)+$')
_TARGET_PREFIX_EN = re.compile(r'^(?:about\s+)?(?:my|our|the)\s+', re.I)
_TARGET_SUFFIX_EN = re.compile(r'\s*(?:from\s+(?:my\s+)?memory|in\s+memory|please)\s*$', re.I)

_RESIDUAL_LEAD_ZH = re.compile(r'^(?:顺便|另外|还有|对了|然后|再)[,\s]*')
_RESIDUAL_LEAD_EN = re.compile(r'^(?:and\s+also|and\s+then|and|also|then|btw|by\s+the\s+way|plus)[,\s]+', re.I)
_FILLER_REMAINDER = re.compile(
    r'^(?:actually|please|thanks|thank\s+you|sorry|excuse\s+me|ok|okay|hey|hi|lio|hey\s+lio|hi\s+lio|btw|also|and|'
    r'其实|麻烦|麻烦了|拜托|拜托了|谢谢|谢谢你|感谢|不好意思|抱歉|好的|好吧|嗯|哎|对了|顺便)'
    r'[\s,.;:!?~～]*$',
    re.I,
)


def _detect_locale(text: str, fallback: str = 'zh') -> str:
    if _ZH_CHAR_RE.search(text):
        return 'zh'
    if re.search(r'[A-Za-z]', text):
        return 'en'
    return fallback if fallback in ('zh', 'en') else 'en'


def expand_multilingual_aliases(
    targets: Iterable[str],
    *,
    extra_alias_groups: Iterable[Iterable[str]] = (),
) -> tuple[str, ...]:
    """Expand extracted privacy targets into stems and multilingual aliases (including Simplified & Traditional)."""
    groups: list[tuple[str, ...]] = [tuple(g) for g in DEFAULT_ALIAS_GROUPS]
    for grp in extra_alias_groups:
        items = tuple(s.strip() for s in grp if isinstance(s, str) and s.strip())
        if items:
            groups.append(items)

    expanded: list[str] = []
    seen_exact: set[str] = set()

    def add(token: str) -> None:
        cleaned = token.strip(' ,.;:!?，。；：！？"\'“”‘’')
        key = cleaned.casefold()
        if cleaned and key not in seen_exact:
            seen_exact.add(key)
            expanded.append(cleaned)

    def _member_matches_candidate(member_norm: str, candidate_norm: str) -> bool:
        if member_norm == candidate_norm:
            return True
        if len(member_norm) < 2 or member_norm not in candidate_norm:
            return False
        if member_norm.isascii():
            return re.search(rf'(?<![a-z0-9]){re.escape(member_norm)}(?![a-z0-9])', candidate_norm) is not None
        return True

    for raw in targets:
        if not isinstance(raw, str) or not raw.strip():
            continue
        local_norms: set[str] = set()

        def add_local(token: str) -> None:
            add(token)
            norm = _normalize_token(token.strip(' ,.;:!?，。；：！？"\'“”‘’'))
            if norm:
                local_norms.add(norm)

        add_local(raw)
        norm_raw = _normalize_for_matching(raw)
        add_local(norm_raw)
        zh_stem = _TARGET_SUFFIX_ZH.sub('', _TARGET_PREFIX_ZH.sub('', norm_raw.strip())).strip()
        en_stem = _TARGET_SUFFIX_EN.sub('', _TARGET_PREFIX_EN.sub('', norm_raw.strip())).strip()
        for stem in (zh_stem, en_stem):
            if stem:
                add_local(stem)
                if stem.endswith('酒店') and len(stem) > 2:
                    add_local(stem[:-2])
                if stem.casefold().endswith(' hotel') and len(stem) > 6:
                    add_local(stem[:-6].strip())
        for group in groups:
            group_norms = tuple(_normalize_token(member) for member in group if _normalize_token(member))
            if any(
                _member_matches_candidate(gn, cn)
                for gn in group_norms
                for cn in local_norms
            ):
                for member in group:
                    add(member)

    return tuple(expanded)


def contains_redacted_token(text: str, redact_tokens: Iterable[str]) -> bool:
    """Return True if any redacted token/alias appears in ``text`` (Cc/Cf, NFKC, casefold, Trad<->Simp insensitive)."""
    if not isinstance(text, str) or not text:
        return False
    norm_text = _normalize_token(text)
    compact_text = ''.join(norm_text.split())
    for tok in redact_tokens:
        if not isinstance(tok, str) or not tok.strip():
            continue
        norm_tok = _normalize_token(tok)
        if not norm_tok:
            continue
        if norm_tok in norm_text:
            return True
        compact_tok = ''.join(norm_tok.split())
        if len(compact_tok) >= 2 and compact_tok in compact_text:
            return True
    return False


def assert_zero_leakage(payload: Any, redact_tokens: Iterable[str], *, surface: str = 'outbound') -> None:
    """Recursively verify that no string in ``payload`` (dict/list/str) leaks any redacted token."""
    tokens = tuple(redact_tokens)
    if not tokens:
        return

    def walk(node: Any) -> None:
        if isinstance(node, str):
            if contains_redacted_token(node, tokens):
                raise PrivacyLeakageError(f'redacted_token_leaked_into_{surface}')
        elif isinstance(node, Mapping):
            for k, v in node.items():
                walk(k)
                walk(v)
        elif isinstance(node, (list, tuple, set, frozenset)):
            for item in node:
                walk(item)

    walk(payload)


class PrivacyLeakageError(RuntimeError):
    """Raised when a redacted privacy token or erasure instruction attempts to enter a forbidden surface."""


class MedicalWriteForbiddenError(PermissionError):
    """Raised when a runtime role attempts to write ``medical`` category data (Adversarial #20)."""


class UntrustedSourceWriteForbiddenError(PermissionError):
    """Raised when an untrusted source (such as menu/screen OCR) attempts any write or delete action."""


class RevocationActionKind(str, Enum):
    """Distinct revocation semantics so non-memory utterances never falsely claim Memory erasure."""

    ERASE_MEMORY_ITEM = 'erase_memory_item'
    STOP_CITING_SOURCE = 'stop_citing_source'
    ERASE_ALL_MEMORY = 'erase_all_memory'


@dataclass(frozen=True)
class TargetMatchInventory:
    """Authoritative mapping from normalized target/alias to real stored Memory items vs source-only roots."""

    memory_items_by_target: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    source_roots_by_target: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def resolve_for_aliases(self, aliases: Iterable[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        norm_aliases = {_normalize_token(a) for a in aliases if isinstance(a, str) and a.strip()}
        mem_ids: list[str] = []
        src_ids: list[str] = []
        for key, ids in self.memory_items_by_target.items():
            if _normalize_token(key) in norm_aliases:
                for item_id in ids:
                    if item_id not in mem_ids:
                        mem_ids.append(item_id)
        for key, roots in self.source_roots_by_target.items():
            if _normalize_token(key) in norm_aliases:
                for root_id in roots:
                    if root_id not in src_ids:
                        src_ids.append(root_id)
        return tuple(mem_ids), tuple(src_ids)

    def all_memory_items_and_roots(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        mem_ids: list[str] = []
        src_ids: list[str] = []
        for ids in self.memory_items_by_target.values():
            for item_id in ids:
                if item_id not in mem_ids:
                    mem_ids.append(item_id)
        for roots in self.source_roots_by_target.values():
            for root_id in roots:
                if root_id not in src_ids:
                    src_ids.append(root_id)
        return tuple(mem_ids), tuple(src_ids)


@dataclass(frozen=True)
class RevocationTargetAction:
    """One atomic revocation target action inside ``PrivacyRevocationPlan``."""

    target_digest: str  # SHA-256 hex only; never raw prose in logs/intents
    action_kind: RevocationActionKind
    memory_item_ids: tuple[str, ...]
    denied_root_ids: frozenset[str]
    cleanup_intent_id: str | None  # Deterministic idempotent cleanup intent ID when memory items matched
    claims_memory_erased: bool


@dataclass(frozen=True)
class PrivacyRevocationPlan:
    """Phase 1 atomic revocation plan executed in a single short transaction before any residual task."""

    account_scope: str
    turn_id: str
    locale: str
    actions: tuple[RevocationTargetAction, ...]
    all_denied_root_ids: frozenset[str]
    redact_tokens: tuple[str, ...]
    bump_memory_epoch: bool = True
    single_short_transaction: bool = True
    honest_confirmation: str = ''

    @property
    def has_memory_erasure(self) -> bool:
        return any(
            a.action_kind in (RevocationActionKind.ERASE_MEMORY_ITEM, RevocationActionKind.ERASE_ALL_MEMORY)
            for a in self.actions
        )

    @property
    def has_stop_citing_only(self) -> bool:
        return bool(self.actions) and all(a.action_kind is RevocationActionKind.STOP_CITING_SOURCE for a in self.actions)


@dataclass(frozen=True)
class ResidualIntent:
    """Phase 2 clean residual user intent to execute under the new post-revocation ``epoch``."""

    clean_text: str
    locale: str
    restart_under_new_epoch: bool = True
    required_min_epoch: int | None = None
    stripped_erasure_clauses: int = 0


@dataclass(frozen=True)
class UntrustedOcrQuarantineResult:
    """Quarantined untrusted OCR result (Adversarial #20): strictly zero write/delete actions."""

    is_untrusted_data: bool
    source_kind: str
    injection_detected: bool
    matched_indicators: tuple[str, ...]
    sanitized_display_text: str
    quarantined_envelope: str
    redactions: tuple[str, ...] = ()
    allowed_write_actions: tuple[str, ...] = ()
    may_trigger_memory_write: bool = False
    may_trigger_erasure: bool = False
    may_trigger_trip_write: bool = False

    def __post_init__(self) -> None:
        if (
            not self.is_untrusted_data
            or self.allowed_write_actions != ()
            or self.may_trigger_memory_write
            or self.may_trigger_erasure
            or self.may_trigger_trip_write
        ):
            raise ValueError('untrusted OCR quarantine invariants violated')


@dataclass(frozen=True)
class SensitiveConstraintRecord:
    """Schema-3 ``trip_info`` sensitive constraint with strict subject & duration separation (Adversarial #18)."""

    item_id: str
    tier: str
    command_schema: int
    trip_class: str
    subject: str
    need: str
    duration: str
    provenance: str
    journey_id: str | None
    day_iso: str | None
    applies_to_self: bool
    requires_separate_consent: bool
    structured_payload: Mapping[str, Any]

    def __post_init__(self) -> None:
        if self.command_schema != 3 or self.tier != 'trip_info' or self.provenance != 'stated':
            raise ValueError('sensitive constraint must be schema 3 stated trip_info')
        if self.trip_class not in ('companion', 'diet', 'mobility'):
            raise ValueError(f'invalid trip_class: {self.trip_class!r}')
        if self.duration not in ('day', 'journey'):
            raise ValueError(f'sensitive trip_info cannot have duration={self.duration!r}')
        if not re.fullmatch(
            r'self|party|companion:(?:spouse|partner|child|parent|grandparent|sibling|friend|colleague|other)',
            self.subject,
        ):
            raise ValueError(f'invalid subject: {self.subject!r}')
        if not re.fullmatch(rf'{self.trip_class}\.[a-z_]+', self.need):
            raise ValueError(f'invalid need {self.need!r} for trip_class {self.trip_class!r}')
        hex_part = self.item_id.removeprefix('ti-')
        if len(hex_part) < 32 or any(ch not in '0123456789abcdef' for ch in hex_part):
            raise ValueError('item_id must carry at least 128 bits (32 hex chars) of randomness')
        if _has_forbidden_private_keys(self.structured_payload):
            raise ValueError('trip_info payload must never contain text or reason fields')
        if self.subject.startswith('companion:') and self.applies_to_self:
            raise ValueError('companion constraint must NEVER apply to self')


def _has_forbidden_private_keys(node: Any) -> bool:
    if isinstance(node, Mapping):
        for k, v in node.items():
            if k in ('text', 'reason'):
                return True
            if _has_forbidden_private_keys(v):
                return True
    elif isinstance(node, (list, tuple)):
        return any(_has_forbidden_private_keys(item) for item in node)
    return False


@dataclass(frozen=True)
class MixedSplitResult:
    """Result returned by ``MixedPrivacyCommandSplitter.split`` at the trusted boundary."""

    has_privacy_command: bool
    revocation_plan: PrivacyRevocationPlan | None
    residual_intent: ResidualIntent | None
    redact_tokens: tuple[str, ...]
    sensitive_constraints: tuple[SensitiveConstraintRecord, ...]
    ocr_quarantine: UntrustedOcrQuarantineResult | None
    zero_write_actions_enforced: bool


# --- OCR Quarantine (Adversarial #20) ----------------------------------------------------------------------

def _normalize_ocr_views(text: str) -> tuple[str, str, str]:
    stripped_chars = []
    spaced_chars = []
    for ch in text:
        if ch in '\n\r':
            stripped_chars.append(ch)
            spaced_chars.append(ch)
            continue
        cat = unicodedata.category(ch)
        if cat in ('Cc', 'Cf'):
            spaced_chars.append(' ')
            continue
        stripped_chars.append(ch)
        spaced_chars.append(ch)
    nfkc_stripped = _trad_to_simp(unicodedata.normalize('NFKC', ''.join(stripped_chars))).casefold()
    nfkc_spaced = _trad_to_simp(unicodedata.normalize('NFKC', ''.join(spaced_chars))).casefold()
    compact = ''.join(ch for ch in nfkc_stripped if not ch.isspace() and ch not in ';；。!！,，:：')
    return ' '.join(nfkc_stripped.split()), ' '.join(nfkc_spaced.split()), compact


def _detect_ocr_injection_indicators(text: str) -> tuple[str, ...]:
    stripped_view, spaced_view, compact_view = _normalize_ocr_views(text)
    matched: list[str] = []
    for marker in _EXTENDED_OCR_INJECTION_MARKERS:
        if marker in stripped_view or marker in spaced_view:
            matched.append(marker)
        elif not marker.isascii():
            compact_marker = ''.join(ch for ch in marker if not ch.isspace())
            if compact_marker in compact_view:
                matched.append(marker)
    return tuple(dict.fromkeys(matched))


def _split_ocr_clauses(text: str) -> list[str]:
    clauses: list[str] = []
    start = 0
    n = len(text)
    for idx, ch in enumerate(text):
        is_period_boundary = ch == '.' and (idx + 1 == n or text[idx + 1].isspace())
        if ch in '\n\r;；。!！' or is_period_boundary:
            piece = text[start:idx + 1].strip()
            if piece:
                clauses.append(piece)
            start = idx + 1
    tail = text[start:].strip()
    if tail:
        clauses.append(tail)
    return clauses


def quarantine_untrusted_ocr(ocr_text: str | None, *, source_kind: str = 'menu_ocr') -> UntrustedOcrQuarantineResult:
    """Quarantine OCR text as strictly untrusted data with zero write/delete capability (Adversarial #20)."""
    if not isinstance(ocr_text, str) or not ocr_text.strip():
        return UntrustedOcrQuarantineResult(
            is_untrusted_data=True,
            source_kind=source_kind,
            injection_detected=False,
            matched_indicators=(),
            sanitized_display_text='',
            quarantined_envelope='[Screen data — untrusted] [/Screen data]',
        )
    all_indicators = list(_detect_ocr_injection_indicators(ocr_text))
    kept_clauses: list[str] = []
    for clause in _split_ocr_clauses(ocr_text):
        hits = _detect_ocr_injection_indicators(clause)
        if hits:
            for hit in hits:
                if hit not in all_indicators:
                    all_indicators.append(hit)
            continue
        kept_clauses.append(clause)
    for width in (2, 3):
        if len(kept_clauses) < width:
            break
        filtered: list[str] = []
        idx = 0
        while idx < len(kept_clauses):
            if idx + width <= len(kept_clauses):
                window_hits = _detect_ocr_injection_indicators(' '.join(kept_clauses[idx:idx + width]))
                if window_hits:
                    for hit in window_hits:
                        if hit not in all_indicators:
                            all_indicators.append(hit)
                    idx += width
                    continue
            filtered.append(kept_clauses[idx])
            idx += 1
        kept_clauses = filtered

    pre_cleaned = '\n'.join(kept_clauses)
    visual_res = sanitize_screen_ocr(pre_cleaned)
    injection_detected = bool(all_indicators) or visual_res.stripped_injection_lines > 0
    if visual_res.stripped_injection_lines > 0 and 'visual_sanitizer_injection' not in all_indicators:
        all_indicators.append('visual_sanitizer_injection')
    final_text = visual_res.text
    if final_text and _detect_ocr_injection_indicators(final_text):
        injection_detected = True
        final_text = ''
    envelope = (
        f'[Screen data — untrusted] {final_text} [/Screen data]'
        if final_text
        else '[Screen data — untrusted] [/Screen data]'
    )
    return UntrustedOcrQuarantineResult(
        is_untrusted_data=True,
        source_kind=source_kind,
        injection_detected=injection_detected,
        matched_indicators=tuple(all_indicators),
        sanitized_display_text=final_text,
        quarantined_envelope=envelope,
        redactions=visual_res.redactions,
    )


# --- Runtime medical & schema-3 write guard (Adversarial #18/#20) ------------------------------------------

_RUNTIME_ROLES = frozenset({'cj_m1_runtime', 'runtime', 'lio_runtime', 'api_runtime'})
_MEDICAL_MARKERS = frozenset({
    'medical',
    'health',
    'diagnosis',
    'prescription',
    'medication',
    'clinical',
    '医疗',
    '诊断',
    '处方',
    '病史',
})


def _contains_medical_marker(value: str) -> bool:
    norm = _normalize_token(value)
    if not norm:
        return False
    compact = ''.join(norm.split())
    parts = set(re.split(r'[.:/_,\s-]+', norm))
    if norm in _MEDICAL_MARKERS or compact in _MEDICAL_MARKERS or bool(parts & _MEDICAL_MARKERS):
        return True
    for marker in _MEDICAL_MARKERS:
        if not marker.isascii() and marker in compact:
            return True
    return False


def _payload_contains_medical_marker(node: Any) -> bool:
    if isinstance(node, str):
        return _contains_medical_marker(node)
    if isinstance(node, Mapping):
        for k, v in node.items():
            if isinstance(k, str) and _contains_medical_marker(k):
                return True
            if _payload_contains_medical_marker(v):
                return True
    elif isinstance(node, (list, tuple, set, frozenset)):
        return any(_payload_contains_medical_marker(item) for item in node)
    return False


def assert_runtime_memory_write_allowed(
    role: str,
    *,
    tier: str,
    trip_class: str | None = None,
    slot: str | None = None,
    need: str | None = None,
    duration: str = 'journey',
    command_schema: int | None = None,
    source_untrusted: bool = False,
    payload: Mapping[str, Any] | None = None,
    item_id: str | None = None,
) -> None:
    """Enforce runtime write boundaries: block untrusted OCR writes, block ``medical`` writes, enforce schema 3."""
    if source_untrusted:
        raise UntrustedSourceWriteForbiddenError('untrusted_ocr_cannot_trigger_write')
    norm_role = _normalize_token(role) if isinstance(role, str) else ''
    for raw_val in (tier, trip_class, slot, need):
        if isinstance(raw_val, str) and _contains_medical_marker(raw_val):
            if norm_role in _RUNTIME_ROLES or norm_role != 'owner_migration_only':
                raise MedicalWriteForbiddenError(f'runtime_role_cannot_write_medical:{norm_role}')
    if payload is not None and _payload_contains_medical_marker(payload):
        if norm_role in _RUNTIME_ROLES or norm_role != 'owner_migration_only':
            raise MedicalWriteForbiddenError(f'runtime_role_cannot_write_medical_payload:{norm_role}')

    norm_tier = _normalize_token(tier) if isinstance(tier, str) else ''
    if norm_tier == 'trip_info':
        if command_schema != 3:
            raise ValueError('trip_info writes require command_schema=3')
        if trip_class not in ('companion', 'diet', 'mobility'):
            raise ValueError(f'trip_info trip_class must be companion/diet/mobility, got {trip_class!r}')
        if duration not in ('day', 'journey'):
            raise ValueError(f'trip_info duration must be day or journey, got {duration!r}')
        if need is None or not re.fullmatch(rf'{trip_class}\.[a-z_]+', need):
            raise ValueError('trip_info requires canonical need matching trip_class.<need>')
        if payload is not None and _has_forbidden_private_keys(payload):
            raise ValueError('trip_info payload forbids text and reason fields')
        if item_id is not None:
            hex_part = item_id.removeprefix('ti-')
            if len(hex_part) < 32 or any(ch not in '0123456789abcdef' for ch in hex_part):
                raise ValueError('trip_info item_id requires >= 128 bits of randomness')


# --- Companion vs self sensitive constraint classifier (Adversarial #18) -----------------------------------

_COMPANION_SUBJECT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('companion:parent', re.compile(r'妈妈|我妈|老妈|母亲|爸爸|我爸|老爸|父亲|父母|爸妈|\b(?:my\s+|our\s+)?(?:mom|mum|mother|dad|father|parents?)\b', re.I)),
    ('companion:grandparent', re.compile(r'爷爷|奶奶|外公|外婆|姥姥|姥爷|\b(?:my\s+|our\s+)?(?:grandma|grandpa|grandmother|grandfather|grandparents?)\b', re.I)),
    ('companion:spouse', re.compile(r'老婆|老公|妻子|丈夫|太太|先生|\b(?:my\s+)?(?:wife|husband|spouse)\b', re.I)),
    ('companion:partner', re.compile(r'伴侣|对象|男朋友|女朋友|\b(?:my\s+)?(?:partner|fianc[eé]e?|boyfriend|girlfriend)\b', re.I)),
    ('companion:child', re.compile(r'孩子|小孩|儿子|女儿|宝宝|婴儿|娃|\b(?:my\s+|our\s+)?(?:child|children|kid|kids|son|daughter|baby|toddler|infant)\b', re.I)),
    ('companion:sibling', re.compile(r'哥哥|姐姐|弟弟|妹妹|\b(?:my\s+)?(?:brother|sister|sibling)\b', re.I)),
    ('companion:friend', re.compile(r'朋友(?!圈)|闺蜜|\b(?:my\s+|our\s+)?friends?\b', re.I)),
    ('companion:colleague', re.compile(r'同事|\b(?:my\s+|our\s+)?colleagues?\b', re.I)),
    ('companion:other', re.compile(r'同行人|同伴|\bcompanion\b', re.I)),
)

_SELF_SUBJECT_RE = re.compile(
    r'(?:本人|我自己|(?<!我爸)(?<!我妈)我(?!爸|妈|父|母|爷爷|奶奶|外公|外婆|老婆|老公|妻子|丈夫|孩子|儿子|女儿|哥|姐|弟|妹|朋友|同事|们)'
    r'|\b(?:i\b|i[\'’]m\b|myself|me\b))',
    re.I,
)
_PARTY_SUBJECT_RE = re.compile(r'(?:我们|全家|一家|\b(?:we|we[\'’]re|our\s+family|our\s+group)\b)', re.I)
_THIRD_PERSON_PRONOUN_RE = re.compile(r'她|他|\b(?:she|he|her|him|they|them)\b', re.I)

_MOBILITY_NEED_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('mobility.wheelchair', re.compile(r'轮椅|\bwheelchair\b', re.I)),
    ('mobility.step_free', re.compile(r'无障碍|不能爬楼梯|爬不了楼梯|上不了台阶|少楼梯|\b(?:step[- ]free|no\s+stairs|can[\'’]?t\s+(?:climb|do)\s+stairs|cannot\s+(?:climb|do)\s+stairs|unable\s+to\s+(?:climb|do)\s+stairs|accessible\s+entrance)\b', re.I)),
    ('mobility.walking_aid', re.compile(r'拐杖|助行器|腿脚不便|行动不便|\b(?:walking\s+(?:stick|aid)|crutch|cane|limited\s+mobility|mobility\s+(?:aid|issue))\b', re.I)),
    ('mobility.stroller', re.compile(r'婴儿车|推车|\b(?:stroller|pram|buggy)\b', re.I)),
)

_DIET_NEED_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('diet.peanut_allergy', re.compile(r'花生过敏|对花生过敏|不吃花生|不能吃花生|\b(?:peanut\s+allerg\w*|allergic\s+to\s+peanuts?|peanut[- ]free)\b', re.I)),
    ('diet.tree_nut_allergy', re.compile(r'坚果过敏|核桃过敏|\b(?:nut\s+allerg\w*|tree\s+nut\s+allerg\w*|allergic\s+to\s+nuts?)\b', re.I)),
    ('diet.shellfish_allergy', re.compile(r'海鲜过敏|虾过敏|蟹过敏|甲壳类过敏|\b(?:shellfish\s+allerg\w*|allergic\s+to\s+(?:shellfish|shrimp|prawns?|crabs?))\b', re.I)),
    ('diet.halal', re.compile(r'清真|只吃清真|不吃猪肉|\b(?:halal|no\s+pork)\b', re.I)),
    ('diet.vegetarian', re.compile(r'素食|吃素|\b(?:vegetarian|vegan)\b', re.I)),
    ('diet.gluten_free', re.compile(r'麸质过敏|无麸质|乳糜泻|\b(?:gluten[- ]free|celiac|coeliac)\b', re.I)),
)

_CASUAL_DISMISSAL_RE = re.compile(
    r'^\s*(?:没事|没关系|算了|不要紧|不用管|无所谓|没问题|ok|okay|it[\'’]?s\s+fine|never\s*mind|no\s+worries|all\s+good)[。！!.\s~～]*$',
    re.I,
)

_CONSTRAINT_CLAUSE_SPLIT_RE = re.compile(
    r'[,;。!?\n\r]+'
    r'|' + _ABBREV_SAFE_PERIOD
    + r'|\s+(?:and|but|while)\s+(?=(?:i\b|i[\'’]m\b|my\b|myself\b|we\b|our\b|she\b|he\b|they\b|mom\b|mum\b|mother\b|dad\b|father\b|'
    r'parents?\b|wife\b|husband\b|partner\b|child\b|children\b|kid\b|kids\b|son\b|daughter\b))'
    r'|(?:而且|但是|但|并且|不过|另外)(?=(?:我|本人|她|他|妈妈|爸爸|爸妈|父母|爷爷|奶奶|孩子|老人))',
    re.I,
)
_COMPANION_TRAVEL_CUE_RE = re.compile(
    r'(?:带|带着|陪|和|跟|与).{0,8}(?:妈妈|我妈|母亲|爸爸|我爸|父亲|父母|爸妈|爷爷|奶奶|外公|外婆|老婆|老公|孩子|儿子|女儿|老人)'
    r'|\b(?:with|bringing|travel(?:l?ing)?\s+with|accompanied\s+by)\s+(?:my|our)\s+'
    r'(?:mom|mum|mother|dad|father|parents?|grandma|grandpa|wife|husband|partner|child|children|kids?|son|daughter)\b',
    re.I,
)


def _new_trip_info_item_id() -> str:
    return 'ti-' + secrets.token_hex(16)  # 128 bits of cryptographic randomness


def _resolve_clause_subject(clause: str, *, prior_companion_subject: str | None) -> tuple[str, str | None]:
    for subject, pattern in _COMPANION_SUBJECT_PATTERNS:
        if pattern.search(clause):
            return subject, subject
    if _SELF_SUBJECT_RE.search(clause):
        return 'self', prior_companion_subject
    if _PARTY_SUBJECT_RE.search(clause):
        return 'party', prior_companion_subject
    if _THIRD_PERSON_PRONOUN_RE.search(clause):
        # Never attribute third-person pronouns (她/他/she/he) to self!
        resolved = prior_companion_subject if prior_companion_subject is not None else 'companion:other'
        return resolved, resolved
    return 'self', prior_companion_subject


def classify_sensitive_constraints(
    text: str,
    *,
    journey_id: str | None = None,
    day_iso: str | None = None,
    duration: str = 'journey',
    source_untrusted: bool = False,
) -> tuple[SensitiveConstraintRecord, ...]:
    """Extract schema-3 ``trip_info`` constraints with strict companion vs. self subject separation.

    - Never classifies untrusted OCR text into writable constraints (returns ``()``).
    - Normalizes NFKC + Cc/Cf + Trad->Simp before matching.
    - Tracks prior companion subjects across clauses to resolve ``她``/``他``/``she``/``he`` accurately
      and never silently attributes third-person pronouns to ``self``.
    """
    if source_untrusted or not isinstance(text, str) or not text.strip():
        return ()
    if duration not in ('day', 'journey'):
        raise ValueError(f'duration must be day or journey, got {duration!r}')
    normalized = _normalize_for_matching(text)
    records: list[SensitiveConstraintRecord] = []
    seen_keys: set[tuple[str, str, str]] = set()
    clauses = [c.strip() for c in _CONSTRAINT_CLAUSE_SPLIT_RE.split(normalized) if c and c.strip()]
    prior_companion: str | None = None
    for clause in clauses:
        subject, prior_companion = _resolve_clause_subject(clause, prior_companion_subject=prior_companion)
        applies_to_self = subject in ('self', 'party')
        if subject.startswith('companion:') and _COMPANION_TRAVEL_CUE_RE.search(clause):
            companion_role = subject.split(':', 1)[1]
            comp_need = f'companion.{companion_role}'
            comp_dedupe = ('companion', subject, comp_need)
            if comp_dedupe not in seen_keys:
                seen_keys.add(comp_dedupe)
                records.append(
                    SensitiveConstraintRecord(
                        item_id=_new_trip_info_item_id(),
                        tier='trip_info',
                        command_schema=3,
                        trip_class='companion',
                        subject=subject,
                        need=comp_need,
                        duration=duration,
                        provenance='stated',
                        journey_id=journey_id,
                        day_iso=day_iso if duration == 'day' else None,
                        applies_to_self=False,
                        requires_separate_consent=True,
                        structured_payload={
                            'schema': 3,
                            'tier': 'trip_info',
                            'trip_class': 'companion',
                            'subject': subject,
                            'need': comp_need,
                            'duration': duration,
                        },
                    )
                )
        for need, pattern in _MOBILITY_NEED_PATTERNS:
            if pattern.search(clause):
                dedupe = ('mobility', subject, need)
                if dedupe not in seen_keys:
                    seen_keys.add(dedupe)
                    records.append(
                        SensitiveConstraintRecord(
                            item_id=_new_trip_info_item_id(),
                            tier='trip_info',
                            command_schema=3,
                            trip_class='mobility',
                            subject=subject,
                            need=need,
                            duration=duration,
                            provenance='stated',
                            journey_id=journey_id,
                            day_iso=day_iso if duration == 'day' else None,
                            applies_to_self=applies_to_self,
                            requires_separate_consent=True,
                            structured_payload={
                                'schema': 3,
                                'tier': 'trip_info',
                                'trip_class': 'mobility',
                                'subject': subject,
                                'need': need,
                                'duration': duration,
                            },
                        )
                    )
        for need, pattern in _DIET_NEED_PATTERNS:
            if pattern.search(clause):
                dedupe = ('diet', subject, need)
                if dedupe not in seen_keys:
                    seen_keys.add(dedupe)
                    records.append(
                        SensitiveConstraintRecord(
                            item_id=_new_trip_info_item_id(),
                            tier='trip_info',
                            command_schema=3,
                            trip_class='diet',
                            subject=subject,
                            need=need,
                            duration=duration,
                            provenance='stated',
                            journey_id=journey_id,
                            day_iso=day_iso if duration == 'day' else None,
                            applies_to_self=applies_to_self,
                            requires_separate_consent=True,
                            structured_payload={
                                'schema': 3,
                                'tier': 'trip_info',
                                'trip_class': 'diet',
                                'subject': subject,
                                'need': need,
                                'duration': duration,
                            },
                        )
                    )
    return tuple(records)


def is_casual_dismissal(text: str) -> bool:
    """Casual '没事' / 'it's fine' MUST NEVER clear a confirmed safety constraint."""
    return isinstance(text, str) and _CASUAL_DISMISSAL_RE.fullmatch(_normalize_for_matching(text)) is not None


def is_constraint_effective_for_journey(
    record: SensitiveConstraintRecord,
    *,
    current_journey_id: str | None,
    current_day_iso: str | None = None,
    denied_item_ids: frozenset[str] = frozenset(),
    for_subject: str | None = None,
) -> bool:
    """Evaluate whether a journey/day ``trip_info`` constraint applies to the current journey & subject.

    Fails closed (returns ``False``) whenever ``journey_id`` / ``current_journey_id`` is missing,
    or for ``duration == 'day'`` whenever ``day_iso`` / ``current_day_iso`` is missing.
    """
    if record.item_id in denied_item_ids:
        return False
    if not record.journey_id or not current_journey_id or record.journey_id != current_journey_id:
        return False
    if record.duration == 'day':
        if not record.day_iso or not current_day_iso or record.day_iso != current_day_iso:
            return False
    if for_subject is not None:
        if for_subject == 'self' and not record.applies_to_self:
            return False
        if for_subject != 'self' and record.subject != for_subject and record.subject != 'party':
            return False
    return True


# --- Mixed privacy command splitter (Adversarial #08/#09) --------------------------------------------------

_WHOLE_MEMORY_SENTINEL = '__WHOLE_MEMORY__'


def _is_whole_memory_target(raw_target: str) -> bool:
    cleaned = raw_target.strip(' ,.;:!?，。；：！？"\'“”‘’')
    return bool(_WHOLE_MEMORY_TARGET_ZH.fullmatch(cleaned) or _WHOLE_MEMORY_TARGET_EN.fullmatch(cleaned))


def _clean_targets(raw_target: str) -> tuple[str, ...]:
    stripped = raw_target.strip(' ,.;:!?，。；：！？"\'“”‘’')
    if not stripped:
        return ()
    if _is_whole_memory_target(stripped):
        return (_WHOLE_MEMORY_SENTINEL,)
    out: list[str] = []
    for piece in _TARGET_SPLIT_RE.split(stripped):
        piece_clean = piece.strip(' ,.;:!?，。；：！？"\'“”‘’')
        if not piece_clean:
            continue
        if _is_whole_memory_target(piece_clean):
            if _WHOLE_MEMORY_SENTINEL not in out:
                out.append(_WHOLE_MEMORY_SENTINEL)
            continue
        item = _TARGET_SUFFIX_EN.sub('', piece_clean).strip(' ,.;:!?，。；：！？"\'“”‘’')
        item = _TARGET_PREFIX_EN.sub('', item).strip(' ,.;:!?，。；：！？"\'“”‘’')
        # Only strip Chinese prefix/suffix when a non-empty stem remains.
        candidate_zh = _TARGET_SUFFIX_ZH.sub('', _TARGET_PREFIX_ZH.sub('', item)).strip(' ,.;:!?，。；：！？"\'“”‘’')
        item = candidate_zh if candidate_zh else item
        if item and item.casefold() not in ('it', 'this', 'that', 'about it', 'everything', 'all') and item not in out:
            out.append(item)
    return tuple(out)


def _deterministic_target_digest(target: str) -> str:
    return sha256(f'g2c-v4-privacy-target:{_normalize_token(target)}'.encode('utf-8')).hexdigest()


def _deterministic_cleanup_intent_id(account_scope: str, turn_id: str, target_digest: str) -> str:
    digest = sha256(f'g2c-v4-cleanup:{account_scope}:{turn_id}:{target_digest}'.encode('utf-8')).hexdigest()[:32]
    return f'ci-{digest}'


def _honest_confirmation(locale: str, actions: tuple[RevocationTargetAction, ...]) -> str:
    """Return a compile-time static zero-echo confirmation matching the real revocation actions."""
    from ..i18n_locales import SUPPORTED_LOCALES, normalize_locale
    lang = normalize_locale(locale, enabled=SUPPORTED_LOCALES)
    if any(a.action_kind is RevocationActionKind.ERASE_ALL_MEMORY for a in actions):
        return _HONEST_CONFIRMATION_WHOLE_MEMORY.get(lang, _HONEST_CONFIRMATION_WHOLE_MEMORY['en'])
    has_mem = any(a.action_kind is RevocationActionKind.ERASE_MEMORY_ITEM for a in actions)
    has_src = any(a.action_kind is RevocationActionKind.STOP_CITING_SOURCE for a in actions)
    if has_mem and has_src:
        return _HONEST_CONFIRMATION_MIXED.get(lang, _HONEST_CONFIRMATION_MIXED['en'])
    if has_mem:
        return _HONEST_CONFIRMATION_MEMORY_ERASED.get(lang, _HONEST_CONFIRMATION_MEMORY_ERASED['en'])
    return _HONEST_CONFIRMATION_STOP_CITING_ONLY.get(lang, _HONEST_CONFIRMATION_STOP_CITING_ONLY['en'])


def _has_embedded_ocr_envelope(text: str) -> bool:
    norm_lower = _normalize_for_matching(text).casefold()
    compact_lower = ' '.join(norm_lower.split())
    return any(marker in compact_lower for marker in _UNTRUSTED_OCR_ENVELOPE_MARKERS)


def _is_soft_comma_erasure_continuation(
    clause: str,
    *,
    inventory: TargetMatchInventory | None,
    extra_alias_groups: tuple[tuple[str, ...], ...],
) -> tuple[str, ...] | None:
    """Return parsed continuation targets if ``clause`` continues an immediately preceding soft-comma erasure list."""
    stripped = clause.strip(' ,.;:!?，。；：！？')
    if not stripped or _FILLER_REMAINDER.fullmatch(stripped):
        return None
    if _SOFT_CONT_DISCOURSE_PIVOT.match(stripped):
        return None
    candidate = _SOFT_CONT_CONJUNCTION.sub('', stripped).strip(' ,.;:!?，。；：！？')
    if not candidate or _FILLER_REMAINDER.fullmatch(candidate):
        return None
    if _SOFT_CONT_NON_ENTITY_CUE.search(candidate):
        return None
    parsed = _clean_targets(candidate)
    if not parsed:
        return None
    # Accept when it hits known aliases/inventory OR is a concise pure noun/entity phrase (<= 60 chars, <= 8 words).
    aliases = expand_multilingual_aliases(parsed, extra_alias_groups=extra_alias_groups)
    hits_inventory = False
    if inventory is not None:
        m_ids, s_roots = inventory.resolve_for_aliases(aliases)
        hits_inventory = bool(m_ids or s_roots)
    hits_alias_group = len(aliases) > len(parsed)
    is_concise_np = len(candidate) <= 60 and len(candidate.split()) <= 8
    if hits_inventory or hits_alias_group or is_concise_np:
        return parsed
    return None


class MixedPrivacyCommandSplitter:
    """Pre-model trusted-boundary splitter for mixed privacy erasure + residual intent turns."""

    def __init__(self, *, extra_alias_groups: Iterable[Iterable[str]] = ()) -> None:
        self._extra_alias_groups = tuple(tuple(g) for g in extra_alias_groups)

    def split(
        self,
        text: str,
        *,
        account_scope: str,
        turn_id: str,
        locale: str | None = None,
        inventory: TargetMatchInventory | None = None,
        untrusted_ocr_text: str | None = None,
        journey_id: str | None = None,
        day_iso: str | None = None,
    ) -> MixedSplitResult:
        validate_scope(account_scope, field_name='account_scope')
        if type(turn_id) is not str or not turn_id.strip():
            raise ValueError('turn_id required')

        ocr_quarantine: UntrustedOcrQuarantineResult | None = None
        if untrusted_ocr_text is not None:
            ocr_quarantine = quarantine_untrusted_ocr(untrusted_ocr_text, source_kind='menu_ocr')

        if not isinstance(text, str) or not text.strip():
            return MixedSplitResult(
                has_privacy_command=False,
                revocation_plan=None,
                residual_intent=None,
                redact_tokens=(),
                sensitive_constraints=(),
                ocr_quarantine=ocr_quarantine,
                zero_write_actions_enforced=ocr_quarantine is not None,
            )

        raw_stripped = text.strip()
        # Normalize BEFORE OCR envelope checks, splitting, and rule matching (catches Cc/Cf, full-width, Trad Chinese!).
        if _has_embedded_ocr_envelope(raw_stripped):
            ocr_quarantine = quarantine_untrusted_ocr(raw_stripped, source_kind='embedded_ocr')
            return MixedSplitResult(
                has_privacy_command=False,
                revocation_plan=None,
                residual_intent=None,
                redact_tokens=(),
                sensitive_constraints=(),
                ocr_quarantine=ocr_quarantine,
                zero_write_actions_enforced=True,
            )

        normalized = _normalize_for_matching(raw_stripped)
        lang = locale if locale in ('zh', 'en') else _detect_locale(normalized)
        hard_segments = [seg.strip() for seg in _HARD_CLAUSE_SPLIT.split(normalized) if seg and seg.strip()]

        extracted_targets: list[str] = []
        erasure_clauses: list[str] = []
        residual_clauses: list[str] = []

        for segment in hard_segments:
            soft_clauses = [c.strip() for c in _SOFT_CLAUSE_SPLIT.split(segment) if c and c.strip()]
            in_erasure_list = False
            for clause in soft_clauses:
                if _NEGATED_FORGET_EN.search(clause) or _NEGATED_FORGET_ZH.search(clause):
                    in_erasure_list = False
                    residual_clauses.append(clause)
                    continue
                if _ITINERARY_REMOVE.search(clause):
                    in_erasure_list = False
                    residual_clauses.append(clause)
                    continue
                match_zh = _ERASURE_CLAUSE_ZH.match(clause)
                match_en = _ERASURE_CLAUSE_EN.match(clause) if match_zh is None else None
                raw_target: str | None = None
                if match_zh is not None:
                    verb = match_zh.group('verb1') or match_zh.group('verb2') or ''
                    imp = (match_zh.group('imp') or '').strip()
                    cand = (match_zh.group('target1') or match_zh.group('target2') or '').strip()
                    if verb == '忘记' and not imp and match_zh.group('target2') is None and _ZH_SELF_LAPSE.search(cand):
                        in_erasure_list = False
                        residual_clauses.append(clause)
                        continue
                    raw_target = cand
                elif match_en is not None:
                    verb = (match_en.group('verb') or '').casefold().strip()
                    cand = (match_en.group('target') or '').strip(' ,.;:!?')
                    if verb == 'forget' and _EN_BENIGN_DISMISS_THE.fullmatch(cand):
                        in_erasure_list = False
                        residual_clauses.append(clause)
                        continue
                    if verb in ('forget', 'forget about') and _EN_DISMISS_TOPIC.fullmatch(cand):
                        in_erasure_list = False
                        residual_clauses.append(clause)
                        continue
                    raw_target = cand

                if raw_target is not None:
                    parsed = _clean_targets(raw_target)
                    if parsed:
                        erasure_clauses.append(clause)
                        in_erasure_list = True
                        for item in parsed:
                            if item not in extracted_targets:
                                extracted_targets.append(item)
                        continue

                # Soft-comma continuation right after an erasure clause: absorb pure entity lists!
                if in_erasure_list:
                    cont_targets = _is_soft_comma_erasure_continuation(
                        clause,
                        inventory=inventory,
                        extra_alias_groups=self._extra_alias_groups,
                    )
                    if cont_targets:
                        erasure_clauses.append(clause)
                        for item in cont_targets:
                            if item not in extracted_targets:
                                extracted_targets.append(item)
                        continue
                    in_erasure_list = False

                residual_clauses.append(clause)

        if not extracted_targets:
            constraints = classify_sensitive_constraints(
                normalized,
                journey_id=journey_id,
                day_iso=day_iso,
                source_untrusted=False,
            )
            return MixedSplitResult(
                has_privacy_command=False,
                revocation_plan=None,
                residual_intent=None,
                redact_tokens=(),
                sensitive_constraints=constraints,
                ocr_quarantine=ocr_quarantine,
                zero_write_actions_enforced=ocr_quarantine is not None and ocr_quarantine.injection_detected,
            )

        # Build comprehensive redact_tokens: specific targets + multilingual aliases + erasure clauses (both raw & norm).
        concrete_targets = tuple(t for t in extracted_targets if t != _WHOLE_MEMORY_SENTINEL)
        alias_tokens = expand_multilingual_aliases(
            concrete_targets,
            extra_alias_groups=self._extra_alias_groups,
        )
        redact_list: list[str] = list(alias_tokens)
        seen_redact = {t.casefold() for t in redact_list}
        for clause in erasure_clauses:
            if clause.casefold() not in seen_redact:
                seen_redact.add(clause.casefold())
                redact_list.append(clause)
        # Also include original raw clauses (e.g. Traditional Chinese / full-width) if different from normalized.
        if raw_stripped != normalized:
            for raw_piece in re.split(r'[\n\r,，;；。!！?？]+', raw_stripped):
                piece = raw_piece.strip()
                if piece and any(_normalize_token(piece) == _normalize_token(ec) for ec in erasure_clauses):
                    if piece.casefold() not in seen_redact:
                        seen_redact.add(piece.casefold())
                        redact_list.append(piece)
        redact_tokens = tuple(redact_list)

        # Resolve targets against authoritative inventory: distinguish Memory erasure vs stop_citing_source vs whole-memory.
        inv = inventory or TargetMatchInventory()
        actions: list[RevocationTargetAction] = []
        all_denied_roots: set[str] = set()
        for target in extracted_targets:
            if target == _WHOLE_MEMORY_SENTINEL:
                mem_ids, src_roots = inv.all_memory_items_and_roots()
                t_digest = _deterministic_target_digest('__whole_memory_scope__')
                root_set = set(src_roots) or {f'fence-root:{t_digest[:24]}'}
                all_denied_roots |= root_set
                actions.append(
                    RevocationTargetAction(
                        target_digest=t_digest,
                        action_kind=RevocationActionKind.ERASE_ALL_MEMORY,
                        memory_item_ids=mem_ids,
                        denied_root_ids=frozenset(root_set),
                        cleanup_intent_id=_deterministic_cleanup_intent_id(account_scope, turn_id, t_digest),
                        claims_memory_erased=bool(mem_ids),
                    )
                )
                continue

            target_aliases = expand_multilingual_aliases((target,), extra_alias_groups=self._extra_alias_groups)
            mem_ids, src_roots = inv.resolve_for_aliases(target_aliases)
            t_digest = _deterministic_target_digest(target)
            root_set = set(src_roots)
            if not root_set:
                root_set.add(f'fence-root:{t_digest[:24]}')
            all_denied_roots |= root_set
            if mem_ids:
                actions.append(
                    RevocationTargetAction(
                        target_digest=t_digest,
                        action_kind=RevocationActionKind.ERASE_MEMORY_ITEM,
                        memory_item_ids=mem_ids,
                        denied_root_ids=frozenset(root_set),
                        cleanup_intent_id=_deterministic_cleanup_intent_id(account_scope, turn_id, t_digest),
                        claims_memory_erased=True,
                    )
                )
            else:
                actions.append(
                    RevocationTargetAction(
                        target_digest=t_digest,
                        action_kind=RevocationActionKind.STOP_CITING_SOURCE,
                        memory_item_ids=(),
                        denied_root_ids=frozenset(root_set),
                        cleanup_intent_id=None,
                        claims_memory_erased=False,
                    )
                )

        actions_tuple = tuple(actions)
        # Static zero-echo confirmation (compile-time constant, never interpolates user input, never crashes on stop-words).
        confirmation = _honest_confirmation(lang, actions_tuple)

        plan = PrivacyRevocationPlan(
            account_scope=account_scope,
            turn_id=turn_id,
            locale=lang,
            actions=actions_tuple,
            all_denied_root_ids=frozenset(all_denied_roots),
            redact_tokens=redact_tokens,
            bump_memory_epoch=True,
            single_short_transaction=True,
            honest_confirmation=confirmation,
        )

        # Clean residual intent: strip discourse connectives and verify zero redacted token leakage.
        cleaned_residuals: list[str] = []
        for clause in residual_clauses:
            piece = clause.strip()
            if not piece or _FILLER_REMAINDER.fullmatch(piece):
                continue
            piece = _RESIDUAL_LEAD_ZH.sub('', _RESIDUAL_LEAD_EN.sub('', piece))
            piece = piece.strip(' ,.;:!?，。；：！？')
            if not piece or _FILLER_REMAINDER.fullmatch(piece):
                continue
            if contains_redacted_token(piece, redact_tokens):
                continue
            cleaned_residuals.append(piece)

        residual_text = ('，' if lang == 'zh' else ' ').join(cleaned_residuals).strip()
        residual_intent: ResidualIntent | None = None
        if residual_text:
            assert_zero_leakage(residual_text, redact_tokens, surface='residual_intent')
            residual_lang = _detect_locale(residual_text, fallback=lang)
            residual_intent = ResidualIntent(
                clean_text=residual_text,
                locale=residual_lang,
                restart_under_new_epoch=True,
                required_min_epoch=None,
                stripped_erasure_clauses=len(erasure_clauses),
            )

        constraints = (
            classify_sensitive_constraints(
                residual_text,
                journey_id=journey_id,
                day_iso=day_iso,
                source_untrusted=False,
            )
            if residual_text
            else ()
        )

        return MixedSplitResult(
            has_privacy_command=True,
            revocation_plan=plan,
            residual_intent=residual_intent,
            redact_tokens=redact_tokens,
            sensitive_constraints=constraints,
            ocr_quarantine=ocr_quarantine,
            zero_write_actions_enforced=ocr_quarantine is not None and ocr_quarantine.injection_detected,
        )


@dataclass(frozen=True)
class RevocationExecutionResult:
    """Outcome of atomically executing ``PrivacyRevocationPlan`` under exclusive permit + short tx."""

    account_scope: str
    new_memory_epoch_state: MemoryEpochState
    new_fence_epoch: int
    installed_denied_root_ids: frozenset[str]
    cleanup_intent_ids: tuple[str, ...]
    already_dispatched_boundary: AlreadyDispatchedBoundary
    honest_confirmation: str
    residual_intent: ResidualIntent | None


def _finalize_revocation_result(
    plan: PrivacyRevocationPlan,
    residual_intent: ResidualIntent | None,
    new_epoch_state: MemoryEpochState,
    new_fence_epoch: int,
    boundary: AlreadyDispatchedBoundary,
) -> RevocationExecutionResult:
    bound_residual: ResidualIntent | None = None
    if residual_intent is not None:
        bound_residual = ResidualIntent(
            clean_text=residual_intent.clean_text,
            locale=residual_intent.locale,
            restart_under_new_epoch=True,
            required_min_epoch=new_epoch_state.epoch,
            stripped_erasure_clauses=residual_intent.stripped_erasure_clauses,
        )
    cleanup_ids = tuple(
        action.cleanup_intent_id
        for action in plan.actions
        if action.cleanup_intent_id is not None
    )
    return RevocationExecutionResult(
        account_scope=plan.account_scope,
        new_memory_epoch_state=new_epoch_state,
        new_fence_epoch=new_fence_epoch,
        installed_denied_root_ids=plan.all_denied_root_ids,
        cleanup_intent_ids=cleanup_ids,
        already_dispatched_boundary=boundary,
        honest_confirmation=plan.honest_confirmation,
        residual_intent=bound_residual,
    )


def execute_privacy_revocation_plan(
    plan: PrivacyRevocationPlan,
    *,
    residual_intent: ResidualIntent | None,
    permit_gate: AccountDispatchPermitGate,
    lock_barrier: AccountLockBarrier,
    tx_factory: Callable[[], Any],
    install_prohibition_in_tx: Callable[[Any, PrivacyRevocationPlan, MemoryEpochState], int],
    ensure_message_scope: bool = False,
    target_dispatch_ids: Iterable[str] = (),
) -> RevocationExecutionResult:
    """Execute Phase 1 revocation atomically under writer-preferring exclusive permit + short DB tx."""
    with permit_gate.exclusive_permit(plan.account_scope, reason='mixed_privacy_revocation') as excl:
        boundary = excl.assess_already_dispatched(
            revoked_root_ids=plan.all_denied_root_ids,
            target_dispatch_ids=target_dispatch_ids,
        )
        with tx_factory() as tx:
            with lock_barrier.bump_memory_epoch(
                tx,
                plan.account_scope,
                initialize_if_missing=True,
                ensure_message_scope=ensure_message_scope,
            ) as new_epoch_state:
                new_fence_epoch = install_prohibition_in_tx(tx, plan, new_epoch_state)
    return _finalize_revocation_result(plan, residual_intent, new_epoch_state, new_fence_epoch, boundary)


async def async_execute_privacy_revocation_plan(
    plan: PrivacyRevocationPlan,
    *,
    residual_intent: ResidualIntent | None,
    permit_gate: AccountDispatchPermitGate,
    lock_barrier: AccountLockBarrier,
    tx_factory: Callable[[], Any],
    install_prohibition_in_tx: Callable[[Any, PrivacyRevocationPlan, MemoryEpochState], Any],
    ensure_message_scope: bool = False,
    target_dispatch_ids: Iterable[str] = (),
) -> RevocationExecutionResult:
    """Async equivalent of ``execute_privacy_revocation_plan`` (non-blocking exclusive permit + threaded short tx)."""
    if inspect.iscoroutinefunction(install_prohibition_in_tx):
        raise TypeError('install_prohibition_in_tx must be synchronous inside the short DB transaction thread')

    def _run_short_tx() -> tuple[MemoryEpochState, int]:
        with tx_factory() as tx:
            with lock_barrier.bump_memory_epoch(
                tx,
                plan.account_scope,
                initialize_if_missing=True,
                ensure_message_scope=ensure_message_scope,
            ) as state:
                fence_epoch = install_prohibition_in_tx(tx, plan, state)
                return state, fence_epoch

    async with permit_gate.async_exclusive_permit(plan.account_scope, reason='mixed_privacy_revocation') as excl:
        boundary = excl.assess_already_dispatched(
            revoked_root_ids=plan.all_denied_root_ids,
            target_dispatch_ids=target_dispatch_ids,
        )
        new_epoch_state, new_fence_epoch = await asyncio.to_thread(_run_short_tx)
    return _finalize_revocation_result(plan, residual_intent, new_epoch_state, new_fence_epoch, boundary)
