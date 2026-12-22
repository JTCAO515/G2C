"""#2626 Part 2 (CJ_LIO_MEMORY_SAVE_PROOF, off by default): a passive "X is saved" sentence needs a saved item of the same RUN.

"Your museum preference is now saved." is false while the preference is only a suggestion and true after the traveler
taps Remember, so the words alone cannot decide it, and neither can the current memory state (a later tap would change
how an old answer reads). The worker therefore decides once, when the answer is finished, against the saved items that
this RUN's answer was really given, and commits the verdict as an effect: the positions of the sentences that no given
item supports. It holds numbers only, no text of the answer or of any item. The API replaces those sentences when it
shows the answer; a RUN without the effect is shown as before.

Only affirmative statements about saving or reading preferences need support; questions, negations and
"after you tap" wording are not claims. Words that cannot be compared (the sentence in one script, every saved item in
the other) are left alone.
"""
import logging
import os
import re
import unicodedata

EFFECT = 'lio_memory_save_unproved.1:'
_MAX = 32
_MAX_SENTENCE = 400   # a longer sentence is not judged; with whitespace runs folded, every pattern stays linear

_DONE_EN = r"(?:saved|added|stored|recorded)"
_PLACE_EN = r"(?:your\s+)?(?:saved\s+)?(?:preferences|memory|memories)\b"
_BE_EN = r"\b(?:is|are|has\s+been|have\s+been|was|were)\s+(?:(?:now|already|just|also)\s+)*"
_READ_EN = r"\bI(?:'ve| have)? (?:can |just |already )?(?:see|read|checked|retrieved|found|loaded) your (?:saved )?"
_EN = (
    ('read', re.compile(_READ_EN + r"preferences? for (?P<what>[^.,;:!?\n]{1,48})", re.I)),
    ('read', re.compile(_READ_EN + r"(?P<what>[^.,;:!?\n]{0,48}?)\b(?:preferences?|memories|memory)\b", re.I)),
    ('saved', re.compile(r"\byour (?P<what>[^.,;:!?\n]{0,48}?)\bpreferences? " + _BE_EN + r"on file\b", re.I)),
    ('saved', re.compile(r"\byour preference for (?P<what>[^.,;:!?\n]{1,48}?) " + _BE_EN + _DONE_EN + r"\b", re.I)),
    ('saved', re.compile(r"\byour\s+(?P<what>[^.,;:!?\n]{0,48}?)\s*\bpreferences?\s*" + _BE_EN + _DONE_EN + r"\b", re.I)),
    ('saved', re.compile(r"^(?P<what>[^.,;:!?\n]{0,64}?)" + _BE_EN + _DONE_EN + r"\s+(?:to|in|into|on|among)\s+" + _PLACE_EN,
                         re.I)),
    ('saved', re.compile(r"^(?P<what>[^.,;:!?\n]{0,64}?)\b(?:is|are)\s+now\s+(?:on|in|among)\s+your\s+" + _PLACE_EN, re.I)),
)
_VERB_ZH = r'(?:添加|保存|记录|存|记|加)'
_PLACE_ZH = r'(?:你的)?[^。！？，,；;：:\n]{0,4}?(?:偏好|记忆)'
_ZH = (
    ('read', re.compile(r'我(?:已经|已|可以|能|刚刚)?(?:读取|读到|看到|看见|查到|找到)(?:了)?你的?(?:已保存的)?'
                        r'(?P<what>[^。！？，,；;：:\n]{0,16}?)(?:偏好|记忆)')),
    ('saved', re.compile(r'(?P<what>[^。！？，,；;：:\n]{0,16}?)偏好(?:已经|已)在档')),
    ('saved', re.compile(r'(?:已经|已)(?:将|把)(?P<what>[^。！？，,；;：:\n]{1,24}?)' + _VERB_ZH + r'(?:到|进|入|在)了?'
                         + _PLACE_ZH)),
    ('saved', re.compile(r'^(?P<what>[^。！？，,；;：:\n]{1,24}?)(?:现在)?(?:已经|已)(?:被)?' + _VERB_ZH
                         + r'(?:到|进|入|在)了?' + _PLACE_ZH)),
    ('saved', re.compile(r'(?P<what>[^。！？，,；;：:\n]{0,16}?)偏好(?:现在)?也?(?:已经|已)(?:被)?(?:保存|存好|存下|记下|记录|添加)')),
)
_OPEN_EN = re.compile(r"\b(?:not|no|nothing|never|none|neither|if|once|after|until|when|unless|whether|can't|cannot|won't|would|will)\b|n't\b|\?", re.I)
_OPEN_ZH = re.compile(r'没|未|不(?!吃|喝|喜欢|爱|想吃|想喝)|如果|一旦|之后|以后|后才|才会|才能|要是|是否|吗|[？?]')
_STOP_EN = frozenset('''a an the this that these those it its your you i my me for of to in on at and or with as by from
    preference preferences memory memories profile saved like likes liking love loves prefer prefers travel trip new now
    already just also both is are was were has have been'''.split())
