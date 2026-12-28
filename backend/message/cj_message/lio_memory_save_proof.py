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
    maintenant deja aussi bien preference preferences memoire memoires souvenir liste vide aime aiment adore prefere
    aux pas plus jamais deteste evite'''.split())
_STOP_ES = frozenset('''tus sus esto eso esta este para con sin por las los una estan sido ahora tambien
    preferencia preferencias memoria memorias recuerdo lista vacia gusta gustan prefiero del al odio detesto evito'''.split())
_STOP_DE = frozenset('''ihr ihre ihren ihrem dein deine deinen deinem dies diese dieser das der die den dem ein eine einen
    fur fuer mit ohne auf aus bei von und oder ist sind war waren wurde wurden jetzt schon bereits auch gut
    vorliebe vorlieben praferenz praferenzen praeferenz praeferenzen erinnerung erinnerungen merkzettel liste leer
    mag mogen moegen mochte moechte mochten moechten liebe bevorzuge nicht kein keine niemals meide'''.split())
_STOP_JA = frozenset('メモリ メモリー リスト プリファレンス'.split())
_TRIP_JA = re.compile(r'旅行|行程|日程|旅程|プラン|予定|スケジュール|[0-9０-９一二三四五六七八九十]+日目')
_TRIP_KO = re.compile(r'여행|일정|계획|스케줄|[0-9]+일\s*차|첫째\s*날|둘째\s*날|셋째\s*날')
_MEM_JA = re.compile(r'好み|嗜好|メモリ|メモリー|記憶|メモ')
_MEM_KO = re.compile(r'선호(?:도)?|취향|기억|메모')

# Require a French-only signal (avoid matching English "preference").
_FR_CUE = re.compile(
    r"(?<![a-z])(?:memoires?|memorisee?s?|enregistree?s?|sauvegardee?s?|"
    r"c[' ]est\s+(?:bien\s+|deja\s+|maintenant\s+)?(?:memorise|enregistre|sauvegarde|note|mis\s+a\s+jour)|"
    r"j[' ]ai\s+(?:bien\s+|deja\s+|juste\s+)?(?:enregistr|sauvegard|memoris|not|ajout|mis\s+a\s+jour|lu|trouv|consult|verifi)|"
    r"je\s+vois\s+(?:votre|vos)|(?:votre|vos)\s+[^.,;:!?\n]{0,36}(?:preferences?|memoires?)|"
    r"liste\s+de\s+preferences|dans\s+(?:vos\s+preferences|votre\s+memoire))(?![a-z])", re.I)
_ES_CUE = re.compile(
    r"(?<![a-z])(?:preferencias?|guardad[oa]s?|registrad[oa]s?|recordad[oa]s?|memorizad[oa]s?|memorice|anadid[oa]s?|agregad[oa]s?|actualizad[oa]s?|"
    r"se\s+(?:(?:ya\s+)?(?:guardo|registro|actualizo|memorizo)|(?:ha|han)\s+(?:guardado|registrado|actualizado|memorizado))|"
    r"he\s+(?:ya\s+)?(?:guardado|registrado|recordado|memorizado|anotado|anadido|agregado|actualizado|leido|encontrado|consultado|revisado)|"
    r"veo\s+(?:tu|tus)|(?:tu|tus|su|sus)\s+[^.,;:!?\n]{0,36}(?:preferencias?|memorias?)|vacia)(?![a-z])|[¿]", re.I)
_DE_CUE = re.compile(
    r"(?<![a-z])(?:vorlieben?|prae?ferenz(?:en)?|gespeichert\w*|gemerkt|notiert\w*|hinzugefue?gt|aktualisiert\w*|"
    r"ich\s+habe\s+(?:das\s+|es\s+|mir\s+)?(?:schon\s+|bereits\s+|gerade\s+)?(?:gespeichert|gemerkt|notiert|hinzugefue?gt|aktualisiert|gelesen|gefunden|geprue?ft)|"
    r"(?:ist|sind|wurde|wurden)\s+(?:jetzt\s+|nun\s+|schon\s+|bereits\s+)?(?:gespeichert|gemerkt|notiert|hinzugefue?gt|aktualisiert)|"
    r"(?:dein\w*|ihr\w*)\s+[^.,;:!?\n]{0,36}(?:vorlieben?|prae?ferenz(?:en)?|erinnerungen?)|"
    r"in\s+(?:deinen|ihren)\s+(?:vorlieben|prae?ferenzen|erinnerungen)|ist\s+(?:derzeit\s+|aktuell\s+)?leer)(?![a-z])", re.I)

_JA = (
    ('empty', re.compile(r'(?:好み|嗜好|メモリ|メモリー|記憶)(?:リスト)?は(?:現在|今のところ)?空(?:です|になっています)')),
    ('read', re.compile(r'(?:保存された|記憶されている|あなたの)(?P<what>[^。！？、，,\n]{0,20}?)(?:の)?(?:好み|嗜好|メモリ|メモリー|記憶)(?:を)?(?:確認|読み込|取得|参照)(?:しました|いたしました|できます|できました)')),
    ('saved', re.compile(r'(?:あなたの)?(?P<what>[^。！？、，,\n]{0,20}?)(?:の)?(?:好み|嗜好|メモリ|メモリー|記憶)(?:は|を|も|に|へ)(?:すでに|もう|ただいま)?(?:保存|記録|登録|追加|更新)(?:しました|いたしました|しておきました|されました|済みです|されています|してあります|完了しました|した(?:よ|ね)?)')),
    ('saved', re.compile(r'(?:あなたの)?(?P<what>[^。！？、，,\n]{0,20}?)(?:を|は|も)(?:すでに|もう)?(?:覚えておきました|覚えました|覚えた(?:よ|ね)?|覚えておいた(?:よ|ね)?|記憶しました|記憶した(?:よ|ね)?|記憶しておきました|メモしました|メモした(?:よ|ね)?|メモしておきました|記録しました|記録した(?:よ|ね)?)')),
    ('saved', re.compile(r'(?P<what>[^。！？、，,\n]{0,20}?)(?:保存しました|保存した(?:よ|ね)?|保存しておきました|保存されました|保存済みです|更新しました|更新した(?:よ|ね)?|覚えておきました|覚えました|覚えた(?:よ|ね)?|記憶しました|記憶しておきました)')),
)
_RU = (
    ('empty', re.compile(r'(?:список\s+)?(?:ваш\w*\s+)?(?:предпочтени\w*|памят\w*)\s+(?:сейчас\s+)?пуст\w*', re.I)),
    ('read', re.compile(r'(?:я\s+)?(?:вижу|прочитал[аи]?|нашел|нашла|нашли|проверил[аи]?)\s+(?:ваш[иеу]?\s+)?(?:сохраненн\w*\s+)?предпочтени\w*\s+(?:к|для|насчет|о)\s+(?P<what>[^.,;:!?\n]{1,48})', re.I)),
    ('read', re.compile(r'(?:я\s+)?(?:вижу|прочитал[аи]?|нашел|нашла|нашли|проверил[аи]?)\s+(?:ваш[иеу]?\s+)?(?:сохраненн\w*\s+)?(?P<what>[^.,;:!?\n]{0,48}?)(?:предпочтени\w*|памят\w*)', re.I)),
    ('saved', re.compile(r'(?:я\s+)?(?:уже\s+|только\s+что\s+)?(?:сохранил[аи]?|запомнил[аи]?|записал[аи]?|добавил[аи]?|обновил[аи]?)\s+(?:ваш[уие]?\s+|эт[оу]\s+)?(?:предпочтени\w*|заметк\w*)\s+(?:к|для|насчет|о)\s+(?P<what>[^.,;:!?\n]{1,48})', re.I)),
    ('saved', re.compile(r'(?:я\s+)?(?:уже\s+|только\s+что\s+)?(?:сохранил[аи]?|запомнил[аи]?|записал[аи]?|добавил[аи]?|обновил[аи]?)\s+(?:ваш[уие]?\s+|эт[оу]\s+)?(?:предпочтени\w*|заметк\w*)\s+(?!(?:в|на|к|для|насчет|о|и|или|но|а|что|если|после|когда)(?![а-я]))(?P<what>[^.,;:!?\n]{1,48})', re.I)),
    ('saved', re.compile(r'(?:я\s+)?(?:уже\s+|только\s+что\s+)?(?:сохранил[аи]?|запомнил[аи]?|записал[аи]?|добавил[аи]?|обновил[аи]?)\s+(?:ваш[уие]?\s+|эт[оу]\s+)?(?P<what>[^.,;:!?\n]{0,48}?)(?:предпочтени\w*|памят\w*|заметк\w*)', re.I)),
    ('saved', re.compile(r'(?:ваш[аеиу]?\s+)?(?P<what>[^.,;:!?\n]{0,48}?)(?:предпочтени\w*|памят\w*)\s+(?:теперь\s+|уже\s+)?(?:сохранен[оаы]?|записан[оаы]?|добавлен[оаы]?|обновлен[оаы]?|в\s+памяти)', re.I)),
    ('saved', re.compile(r'^(?P<what>[^.,;:!?\n]{0,48}?)\s+(?:уже\s+|теперь\s+)?(?:сохранен[оаы]?|добавлен[оаы]?|записан[оаы]?|обновлен[оаы]?)\s+в\s+(?:ваш[уи]?\s+)?(?:памят\w*|предпочтени\w*)', re.I)),
    ('saved', re.compile(r'(?:я\s+)?(?:уже\s+|только\s+что\s+)?(?:запомнил[аи]?|сохранил[аи]?|обновил[аи]?)\s+(?P<what>это)(?![а-я])', re.I)),
    ('saved', re.compile(r'^(?:уже\s+|теперь\s+)?(?:сохранено|записано|добавлено|обновлено|запомнено)(?![а-я])|(?:я\s+)?(?:уже\s+|все\s+)?(?:запомнил[аи]?|сохранил[аи]?|обновил[аи]?)(?![а-я])', re.I)),
)
_KO = (
    ('empty', re.compile(r'(?:선호(?:도)?|기억)\s*(?:목록이|리스트가)?\s*(?:현재\s*)?비어\s*있')),
    ('read', re.compile(r'(?:저장된\s*)?(?P<what>[^.,;:!?\n]{0,30}?)\s*(?:선호(?:도)?|취향|기억)(?:를|을)?\s*(?:확인|불러왔|읽었|찾았)')),
    ('saved', re.compile(r'(?:(?:당신의|회원님의)\s*)?(?P<what>[^.,;:!?\n]{0,30}?)\s*(?:선호(?:도)?|취향|기억|메모)(?:를|을|가|이|은|는|에)?\s*(?:이미|방금|이제)?\s*(?:저장|기록|기억|추가|업데이트)(?:했|하였|됐|되었|해\s*두었|해\s*뒀|해\s*놓았|해\s*놨)')),
    ('saved', re.compile(r'(?P<what>[^.,;:!?\n]{0,30}?)(?:기억해\s*(?:두었|뒀|놓았|놨|했)|기억(?:했|하였|됐|되었)|저장해\s*(?:두었|뒀|놓았|놨|했)|저장(?:했|하였|됐|되었)|기록(?:했|하였|됐|되었)|업데이트(?:했|하였|됐|되었))')),
)
_FR = (
    ('empty', re.compile(r"(?<![a-z])(?:votre\s+)?(?:liste\s+de\s+)?(?:preferences|memoire)\s+est\s+(?:actuellement\s+)?vide(?![a-z])", re.I)),
    ('read', re.compile(r"(?<![a-z])(?:je\s+vois|j[' ]ai\s+(?:lu|trouve|consulte|verifie))\s+(?:votre|vos)\s+(?:preferences?|memoires?)\s+(?:pour|de)\s+(?P<what>[^.,;:!?\n]{1,48})", re.I)),
    ('read', re.compile(r"(?<![a-z])(?:je\s+vois|j[' ]ai\s+(?:lu|trouve|consulte|verifie))\s+(?:votre|vos)\s+(?P<what>[^.,;:!?\n]{0,48}?)(?:preferences?|memoires?)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])j[' ]ai\s+(?:bien\s+|deja\s+|juste\s+)?(?:enregistre|sauvegarde|memorise|note|ajoute|mis\s+a\s+jour)\s+(?:votre|vos)\s+(?:preferences?|memoires?)\s+(?:pour|de)\s+(?P<what>[^.,;:!?\n]{1,48})", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:votre|vos)\s+(?:preferences?|memoires?)\s+(?:pour|de)\s+(?P<what>[^.,;:!?\n]{1,48}?)\s+(?:est|sont|a\s+ete|ont\s+ete)\s+(?:desormais\s+|maintenant\s+|deja\s+|bien\s+)?(?:enregistree?s?|sauvegardee?s?|memorisee?s?|notee?s?|ajoutee?s?|mise?s?\s+a\s+jour)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])j[' ]ai\s+(?:bien\s+|deja\s+|juste\s+)?(?:enregistre|sauvegarde|memorise|note|ajoute|mis\s+a\s+jour)\s+(?:votre\s+|vos\s+|cela|ca|le|la|les|cette\s+|ces\s+)?(?P<what>[^.,;:!?\n]{0,48}?)(?:preferences?|memoires?|souvenirs?|dans\s+vos\s+preferences|dans\s+votre\s+memoire)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:votre|vos)\s+(?P<what>[^.,;:!?\n]{0,48}?)\s*(?:preferences?|memoires?)\s+(?:est|sont|a\s+ete|ont\s+ete)\s+(?:desormais\s+|maintenant\s+|deja\s+|bien\s+)?(?:enregistree?s?|sauvegardee?s?|memorisee?s?|notee?s?|ajoutee?s?|mise?s?\s+a\s+jour)(?![a-z])", re.I)),
    ('saved', re.compile(r"^(?P<what>[^.,;:!?\n]{0,48}?)\s+(?:est|sont|a\s+ete|ont\s+ete)\s+(?:maintenant\s+|deja\s+)?(?:enregistree?s?|sauvegardee?s?|ajoutee?s?|mise?s?\s+a\s+jour)\s+(?:dans|a)\s+(?:vos|votre|la)\s+(?:preferences|memoire)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:j[' ]ai\s+(?:bien\s+|deja\s+|juste\s+)?(?:memorise|enregistre|sauvegarde|mis\s+a\s+jour)\s+(?P<what>cela|ca)|c[' ]est\s+(?:bien\s+|deja\s+|maintenant\s+)?(?:memorise|enregistre|sauvegarde|note|mis\s+a\s+jour))(?![a-z])", re.I)),
)
_ES = (
    ('empty', re.compile(r"(?<![a-z])(?:tu\s+)?(?:lista\s+de\s+)?(?:preferencias|memoria)\s+esta\s+(?:actualmente\s+)?vacia(?![a-z])", re.I)),
    ('read', re.compile(r"(?<![a-z])(?:veo|he\s+(?:leido|encontrado|consultado|revisado))\s+(?:tu|tus)\s+(?:preferencias?|memorias?)\s+(?:por|de|para)\s+(?P<what>[^.,;:!?\n]{1,48})", re.I)),
    ('read', re.compile(r"(?<![a-z])(?:veo|he\s+(?:leido|encontrado|consultado|revisado))\s+(?:tu|tus)\s+(?P<what>[^.,;:!?\n]{0,48}?)(?:preferencias?|memorias?)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:he\s+(?:ya\s+)?(?:guardado|registrado|recordado|memorizado|anotado|anadido|agregado|actualizado)|ya\s+se\s+(?:guardo|registro|actualizo|memorizo)|se\s+(?:guardo|registro|actualizo|memorizo)|se\s+(?:ha|han)\s+(?:guardado|registrado|actualizado|memorizado))\s+(?:tu|tus|su|sus)\s+(?:preferencias?|memorias?)\s+(?:por|de|para)\s+(?P<what>[^.,;:!?\n]{1,48})", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:tu|tus|su|sus)\s+(?:preferencias?|memorias?)\s+(?:por|de|para)\s+(?P<what>[^.,;:!?\n]{1,48}?)\s+(?:estan?|ha(?:n)?\s+sido|fue(?:ron)?)\s+(?:ahora\s+|ya\s+)?(?:guardad[oa]s?|registrad[oa]s?|recordad[oa]s?|memorizad[oa]s?|anadid[oa]s?|agregad[oa]s?|actualizad[oa]s?)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:he\s+(?:ya\s+)?(?:guardado|registrado|recordado|memorizado|anotado|anadido|agregado|actualizado)|se\s+(?:(?:ya\s+)?(?:guardo|registro|actualizo|memorizo)|(?:ha|han)\s+(?:guardado|registrado|actualizado|memorizado)))\s+(?:tu\s+|tus\s+|su\s+|sus\s+|eso|esto|lo\s+)?(?P<what>[^.,;:!?\n]{0,48}?)(?:preferencias?|memorias?|recuerdos?|en\s+tus\s+preferencias|en\s+tu\s+memoria)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:tu|tus|su|sus)\s+(?P<what>[^.,;:!?\n]{0,48}?)\s*(?:preferencias?|memorias?)\s+(?:estan?|ha(?:n)?\s+sido|fue(?:ron)?)\s+(?:ahora\s+|ya\s+)?(?:guardad[oa]s?|registrad[oa]s?|recordad[oa]s?|memorizad[oa]s?|anadid[oa]s?|agregad[oa]s?|actualizad[oa]s?)(?![a-z])", re.I)),
    ('saved', re.compile(r"^(?P<what>[^.,;:!?\n]{0,48}?)\s+(?:estan?|ha(?:n)?\s+sido)\s+(?:ahora\s+|ya\s+)?(?:guardad[oa]s?|anadid[oa]s?|agregad[oa]s?|actualizad[oa]s?)\s+en\s+(?:tus|tu)\s+(?:preferencias|memoria)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:he\s+(?:ya\s+)?(?:guardado|recordado|memorizado|registrado|actualizado)\s+(?P<what>eso|esto)|(?:lo\s+|la\s+)?memorice)(?![a-z])", re.I)),
)
_DE = (
    ('empty', re.compile(r"(?<![a-z])(?:deine|ihre)?\s*(?:liste\s+der\s+)?(?:vorlieben|prae?ferenzen|erinnerungen)\s+(?:ist|sind)\s+(?:derzeit\s+|aktuell\s+)?leer(?![a-z])", re.I)),
    ('read', re.compile(r"(?<![a-z])(?:ich\s+sehe|ich\s+habe\s+(?:gelesen|gefunden|geprue?ft|geladen))\s+(?:dein\w*|ihr\w*)\s+(?:gespeichert\w*\s+)?(?:vorlieben?|prae?ferenz(?:en)?)\s+(?:fue?r|zu)\s+(?P<what>[^.,;:!?\n]{1,48})", re.I)),
    ('read', re.compile(r"(?<![a-z])ich\s+habe\s+(?:dein\w*|ihr\w*)\s+(?:gespeichert\w*\s+)?(?:vorlieben?|prae?ferenz(?:en)?)\s+(?:fue?r|zu)\s+(?P<what>[^.,;:!?\n]{1,48}?)\s+(?:gelesen|gefunden|geprue?ft|geladen)(?![a-z])", re.I)),
    ('read', re.compile(r"(?<![a-z])(?:ich\s+sehe|ich\s+habe\s+(?:gelesen|gefunden|geprue?ft|geladen))\s+(?:dein\w*|ihr\w*)\s+(?:gespeichert\w*\s+)?(?P<what>[^.,;:!?\n]{0,48}?)(?:vorlieben?|prae?ferenz(?:en)?|erinnerungen?)(?![a-z])", re.I)),
    ('read', re.compile(r"(?<![a-z])ich\s+habe\s+(?:dein\w*|ihr\w*)\s+(?:gespeichert\w*\s+)?(?P<what>[^.,;:!?\n]{0,48}?)(?:vorlieben?|prae?ferenz(?:en)?|erinnerungen?)\s+(?:gelesen|gefunden|geprue?ft|geladen)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])ich\s+habe\s+(?:mir\s+)?(?:dein\w*|ihr\w*)\s+(?:vorlieben?|prae?ferenz(?:en)?)\s+(?:fue?r|zu)\s+(?P<what>[^.,;:!?\n]{1,48}?)\s+(?:schon\s+|bereits\s+|gerade\s+|jetzt\s+)?(?:gespeichert|gemerkt|notiert|hinzugefue?gt|aktualisiert)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:dein\w*|ihr\w*)\s+(?:vorlieben?|prae?ferenz(?:en)?)\s+(?:fue?r|zu)\s+(?P<what>[^.,;:!?\n]{1,48}?)\s+(?:ist|sind|wurde|wurden)\s+(?:jetzt\s+|nun\s+|schon\s+|bereits\s+)?(?:gespeichert|gemerkt|notiert|hinzugefue?gt|aktualisiert)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])ich\s+habe\s+(?:mir\s+)?(?:dein\w*\s+|ihr\w*\s+|das\s+|es\s+)?(?P<what>[^.,;:!?\n]{0,48}?)(?:vorlieben?|prae?ferenz(?:en)?|erinnerungen?|in\s+(?:deinen|ihren)\s+(?:vorlieben|prae?ferenzen|erinnerungen))[^.,;:!?\n]{0,24}?(?:gespeichert|gemerkt|notiert|hinzugefue?gt|aktualisiert)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:dein\w*|ihr\w*)\s+(?P<what>[^.,;:!?\n]{0,48}?)\s*(?:vorlieben?|prae?ferenz(?:en)?|erinnerungen?)\s+(?:ist|sind|wurde|wurden)\s+(?:jetzt\s+|nun\s+|schon\s+|bereits\s+)?(?:gespeichert|gemerkt|notiert|hinzugefue?gt|aktualisiert)(?![a-z])", re.I)),
    ('saved', re.compile(r"^(?P<what>[^.,;:!?\n]{0,48}?)\s+(?:ist|sind|wurde|wurden)\s+(?:jetzt\s+|nun\s+|schon\s+|bereits\s+)?in\s+(?:deinen|ihren)\s+(?:vorlieben|prae?ferenzen|erinnerungen)\s+(?:gespeichert|hinzugefue?gt|notiert|aktualisiert)(?![a-z])", re.I)),
    ('saved', re.compile(r"(?<![a-z])(?:ich\s+habe\s+(?:mir\s+)?(?P<what>das|es)\s+(?:schon\s+|bereits\s+|gerade\s+|jetzt\s+)?(?:gespeichert|gemerkt|notiert|aktualisiert)|(?:das|es)\s+(?:ist|wurde)\s+(?:jetzt\s+|nun\s+|schon\s+|bereits\s+)?(?:gespeichert|gemerkt|notiert|aktualisiert))(?![a-z])", re.I)),
)
_I18N_OPEN_PARTS = {
    'ja': (
        re.compile(r'ません|ていない|ていません|なかった|せずに|ないで|できない|できません|ではない|じゃありません'),
        re.compile(r'もし|たら|れば|場合|あとで|後に|タップ|押せ|押す|押して|確認すれば'),
        re.compile(r'^(?:\s*(?:か|でしょうか|かな|かどうか|たら|れば|場合|なら|とき|後|確認すれば))|[？?]\s*$'),
    ),
    'ru': (
        re.compile(r'(?<![а-я])(?:не|нет|ничего|никогда|нельзя)(?![а-я])', re.I),
        re.compile(r'(?<![а-я])(?:если|после|когда|пока|только\s+после|нажм\w*|подтверд\w*|будет|будут)(?![а-я])', re.I),
        re.compile(r'^\s*(?:ли|если|после\s+того|только\s+после|когда\s+нажм\w*|при\s+подтвержд\w*)(?![а-я])|\?\s*$', re.I),
    ),
    'ko': (
        re.compile(r'않|못\s*|아니|없|안\s*(?:저장|기억|기록|삭제|변경|업데이트)'),
        re.compile(r'만약|하면|누르|누른|눌러|확인하면|후에|될\s*거|할\s*거|예정'),
        re.compile(r'^\s*(?:인지|나요|까요|는지|려면|하면|후에|확인하면)|[?？]\s*$'),
    ),
    'fr': (
        re.compile(r"(?<![a-z])(?:pas|ne|n[' ]|jamais|rien|aucun\w*|peut|pouvez|sera|seront|serait|seraient)(?![a-z])", re.I),
        re.compile(r"(?<![a-z])(?:si|apres|quand|lorsque|une\s+fois|avant|jusqu|appuy\w*|cliqu\w*|confirm\w*|sera|seront|serait)(?![a-z])", re.I),
        re.compile(r"^\s*(?:si\s+(?:vous|tu|on|nous|c[' ])|apres\s+(?:avoir|que|validation|confirmation)|une\s+fois|quand\s+(?:vous|tu|on)|lorsque|avant|jusqu)|\?\s*$", re.I),
    ),
    'es': (
        re.compile(r"(?<![a-z])(?:no|nunca|nada|ningun\w*|puede[sn]?|podr[ai]\w*|estara|sera|seran)(?![a-z])|¿", re.I),
        re.compile(r"(?<![a-z])(?:si|despues|cuando|una\s+vez|antes|hasta|toca\w*|pulsa\w*|confirm\w*|estara|sera)(?![a-z])", re.I),
        re.compile(r"^\s*(?:si\s+(?:toca\w*|pulsa\w*|confirm\w*|lo\s+confirm\w*|tu|usted|quieres|necesitas)|despues\s+de|una\s+vez|cuando\s+(?:toca|pulsa|confirm))|[¿?]\s*$", re.I),
    ),
    'de': (
        re.compile(r"(?<![a-z])(?:nicht|kein\w*|nie|niemals|nichts|kann\w*|koe?nn\w*|wird|werden|wuerde\w*)(?![a-z])", re.I),
        re.compile(r"(?<![a-z])(?:wenn|falls|sobald|nachdem|bevor|bis|tipp\w*|klick\w*|bestae?tig\w*|wird|werden)(?![a-z])", re.I),
        re.compile(r"^\s*(?:wenn\s+(?:du|sie|wir)|sobald|nachdem|falls|bevor|bis)|\?\s*$", re.I),
    ),
}
_I18N_SUBCLAUSE_SPLIT = {
    'ja': re.compile(r'[、,，;；—]'),
    'ko': re.compile(r'[,，;；—]|(?:\s+(?:그리고|하지만|그런데|그래도|필요하면|혹시|만약)\s+)'),
    'ru': re.compile(r'[,;—]|(?<![а-я])(?:и|но|а)\s+(?=(?:я|мы|вы|он|она|они|не|нет|если|можно|можете|при|после|когда)(?![а-я]))', re.I),
    'fr': re.compile(r"[,;—]|(?<![a-z])(?:et|mais|ou)\s+(?=(?:vous|on|nous|je|tu|il|elle|ils|elles|ne|n[' ]|pas|si|c[' ]est|ce\s+n|pour)(?![a-z]))", re.I),
    'es': re.compile(r'[,;—]|(?<![a-z])(?:y|pero|o)\s+(?=(?:tu|usted|nosotros|yo|el|ella|no|nunca|si|puedes|puede|ya\s+puedes|para|es)(?![a-z]))', re.I),
    'de': re.compile(r'[,;—]|(?<![a-z])(?:und|aber|oder)\s+(?=(?:du|sie|wir|ich|es|nicht|kein\w*|wenn|falls|kann\w*|fue?r)(?![a-z]))', re.I),
}
_NEG_PREF_I18N_PREFIX = re.compile(
    r"(?P<negative>"
    r"(?<![a-z])(?:n[' ](?:aime|adore|apprecie|veux|mange|bois)\w*\s+(?:pas|jamais|plus)|"
    r"ne\s+(?:pas|jamais|plus)\s+(?:manger|boire|aller|aimer|visiter)|"
    r"ne\s+(?:mange|bois|veux|prefere|aime)\w*\s+(?:pas|jamais|plus)|deteste\w*|evit(?:e\w*|er|ons|ez)|pas\s+fan\s+de|"
    r"no\s+(?:comer|beber|ir|visitar)|"
    r"no\s+(?:me\s+)?(?:gusta\w*|encanta\w*|interesa\w*|prefiero|quiero|como|bebo|tomo)|odio|detesto|evit(?:o|ar|a[sn]?|amos|ando)|"
    r"(?:mag|esse|trinke|will|moe?chte)\s+(?:kein\w*|nicht\s+gern\w*)|meide\w*|vermeide\w*|hasse\w*|ohne\s+)(?![a-z])|"
    r"(?<![а-я])(?:не\s+(?:люблю|любить|нрав\w*|хочу|ем|есть|пью|пить|посещать|ходить|ездить|предпочитаю)|избег(?:ать|аю|ает|аем|ают|ая)|ненавижу|без(?!\s+проблем(?![а-я])))(?![а-я])"
    r")|(?P<positive>"
    r"(?<![a-z])(?:mais|cependant|toutefois|pero|aunque|j[' ]aime|j[' ]adore|je\s+prefere|me\s+gusta\w*|me\s+encanta\w*|prefiero|aber|jedoch|ich\s+(?:mag|liebe|bevorzuge))(?![a-z])|"
    r"(?<![а-я])(?:но|однако|мне\s+нрав\w*|люблю|предпочитаю)(?![а-я])"
    r")", re.I)
_NEG_PREF_I18N_SUFFIX = re.compile(
    r'嫌い|苦手|好きでは(?:ない|ありません)|好きじゃ(?:ない|ありません)|'
    r'食べ(?:ない|ません|られない|られません|れない|れません)|飲(?:まない|みません|めない|めません)|避け|'
    r'싫어|피하|피해|안\s*(?:좋아|먹|마시)|좋아하지\s*않|못\s*먹|못\s*마시')
_CF_RE = re.compile(r'[\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]')
_NEEDS_FOLD_RE = re.compile(r'[\u00c0-\u024f\u1e00-\u1eff\u0300-\u036fœæ]')


def _fold_latin_i18n(text):
    if _CF_RE.search(text) is not None:
        text = ''.join(ch for ch in text if unicodedata.category(ch) != 'Cf' and ch not in ('\u180e', '\u034f'))
    text = unicodedata.normalize('NFKC', text)
    if 'würde' in text or 'Würde' in text:
        text = text.replace('würde', 'wuerde').replace('Würde', 'Wuerde')
    if _NEEDS_FOLD_RE.search(text) is None:
        return text
    out = []
    in_latin = False
    for ch in text:
        code = ord(ch)
        if (0x0041 <= code <= 0x005a) or (0x0061 <= code <= 0x007a):
            out.append(ch)
            in_latin = True
        elif 0x00c0 <= code < 0x0250 or 0x1e00 <= code <= 0x1eff:
            for part in unicodedata.normalize('NFD', ch):
                if unicodedata.category(part) != 'Mn':
                    out.append(part)
            in_latin = True
        elif in_latin and unicodedata.category(ch) == 'Mn':
            continue
        else:
            out.append(ch)
            in_latin = False
    return ''.join(out).replace('œ', 'oe').replace('æ', 'ae')


def _clause_lang(clause):
    """Detect clause script/language, checking Japanese kana, Cyrillic, and Hangul BEFORE Han."""
    if not clause.isascii():
        clause = unicodedata.normalize('NFKC', clause)
    if _KANA.search(clause):
        return 'ja'
    if _CYRILLIC.search(clause):
        return 'ru'
    if _HANGUL.search(clause):
        return 'ko'
    if _HAN.search(clause):
        return 'zh'
    folded = _fold_latin_i18n(clause.casefold().replace('’', "'"))
    if _FR_CUE.search(folded):
        return 'fr'
    if _ES_CUE.search(folded):
        return 'es'
    if _DE_CUE.search(folded):
        return 'de'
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
        clause = text[start:end]
        lang = _clause_lang(clause)
        if question and number == len(spans) - 1 and lang not in ('ja', 'ru', 'ko', 'fr', 'es', 'de'):
            continue   # the question itself asserts nothing; a claim before it, joined by a comma, still does
        if lang in ('ja', 'ru', 'ko', 'fr', 'es', 'de'):
            if lang == 'ja':
                i18n_clause, i18n_patterns = unicodedata.normalize('NFKC', clause), _JA
                trip_pat, mem_pat = _TRIP_JA, _MEM_JA
            elif lang == 'ru':
                i18n_clause, i18n_patterns = unicodedata.normalize('NFKC', clause).casefold().replace('ё', 'е'), _RU
                trip_pat, mem_pat = None, None
            elif lang == 'ko':
                i18n_clause, i18n_patterns = unicodedata.normalize('NFKC', clause), _KO
                trip_pat, mem_pat = _TRIP_KO, _MEM_KO
            elif lang == 'fr':
                i18n_clause, i18n_patterns = _fold_latin_i18n(clause.casefold()), _FR
                trip_pat, mem_pat = None, None
            elif lang == 'es':
                i18n_clause, i18n_patterns = _fold_latin_i18n(clause.casefold()), _ES
                trip_pat, mem_pat = None, None
            else:
                i18n_clause, i18n_patterns = _fold_latin_i18n(clause.casefold()), _DE
                trip_pat, mem_pat = None, None
            neg_pat, cond_before_pat, after_pat = _I18N_OPEN_PARTS[lang]
            sub_split = _I18N_SUBCLAUSE_SPLIT[lang]
            # Split locally so trailing polite/conditional clauses cannot suppress an earlier save claim.
            subclauses = []
            offset = 0
            for part in sub_split.split(i18n_clause):
                idx = i18n_clause.find(part, offset)
                if idx < 0:
                    idx = offset
                offset = idx + len(part)
                if part.strip():
                    subclauses.append((idx, part))
            for sub_start, sub in subclauses:
                prior_raw = text[statement:start]
                if lang == 'ru':
                    prior_head = unicodedata.normalize('NFKC', prior_raw).casefold().replace('ё', 'е')
                elif lang in ('fr', 'es', 'de'):
                    prior_head = _fold_latin_i18n(prior_raw.casefold())
                else:
                    prior_head = unicodedata.normalize('NFKC', prior_raw)
                prior = prior_head + i18n_clause[:sub_start]
                matched_specific = False
                for kind, pattern in i18n_patterns:
                    for match in pattern.finditer(sub):
                        own_prefix = _NEG_PREF_I18N_PREFIX.sub('', sub[:match.end()])
                        if (neg_pat.search(own_prefix)
                                or cond_before_pat.search(prior + sub[:match.start()])
                                or after_pat.search(sub[match.end():])):
                            continue
                        what = match.groupdict().get('what')
                        if kind == 'saved' and what is not None and trip_pat is not None:
                            if trip_pat.search(sub) and not mem_pat.search(sub):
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
    latin -= (_STOP_FR | _STOP_ES | _STOP_DE)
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


def _i18n_tokens(text):
    folded = _fold_latin_i18n(text.casefold().replace('’', "'")).replace('ё', 'е')
    topics = _NEG_PREF_I18N_SUFFIX.sub(' ', _NEG_PREF_I18N_PREFIX.sub(' ', folded))
    extra = _extra_tokens(topics)
    latin, han, _ = _words(topics)
    latin -= (_STOP_FR | _STOP_ES | _STOP_DE)
    return extra, latin, han


def _evidence_i18n(item):
    """(pos_extra, pos_lat, pos_han, neg_extra, neg_lat, neg_han) for one saved item across ja/ru/ko/fr/es."""
    folded = _fold_latin_i18n(item.casefold().replace('’', "'")).replace('ё', 'е')
    pos_extra, pos_lat, pos_han = set(), set(), set()
    neg_extra, neg_lat, neg_han = set(), set(), set()
    if _KANA.search(folded) or _HANGUL.search(folded):
        for seg in re.split(r'[。！？!?\n,，、;；]+|지만|는데|은데|이지만|으나|하지만|けど|けれど|ものの|ですが', folded):
            if not seg.strip():
                continue
            is_neg = _NEG_PREF_I18N_SUFFIX.search(seg) is not None
            ex, lat, hn = _i18n_tokens(seg)
            if is_neg:
                neg_extra |= ex
                neg_lat |= lat
                neg_han |= hn
            else:
                pos_extra |= ex
                pos_lat |= lat
                pos_han |= hn
        return pos_extra, pos_lat, pos_han, neg_extra, neg_lat, neg_han
    pieces = {False: [], True: []}
    negative, begin = False, 0
    for turn in _POLARITY_TURN.finditer(folded):
        pieces[negative].append(folded[begin:turn.start()])
        negative, begin = turn['negative'] is not None, turn.start()
    pieces[negative].append(folded[begin:])
    for sign, chunks in pieces.items():
        if not chunks:
            continue
        sub_neg, sub_begin = sign, 0
        joined = '\n'.join(chunks)
        sub_pieces = {False: [], True: []}
        for turn in _NEG_PREF_I18N_PREFIX.finditer(joined):
            sub_pieces[sub_neg].append(joined[sub_begin:turn.start()])
            sub_neg, sub_begin = turn['negative'] is not None, turn.start()
        sub_pieces[sub_neg].append(joined[sub_begin:])
        for final_neg, final_chunks in sub_pieces.items():
            if not final_chunks:
                continue
            ex, lat, hn = _i18n_tokens('\n'.join(final_chunks))
            if final_neg:
                neg_extra |= ex
                neg_lat |= lat
                neg_han |= hn
            else:
                pos_extra |= ex
                pos_lat |= lat
                pos_han |= hn
    return pos_extra, pos_lat, pos_han, neg_extra, neg_lat, neg_han


def unproved(text, texts, *, known_empty=False):
    """Positions in `_SENTENCE_END.split(text)` of saved claims that none of `texts` (this RUN's saved items) supports."""
    evidence = [_evidence(item) for item in texts or ()]
    i18n_evidence = [_evidence_i18n(item) for item in texts or ()]
    found = []
    for index, sentence in enumerate(_SENTENCE_END.split(text)):
        lang = _clause_lang(sentence)
        for kind, target in _claims(sentence):
            if kind == 'empty':
                supported = known_empty
            elif known_empty and kind == 'read' and _names_nothing(target):
                supported = True   # "I checked your saved preferences" when the list really is empty
            elif lang in ('ja', 'ru', 'ko', 'fr', 'es', 'de'):
                cleaned = _topic(target)
                folded_target = _fold_latin_i18n(cleaned.casefold().replace('’', "'")).replace('ё', 'е')
                target_neg = bool(
                    _NEGATIVE_PREFERENCE.search(folded_target)
                    or _NEG_PREF_I18N_PREFIX.search(folded_target)
                    or _NEG_PREF_I18N_SUFFIX.search(folded_target)
                )
                target_extra, latin, han = _i18n_tokens(cleaned)
                if not latin and not han and not target_extra:
                    supported = bool(evidence)
                elif not texts:
                    supported = False
                else:
                    supported = False
                    for pos_ex, pos_lat, pos_han, neg_ex, neg_lat, neg_han in i18n_evidence:
                        saved_extra, saved_lat, saved_han = (neg_ex, neg_lat, neg_han) if target_neg else (pos_ex, pos_lat, pos_han)
                        if target_extra <= saved_extra and latin <= saved_lat and han <= saved_han:
                            supported = True
                            break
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