_STOP_ZH = frozenset('喜欢 欢的 偏好 你的 这个 这条 这项 一个 一条 爱好 旅行 出行 已经 现在 关于 对于 保存 记忆'.split())
_SENTENCE_END = re.compile(r'(?<=[。！？!?\n])|(?<=\.)(?=\s)')
_HAN = re.compile(r'[㐀-鿿]+')
_KANA_CORE = r'\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fd-\u30ff\u31f0-\u31ff'
_KANA = re.compile(rf'[{_KANA_CORE}]')
_KATAKANA = re.compile(r'[\u30a1-\u30fa\u30fc]{2,}')
_CYRILLIC = re.compile(r'[\u0400-\u04ff\u0500-\u052f]')
_CYRILLIC_WORD = re.compile(r'[\u0400-\u04ff]{3,}')
_HANGUL = re.compile(r'[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7af\ud7b0-\ud7ff]')
_HANGUL_WORD = re.compile(r'[\uac00-\ud7af]{2,}')
# A like-verb joins its object to whatever stands before it ("你喜欢博物馆", "我喜欢博物馆"): split the Han run there
# so no pair spans the verb. Applied to claims and saved items alike.
_LIKE_ZH = re.compile(r'喜欢|喜爱|偏爱')
# Who the preference belongs to is not its topic: "你的博物馆偏好" names 博物馆, "您对博物馆的偏好" too.
_OWNER_ZH = re.compile(r'^\s*(?:你们|您们|你|您)(?:的|对于|对)?')
_LATIN = re.compile(r'[a-z]{3,}')

_RU_SUFFIX = re.compile(r'(?:ями|ами|ого|его|ому|ему|ими|ыми|ых|их|ях|ах|ое|ее|ая|яя|ой|ей|ом|ем|ов|ев|у|ю|а|я|е|и|ы|о|й|ь)$')
_KO_PARTICLE = re.compile(r'(?:으로|에서|부터|까지|을|를|이|가|은|는|에|의|도|로|와|과)$')
_STOP_RU = frozenset('ваш ваша ваше ваши мой моя мое мои это этот эта эти уже теперь сейчас также еще для про при или но что как предп памят запис замет списо пуст'.split())
_STOP_KO = frozenset('당신의 회원님의 선호 선호도 취향 기억 메모 저장 기록 추가 이미 방금 이제 목록 리스트 현재 비어'.split())
_STOP_FR = frozenset('''votre vos mon ma mes cette ces cela dans pour avec sans sur par des les une est sont ete
    maintenant deja aussi bien preference preferences memoire memoires souvenir liste vide aime adore prefere'''.split())
_STOP_ES = frozenset('''tus sus esto eso esta este para con sin por las los una esta estan sido ahora tambien
    preferencia preferencias memoria memorias recuerdo lista vacia gusta prefiero'''.split())
_STOP_JA = frozenset('メモリ メモリー リスト プリファレンス'.split())
_TRIP_JA = re.compile(r'旅行|行程|日程|旅程|プラン|予定|スケジュール|[0-9０-９一二三四五六七八九十]+日目')
_TRIP_KO = re.compile(r'여행|일정|계획|스케줄|[0-9]+일\s*차|첫째\s*날|둘째\s*날|셋째\s*날')

# Require a French-only signal (avoid matching English "preference").
_FR_CUE = re.compile(
    r"(?<![a-z])(?:préférences?|mémoires?|mémoris[eé]|enregistr[eé]|sauvegard[eé]|"
    r"j[' ]ai\s+(?:bien\s+|d[eé]j[aà]\s+|juste\s+)?(?:enregistr|sauvegard|m[eé]moris|not|ajout|lu|trouv|consult|v[eé]rifi)|"
    r"je\s+vois\s+(?:votre|vos)|(?:votre|vos)\s+[^.,;:!?\n]{0,36}(?:pr[eé]f[eé]rence|m[eé]moire)|"
    r"liste\s+de\s+pr[eé]f[eé]rences)(?![a-z])", re.I)
_ES_CUE = re.compile(
    r"(?<![a-z])(?:preferencias?|memoria|guardad[oa]s?|registrad[oa]s?|recordad[oa]s?|a[ñn]adid[oa]s?|agregad[oa]s?|"
    r"he\s+(?:ya\s+)?(?:guardado|registrado|recordado|anotado|a[ñn]adido|agregado|le[ií]do|encontrado|consultado|revisado)|"
    r"veo\s+(?:tu|tus)|(?:tu|tus|su|sus)\s+[^.,;:!?\n]{0,36}(?:preferencia|memoria)|vac[ií]a)(?![a-z])|[¿]", re.I)

_JA = (
    ('empty', re.compile(r'(?:好み|嗜好|メモリ|メモリー|記憶)(?:リスト)?は(?:現在|今のところ)?空(?:です|になっています)')),
    ('read', re.compile(r'(?:保存された|記憶されている|あなたの)(?P<what>[^。！？、，,\n]{0,20}?)(?:の)?(?:好み|嗜好|メモリ|メモリー|記憶)(?:を)?(?:確認|読み込|取得|参照)(?:しました|いたしました|できます|できました)')),
    ('saved', re.compile(r'(?:あなたの)?(?P<what>[^。！？、，,\n]{0,20}?)(?:の)?(?:好み|嗜好|メモリ|メモリー|記憶)(?:は|を|も|に|へ)(?:すでに|もう|ただいま)?(?:保存|記録|登録|追加)(?:しました|いたしました|しておきました|されました|済みです|されています|してあります|完了しました)')),
    ('saved', re.compile(r'(?:あなたの)?(?P<what>[^。！？、，,\n]{0,20}?)(?:を|は|も)(?:すでに|もう)?(?:覚えておきました|覚えました|記憶しました|記憶しておきました|メモしました|メモしておきました|記録しました)')),
    ('saved', re.compile(r'(?P<what>[^。！？、，,\n]{0,20}?)(?:保存しました|保存しておきました|保存されました|保存済みです|覚えておきました|記憶しました|記憶しておきました)')),
)
_RU = (
    ('empty', re.compile(r'(?:список\s+)?(?:ваш\w*\s+)?(?:предпочтени\w*|памят\w*)\s+(?:сейчас\s+)?пуст\w*', re.I)),
    ('read', re.compile(r'(?:я\s+)?(?:вижу|прочитал[аи]?|нашел|нашла|нашли|проверил[аи]?)\s+(?:ваш[иеу]?\s+)?(?:сохраненн\w*\s+)?предпочтени\w*\s+(?:к|для|насчет|о)\s+(?P<what>[^.,;:!?\n]{1,48})', re.I)),
    ('read', re.compile(r'(?:я\s+)?(?:вижу|прочитал[аи]?|нашел|нашла|нашли|проверил[аи]?)\s+(?:ваш[иеу]?\s+)?(?:сохраненн\w*\s+)?(?P<what>[^.,;:!?\n]{0,48}?)(?:предпочтени\w*|памят\w*)', re.I)),
    ('saved', re.compile(r'(?:я\s+)?(?:уже\s+|только\s+что\s+)?(?:сохранил[аи]?|запомнил[аи]?|записал[аи]?|добавил[аи]?)\s+(?:ваш[уие]?\s+|эт[оу]\s+)?(?:предпочтени\w*|заметк\w*)\s+(?:к|для|насчет|о)\s+(?P<what>[^.,;:!?\n]{1,48})', re.I)),
    ('saved', re.compile(r'(?:я\s+)?(?:уже\s+|только\s+что\s+)?(?:сохранил[аи]?|запомнил[аи]?|записал[аи]?|добавил[аи]?)\s+(?:ваш[уие]?\s+|эт[оу]\s+)?(?P<what>[^.,;:!?\n]{0,48}?)(?:предпочтени\w*|памят\w*|заметк\w*)', re.I)),
    ('saved', re.compile(r'(?:ваш[аеиу]?\s+)?(?P<what>[^.,;:!?\n]{0,48}?)(?:предпочтени\w*|памят\w*)\s+(?:теперь\s+|уже\s+)?(?:сохранен[оаы]?|записан[оаы]?|добавлен[оаы]?|в\s+памяти)', re.I)),
    ('saved', re.compile(r'^(?P<what>[^.,;:!?\n]{0,48}?)\s+(?:уже\s+|теперь\s+)?(?:сохранен[оаы]?|добавлен[оаы]?|записан[оаы]?)\s+в\s+(?:ваш[уи]?\s+)?(?:памят\w*|предпочтени\w*)', re.I)),
    ('saved', re.compile(r'(?:я\s+)?(?:уже\s+|только\s+что\s+)?(?:запомнил[аи]?|сохранил[аи]?)\s+(?P<what>это)(?![а-я])', re.I)),
)
_KO = (
    ('empty', re.compile(r'(?:선호(?:도)?|기억)\s*(?:목록이|리스트가)?\s*(?:현재\s*)?비어\s*있')),
    ('read', re.compile(r'(?:저장된\s*)?(?P<what>[^.,;:!?\n]{0,30}?)\s*(?:선호(?:도)?|취향|기억)(?:를|을)?\s*(?:확인|불러왔|읽었|찾았)')),
    ('saved', re.compile(r'(?:(?:당신의|회원님의)\s*)?(?P<what>[^.,;:!?\n]{0,30}?)\s*(?:선호(?:도)?|취향|기억|메모)(?:를|을|가|이|은|는|에)?\s*(?:이미|방금|이제)?\s*(?:저장|기록|기억|추가)(?:했|하였|됐|되었|해\s*두었|해\s*뒀|해\s*놓았|해\s*놨)')),
    ('saved', re.compile(r'(?P<what>[^.,;:!?\n]{0,30}?)(?:기억해\s*(?:두었|뒀|놓았|놨|했)|저장해\s*(?:두었|뒀|놓았|놨|했)|저장(?:했|하였|됐|되었)|기록(?:했|하였|됐|되었))')),
)
_FR = (
    ('empty', re.compile(r"(?<![a-z])(?:votre\s+)?(?:liste\s+de\s+)?(?:preferences|memoire)\s+est\s+(?:actuellement\s+)?vide(?![a-z])", re.I)),
    ('read', re.compile(r"(?<![a-z])(?:je\s+vois|j[' ]ai\s+(?:lu|trouve|consulte|verifie))\s+(?:votre|vos)\s+(?:preferences?|memoires?)\s+(?:pour|de)\s+(?P<what>[^.,;:!?\n]{1,48})", re.I)),
    ('read', re.compile(r"(?<![a-z])(?:je\s+vois|j[' ]ai\s+(?:lu|trouve|consulte|verifie))\s+(?:votre|vos)\s+(?P<what>[^.,;:!?\n]{0,48}?)(?:preferences?|memoires?)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])j[' ]ai\s+(?:bien\s+|deja\s+|juste\s+)?(?:enregistre|sauvegarde|memorise|note|ajoute)\s+(?:votre|vos)\s+(?:preferences?|memoires?)\s+(?:pour|de)\s+(?P<what>[^.,;:!?\n]{1,48})", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:votre|vos)\s+(?:preferences?|memoires?)\s+(?:pour|de)\s+(?P<what>[^.,;:!?\n]{1,48}?)\s+(?:est|sont|a\s+ete|ont\s+ete)\s+(?:desormais\s+|maintenant\s+|deja\s+|bien\s+)?(?:enregistree?s?|sauvegardee?s?|memorisee?s?|notee?s?|ajoutee?s?)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])j[' ]ai\s+(?:bien\s+|deja\s+|juste\s+)?(?:enregistre|sauvegarde|memorise|note|ajoute)\s+(?:votre\s+|vos\s+|cela|ca|le|la|les|cette\s+|ces\s+)?(?P<what>[^.,;:!?\n]{0,48}?)(?:preferences?|memoires?|souvenirs?|dans\s+vos\s+preferences|dans\s+votre\s+memoire)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:votre|vos)\s+(?P<what>[^.,;:!?\n]{0,48}?)\s*(?:preferences?|memoires?)\s+(?:est|sont|a\s+ete|ont\s+ete)\s+(?:desormais\s+|maintenant\s+|deja\s+|bien\s+)?(?:enregistree?s?|sauvegardee?s?|memorisee?s?|notee?s?|ajoutee?s?)(?![a-z])", re.I)),
    ('saved', re.compile(r"^(?P<what>[^.,;:!?\n]{0,48}?)\s+(?:est|sont|a\s+ete|ont\s+ete)\s+(?:maintenant\s+|deja\s+)?(?:enregistree?s?|sauvegardee?s?|ajoutee?s?)\s+(?:dans|a)\s+(?:vos|votre)\s+(?:preferences|memoire)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])j[' ]ai\s+(?:bien\s+|deja\s+|juste\s+)?(?:memorise|enregistre|sauvegarde)\s+(?P<what>cela|ca)(?![a-z])", re.I)),
)
_ES = (
    ('empty', re.compile(r"(?<![a-z])(?:tu\s+)?(?:lista\s+de\s+)?(?:preferencias|memoria)\s+esta\s+(?:actualmente\s+)?vacia(?![a-z])", re.I)),
    ('read', re.compile(r"(?<![a-z])(?:veo|he\s+(?:leido|encontrado|consultado|revisado))\s+(?:tu|tus)\s+(?:preferencias?|memorias?)\s+(?:por|de|para)\s+(?P<what>[^.,;:!?\n]{1,48})", re.I)),
    ('read', re.compile(r"(?<![a-z])(?:veo|he\s+(?:leido|encontrado|consultado|revisado))\s+(?:tu|tus)\s+(?P<what>[^.,;:!?\n]{0,48}?)(?:preferencias?|memorias?)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])he\s+(?:ya\s+)?(?:guardado|registrado|recordado|anotado|anadido|agregado)\s+(?:tu|tus|su|sus)\s+(?:preferencias?|memorias?)\s+(?:por|de|para)\s+(?P<what>[^.,;:!?\n]{1,48})", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:tu|tus|su|sus)\s+(?:preferencias?|memorias?)\s+(?:por|de|para)\s+(?P<what>[^.,;:!?\n]{1,48}?)\s+(?:estan?|ha(?:n)?\s+sido|fue(?:ron)?)\s+(?:ahora\s+|ya\s+)?(?:guardad[oa]s?|registrad[oa]s?|recordad[oa]s?|anadid[oa]s?|agregad[oa]s?)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])he\s+(?:ya\s+)?(?:guardado|registrado|recordado|anotado|anadido|agregado)\s+(?:tu\s+|tus\s+|su\s+|sus\s+|eso|esto|lo\s+)?(?P<what>[^.,;:!?\n]{0,48}?)(?:preferencias?|memorias?|recuerdos?|en\s+tus\s+preferencias|en\s+tu\s+memoria)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:tu|tus|su|sus)\s+(?P<what>[^.,;:!?\n]{0,48}?)\s*(?:preferencias?|memorias?)\s+(?:estan?|ha(?:n)?\s+sido|fue(?:ron)?)\s+(?:ahora\s+|ya\s+)?(?:guardad[oa]s?|registrad[oa]s?|recordad[oa]s?|anadid[oa]s?|agregad[oa]s?)(?![a-z])", re.I)),
    ('saved', re.compile(r"^(?P<what>[^.,;:!?\n]{0,48}?)\s+(?:estan?|ha(?:n)?\s+sido)\s+(?:ahora\s+|ya\s+)?(?:guardad[oa]s?|anadid[oa]s?|agregad[oa]s?)\s+en\s+(?:tus|tu)\s+(?:preferencias|memoria)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])he\s+(?:ya\s+)?(?:guardado|recordado|registrado)\s+(?P<what>eso|esto)(?![a-z])", re.I)),
)
_OPEN_JA = re.compile(r'ません|ていない|ていません|なかった|せずに|ないで|できない|できません|もし|たら|れば|場合|あとで|後に|タップ|押せ|押す|押して|確認すれば|かどうか|かな|でしょうか|[？?]')
_OPEN_RU = re.compile(r'(?<![а-я])(?:не|нет|ничего|никогда|если|после|когда|пока|только\s+после|нажм\w*|подтверд\w*|ли)(?![а-я])|\?', re.I)
_OPEN_KO = re.compile(r'않|못\s*|아니|없|안\s*(?:저장|기억|기록|삭제|변경|업데이트)|만약|하면|누르|누른|눌러|확인하면|후에|인지|나요\?|까요\?|[?]')
_OPEN_FR = re.compile(r"(?<![a-z])(?:pas|ne|n[' ]|jamais|rien|aucun\w*|si|apres|quand|lorsque|une\s+fois|avant|jusqu|appuy\w*|cliqu\w*|confirm\w*|sera|seront|serait|peut|pouvez)(?![a-z])|\?", re.I)
_OPEN_ES = re.compile(r"(?<![a-z])(?:no|nunca|nada|ningun\w*|si|despues|cuando|una\s+vez|antes|hasta|toca\w*|pulsa\w*|confirm\w*|estara|sera)(?![a-z])|[¿?]", re.I)


def _fold_latin_i18n(text):
    out = []
    for ch in text:
        code = ord(ch)
        if code < 0x0250 or 0x1e00 <= code <= 0x1eff:
            for part in unicodedata.normalize('NFD', ch):
                if unicodedata.category(part) != 'Mn':
                    out.append(part)
        else:
            out.append(ch)
    return ''.join(out).replace('œ', 'oe').replace('æ', 'ae')


def _clause_lang(clause):
    """Detect clause script/language, checking Japanese kana, Cyrillic, and Hangul BEFORE Han."""
    if _KANA.search(clause):
        return 'ja'
    if _CYRILLIC.search(clause):
        return 'ru'
    if _HANGUL.search(clause):
        return 'ko'
    if _HAN.search(clause):
        return 'zh'
    if _FR_CUE.search(clause):
        return 'fr'
    if _ES_CUE.search(clause):
        return 'es'
    return 'en'


def enabled():
    value = os.environ.get('CJ_LIO_MEMORY_SAVE_PROOF', 'off')
    if value not in ('off', 'on'):
        logging.getLogger('cj_usage.audit').info('LIO_MEMORY_SAVE_PROOF_INVALID')
        return False
    return value == 'on'


# Keep the RUN's sentence numbers. Within a sentence, a condition may introduce
# its consequence, but a later "I will ..." cannot qualify an earlier save.
_CLAUSE = re.compile(
    r'[;；—]|\b(?:and|but|so|yet|while)\s+(?=(?:your|i|we|you|it|will|would)\b)|而且|并且|但是|但|同时|所以', re.I)
_STATEMENT = re.compile(r'[;；]')
_CONDITION = r'(?:if|once|after|when|unless|until|whether)\b|如果|一旦|要是|假如|只有'
_COMMA = re.compile(rf'[,，](?!\s*(?:{_CONDITION}))', re.I)
# A condition anywhere earlier in the same statement (up to a semicolon or the sentence end) governs every later
# clause, joined by a comma, "and" or "so": "Sure, if you tap Remember, your ... is saved" is not a claim. "After" and
# "when" (之后, 以后) are conditions only with the action that saves ("after you tap Remember"), not as past time
# ("After you mentioned it, ..."), and telling the traveler there is no need to tap Remember is no condition at all.
_ACTION_EN = r"(?:tap|tapping|click|clicking|press|pressing|hit|select|confirm|confirming|approve|approving|save|saving|agree|accept|choose)"
_ACTION_ZH = r'(?:点|按|确认|同意|保存|选)'
_CONDITION_BEFORE = re.compile(
    r"\b(?:if|once|unless|until|whether|as soon as|provided|as long as)\b"
    rf"|\b(?:after|when|whenever)\s+(?:\w+\s+){{0,3}}?{_ACTION_EN}\b|\b(?:after|when|whenever)\s+{_ACTION_EN}\b"
    r"|\b(?:tap|tapping|click|clicking|press|pressing|hit|select)\b[^.;!?]{0,24}?\bremember\b"
    rf'|如果|一旦|要是|假如|只要|只有|等你|{_ACTION_ZH}[^。；;，,]{{0,8}}?(?:之后|以后|后)'
    r'|点(?:击|一下|完)?了?[^。；;，,]{0,4}?记住', re.I)
# Reassurance and "no need to tap Remember" neither negate nor condition the claim that follows them.
_REASSURANCE = re.compile(
    r"\b(?:no need to|(?:you )?(?:do not|don't|doesn't) (?:need|have) to|(?:you )?no longer need to|needn't|"
    r"(?:it's |it is )?not necessary to|without)\s+(?:\w+\s+){0,2}?(?:tap|tapping|click|clicking|press|pressing|hit|select)\b"
    r"[^.;!?]{0,24}?\bremember\b"
    r"|\b(?:don't|do not) worry\b|\bno worries\b|\bno problem\b|\bnothing else (?:is )?needed\b"
    r'|(?:不用|无需|不必|不需要|别再|用不着|没必要)再?点(?:击|一下)?了?[^。；;，,]{0,4}?记住了?|不用担心|别担心|没问题', re.I)
# After a claim, only a condition on that claim qualifies it ("... is saved once you tap Remember"); a later
# "will", "won't", "以后" or "不用" continues the claim and must not let it escape. An English condition after a comma
# qualifies the claim only when nothing follows it in the statement ("..., if you tap Remember."), not when it opens
# the next clause ("..., if you want to change it, tell me"). Chinese puts a condition before what it governs, so after
# a claim only the words up to the next comma count.
_CONDITION_AFTER_EN = re.compile(
    rf"\b(?:if|once|after|when|whenever|as soon as|provided|as long as)\s+(?:\w+\s+){{0,3}}?(?:{_ACTION_EN}|remember)\b", re.I)
_CONDITION_AFTER_ZH = re.compile(r'如果|一旦|要是|只要|后才|吗|么|是否')
_PREMISE_ZH = re.compile(r'前提是|条件是')
# A conjunction ends the claim's own words: "... is saved and parks will be suggested whenever you plan" is a claim.
_CLAIM_END_EN = re.compile(r"\b(?:and|so|then|which|that|because|while)\b|\bbut\b(?!\s+only\b)", re.I)
# A short tag after the last comma makes the whole sentence a question ("..., right?", "……，对吗？").
_TAG = re.compile(
    r"^(?:right|correct|ok(?:ay)?|yes|yeah|true|is it|isn't it|aren't they|hasn't it|haven't they|didn't i|don't you think|"
    r"wouldn't you say|am i right|no)\W*$"
    r'|^(?:你说)?(?:对吗|是吗|对吧|是吧|是不是|对不对|没错吧|好吗|行吗|可以吗)[？?。！!]*$', re.I)
_NEXT_CLAUSE = re.compile(r'[,，;；—]')
_EMPTY_LIST = re.compile(
    r"\b(?:your )?(?:saved )?(?:preferences?|memory|memories)(?: list)? (?:is|are) (?:currently )?empty\b"
    r'|(?:偏好|记忆)(?:列表)?(?:现在|目前)?(?:是空的|为空)', re.I)
# "the list is empty", "it's empty", "目前是空的": an empty claim only in a sentence about preferences or memory.
_EMPTY_LOOSE = re.compile(
    r"\b(?:the |your |that |this )?list (?:is|are) (?:currently |now |still )?empty\b|\bit(?:'s| is) (?:currently |now |still )?empty\b"
    r'|(?:现在|目前|还)?(?:是空的|为空)', re.I)
_ABOUT_MEMORY = re.compile(r'\b(?:preferences?|memory|memories)\b|偏好|记忆', re.I)
# A negative preference is still a positive assertion of storage. Remove its
# polarity words for topic matching, but compare their sign independently.
_NEGATIVE_PREFERENCE = re.compile(
    r"\b(?:(?:do not|don't|never|not) (?:really |much |particularly |too )?"
    r"(?:like|love|enjoy|want|prefer|eat|drink|visit|visiting|eating|drinking)"
    r"|not (?:a |really a |big )*fan of|not into|not interested in"
    r"|dislik(?:e|es|ing)|avoid(?:s|ing)?|hate[sd]?)\b"
    r'|不(?:太|怎么|是很|是特别|大)?(?:喜欢|爱|想吃|想喝|吃|喝)|讨厌|避免', re.I)
# In a saved item, a negative phrase covers the words after it until a contrast or a positive verb:
# "I love museums but don't like crowds" supports museums, and avoiding crowds, but not avoiding museums.
_POLARITY_TURN = re.compile(
    r'(?P<negative>' + _NEGATIVE_PREFERENCE.pattern + r')'
    r"|(?P<positive>\b(?:but|yet|however|though|although|whereas|while|likes|love|loves|enjoy|enjoys|prefer|prefers)\b"
    r"|(?<!places )(?<!things )(?<!spots )(?<!sites )(?<!ones )(?<!such )\blike\b"
    r'|但是|但|可是|不过|然而|而|喜欢|喜爱|爱)', re.I)


def _spans(text):
    """(statement start, clause start, clause end) for each non-empty clause, in the sentence's own offsets."""
    statement = 0
    position = 0
    for group in re.split(f'({_CLAUSE.pattern})', text, flags=re.I):
        if group is None:
            continue
        start = position
        position += len(group)
        if _CLAUSE.fullmatch(group):
            if _STATEMENT.fullmatch(group):
                statement = position
            continue
        offset = start
        for part in re.split(f'({_COMMA.pattern})', group, flags=re.I):
            if part is None:
                continue
            begin = offset
            offset += len(part)
            if part.strip() and not _COMMA.fullmatch(part):
                lead = len(part) - len(part.lstrip())
                yield statement, begin + lead, begin + len(part.rstrip())


def _claims(sentence):
    """Each stated target as (kind, what): kind is 'read', 'saved' or 'empty' (a claim that the whole list is empty)."""
    text = ' '.join(sentence.split()).replace('’', "'")
    if len(text) > _MAX_SENTENCE:
        return []
    spans = list(_spans(text))
    question = text.rstrip('"”」』）) ').endswith(('?', '？'))
    if question and spans and _TAG.match(text[spans[-1][1]:spans[-1][2]].strip()):
        return []   # a tag question ("..., right?") asks about everything before it
    about_memory = bool(_ABOUT_MEMORY.search(text))
    claims = []
    for number, (statement, start, end) in enumerate(spans):
        if question and number == len(spans) - 1:
            continue   # the question itself asserts nothing; a claim before it, joined by a comma, still does
        clause = text[start:end]
        lang = _clause_lang(clause)
        if lang in ('ja', 'ru', 'ko', 'fr', 'es'):
            if lang == 'ja':
                i18n_clause, i18n_patterns, i18n_open = clause, _JA, _OPEN_JA
            elif lang == 'ru':
                i18n_clause = clause.casefold().replace('ё', 'е')
                i18n_patterns, i18n_open = _RU, _OPEN_RU
            elif lang == 'ko':
                i18n_clause, i18n_patterns, i18n_open = clause, _KO, _OPEN_KO
            elif lang == 'fr':
                i18n_clause = _fold_latin_i18n(clause.casefold())
                i18n_patterns, i18n_open = _FR, _OPEN_FR
            else:
                i18n_clause = _fold_latin_i18n(clause.casefold())
                i18n_patterns, i18n_open = _ES, _OPEN_ES
            matched_specific = False
            for kind, pattern in i18n_patterns:
                for match in pattern.finditer(i18n_clause):
                    if i18n_open.search(i18n_clause):
                        continue
                    what = match.groupdict().get('what')
                    if kind == 'saved' and what is not None:
                        if lang == 'ja' and _TRIP_JA.search(i18n_clause):
                            continue
                        if lang == 'ko' and _TRIP_KO.search(i18n_clause):
                            continue
                    if kind == 'empty':
                        claims.append(('empty', None))
                        matched_specific = True
                    else:
                        if matched_specific:
                            continue
                        claims.append((kind, what or ''))
                        if (what or '').strip():
                            matched_specific = True
            continue
        chinese = lang == 'zh'
        patterns, qualifiers = (_ZH, _OPEN_ZH) if chinese else (_EN, _OPEN_EN)
        rest = _STATEMENT.split(text[start:], maxsplit=1)[0]

        def qualified_after(end):
            if chinese:
                return bool(_CONDITION_AFTER_ZH.search(_NEXT_CLAUSE.split(clause[end:], maxsplit=1)[0])
                            or _PREMISE_ZH.search(rest[end:]))
            own = _CLAIM_END_EN.split(rest[end:], maxsplit=1)[0]
            condition = _CONDITION_AFTER_EN.search(own)
            return condition is not None and not _NEXT_CLAUSE.search(rest[end + condition.end():])

        def stated(match):
            before = _REASSURANCE.sub(' ', text[statement:start] + clause[:match.start()])
            # Negation, future and question words count only up to the end of the claim itself.
            own = _REASSURANCE.sub(' ', clause[:match.end()])
            if qualifiers.search(_NEGATIVE_PREFERENCE.sub('', own)):
                return False
            return not (_CONDITION_BEFORE.search(before) or qualified_after(match.end()))

        empty = _EMPTY_LIST.search(clause) or (about_memory and _EMPTY_LOOSE.search(clause))
        if empty:
            if stated(empty):
                claims.append(('empty', None))
            continue
        for kind, pattern in patterns:
            for match in pattern.finditer(clause):
                if stated(match):
                    claims.append((kind, match['what']))
    return claims


def _extra_tokens(text):
    lowered = text.casefold().replace('ё', 'е')
    katakana = set(_KATAKANA.findall(lowered)) - _STOP_JA
    cyrillic = set()
    for word in _CYRILLIC_WORD.findall(lowered):
        if word in _STOP_RU:
            continue
        stemmed = _RU_SUFFIX.sub('', word)
        token = stemmed if len(stemmed) >= 3 else word
        if token not in _STOP_RU:
            cyrillic.add(token)
    hangul = set()
    for word in _HANGUL_WORD.findall(lowered):
        stemmed = _KO_PARTICLE.sub('', word)
        token = stemmed if len(stemmed) >= 2 else word
        if token not in _STOP_KO:
            hangul.add(token)
    return katakana | cyrillic | hangul


def _words(text):
    """Topic terms and explicit polarity. Keep Han verbs in short targets such as 不吃辣."""
    text = text.replace('’', "'")
    topics, negatives = _NEGATIVE_PREFERENCE.subn(' ', text)
    latin = {word.removesuffix('s') for word in _LATIN.findall(topics.lower()) if word not in _STOP_EN}
    han = {run[i:i + 2] for run in _HAN.findall(_LIKE_ZH.sub(' ', text)) for i in range(len(run) - 1)} - _STOP_ZH
    return latin, han, bool(negatives)


def _evidence(item):
    """(positive latin, positive han, negative latin, negative han) of one saved item, each word under its own sign."""
    item = item.replace('’', "'")
    pieces = {False: [], True: []}
    negative, begin = False, 0
    for turn in _POLARITY_TURN.finditer(item):
        pieces[negative].append(item[begin:turn.start()])
        negative, begin = turn['negative'] is not None, turn.start()
    pieces[negative].append(item[begin:])
    positive_latin, positive_han, _ = _words('\n'.join(pieces[False]))
    negative_latin, negative_han, _ = _words('\n'.join(pieces[True]))
    return positive_latin, positive_han, negative_latin, negative_han


def _topic(what):
    return _OWNER_ZH.sub('', what).removesuffix('的')


def _names_nothing(what):
    cleaned = _topic(what)
    latin, han, _ = _words(cleaned)
    return not latin and not han and not _extra_tokens(cleaned)


def _supported(what, evidence):
    if not evidence:
        return False
    cleaned = _topic(what)
    extra = _extra_tokens(cleaned)
    latin, han, negative = _words(_fold_latin_i18n(cleaned))
    latin -= (_STOP_FR | _STOP_ES)
    if not latin and not han and not extra:
        return True   # "your preference is saved": names nothing, and something is saved
    # A shared adjective, or words spread across unrelated items, cannot prove a claim.
    comparable = False
    for positive_latin, positive_han, negative_latin, negative_han in evidence:
        saved_latin, saved_han = (negative_latin, negative_han) if negative else (positive_latin, positive_han)
        if not extra and latin <= saved_latin and han <= saved_han:
            return True
        if (latin and (positive_latin or negative_latin)) or (han and (positive_han or negative_han)):
            comparable = True
    if extra:
        return False
    return not comparable  # preserve the existing cross-script abstention


def unproved(text, texts, *, known_empty=False):
    """Positions in `_SENTENCE_END.split(text)` of saved claims that none of `texts` (this RUN's saved items) supports."""
    evidence = [_evidence(item) for item in texts or ()]
    folded_latin_evidence = [_words(_fold_latin_i18n(item))[0] for item in texts or ()]
    extra_evidence = [_extra_tokens(item) for item in texts or ()]
    found = []
    for index, sentence in enumerate(_SENTENCE_END.split(text)):
        lang = _clause_lang(sentence)
        for kind, target in _claims(sentence):
            if kind == 'empty':
                supported = known_empty
            elif known_empty and kind == 'read' and _names_nothing(target):
                supported = True   # "I checked your saved preferences" when the list really is empty
            elif lang in ('ja', 'ru', 'ko', 'fr', 'es'):
                cleaned = _topic(target)
                target_extra = _extra_tokens(cleaned)
                latin, han, _ = _words(_fold_latin_i18n(cleaned))
                latin -= (_STOP_FR | _STOP_ES)
                if not latin and not han and not target_extra:
                    supported = bool(evidence)
                elif not texts:
                    supported = False
                else:
                    supported = any(
                        target_extra <= saved_extra and latin <= saved_lat and han <= saved_han
                        for saved_extra, saved_lat, (_, saved_han, _, _) in zip(extra_evidence, folded_latin_evidence, evidence)
                    )
            else:
                supported = _supported(target, evidence)
            if not supported:
                found.append(index)
                break
        if len(found) == _MAX:
            break
    return found


def unproved_effect(text, status, texts):
    """Record unsupported claims using only this answer's evidence. Never infer an empty account from denial."""
    from .lio_plan_memory import guard_enabled, status_enabled
    if not enabled():
        return None
    # A missing status can mean either unreadable consent or a disabled guard.
    if (status not in ('saved', 'empty') or texts is None) and not (status_enabled() and guard_enabled()):
        return None
    found = unproved(text, texts if status == 'saved' else None, known_empty=status == 'empty')
    return EFFECT + ','.join(map(str, found)) if found else None


def saved_texts(messages):
    """The texts of the saved items in the messages an answer is given; None when they cannot be read."""
    import json
    from .lio_plan_memory import given_payload
    payload = given_payload(messages)
    if payload is None:
        return ()
    try:
        return tuple(item['text'] for item in json.loads(payload)['items'])
    except (ValueError, KeyError, TypeError, RecursionError):
        return None


_QUOTED = re.compile(r'“[^“”]*”|「[^「」]*」|『[^『』]*』|"[^"]*"')
_ECHO = re.compile(r'\b(?:quote|repeat|echo)\b|复述|照读|原样重复', re.I)
_TRANSLATION = re.compile(r'\btranslate\b|翻译|翻成|译成', re.I)


def without_unproved(text, effect, chinese, *, question=None):
    """`text` with the sentences `effect` names replaced, once, by the fixed "in this chat" sentence. A malformed effect
    changes nothing."""
    from .lio_context import FOLLOW_THIS_TURN, _hides_internal
    # A replacement must not hide a token that would have blocked the original answer.
    if _hides_internal(text):
        return text
    body = effect[len(EFFECT):]
    if not re.fullmatch(r'\d{1,6}(?:,\d{1,6}){0,%d}' % (_MAX - 1), body, re.ASCII):
        return text
    named = {int(n) for n in body.split(',')}
    # A quotation can span sentence boundaries. Keep the original offsets when hiding it for classification.
    visible = _QUOTED.sub(lambda match: '#' * len(match[0]), text)
    echo = question.casefold() if question and _ECHO.search(question) else ''
    source = ''
    if question and _TRANSLATION.search(question):
        quoted = _QUOTED.search(question)
        source = quoted[0][1:-1] if quoted else re.split('[:：]', question, maxsplit=1)[-1]
    translating = bool(source and _claims(source)) and len(_SENTENCE_END.split(text.rstrip('。！？!?'))) == 1
    kept, replaced, start = [], False, 0
    for index, part in enumerate(_SENTENCE_END.split(text)):
        end = start + len(part)
        statement = visible[start:end]
        start = end
        if (index not in named or (statement != part and not _claims(statement))
                or (echo and part.strip().rstrip('。.！!').casefold() in echo)
                or (translating and bool(_HAN.search(source)) != bool(_HAN.search(part)))):
            kept.append(part)
        elif not replaced:
            lead = part[:len(part) - len(part.lstrip())]
            tail = part[len(part.rstrip()):]
            kept.append(lead + FOLLOW_THIS_TURN[0 if chinese else 1] + tail)
            replaced = True
    return ''.join(kept)
