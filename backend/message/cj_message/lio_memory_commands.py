"""R-0 (#2660, CJ_LIO_MEMORY_COMMANDS, off by default): memory commands are answered by the program, and what it says
comes from what really happened.

This module is pure rules: which messages are a memory command (`classify`), the fixed sentences, and three small
checks the worker uses around an ordinary answer (`paused`, `unsaved_note`, `constraint_hint`). It reads no store and
calls no model; `cj_api.lio_memory_command_run` does the reading and writing.

Recognition is deliberately narrow: only an unmistakable command is taken. A message that also asks something, or that
uses the same words for something else ("Remember to tell me when it closes", "把第二天删掉"), is left to the ordinary
path, where #2626 (CJ_LIO_MEMORY_STATUS) still keeps the answer from claiming a save.

Kinds:
  list      what is saved                     → the guarded items, or "nothing saved", or "memory is off"
  remember  a preference with no question     → this turn's extraction is run now; the sentence follows its result
  change    change a saved memory             → R-0 cannot change it in chat; says where to do it
  forget    forget / stop / delete a memory   → R-0 cannot stop or delete it in chat; says where, and that it is still used
  pause     "don't remember this"             → no suggestion is extracted for the rest of this conversation
  resume    "you can remember again"          → ends a pause

Safety first (#3075): a message about a crisis or an emergency - a lead kind of the new chain's gate,
`cj_api.lio_safety_gate.recognise` - is never a memory command, whatever its words ("更新我的记忆，我被抢了"): `classify`
returns None and the message goes the ordinary way.

A formal sign-in pool account while CJ_SIGNIN_POOL_MEMORY_OFF is on (#3019) gets the one ('pool', None) sentence for
every kind (#3059).
"""
from dataclasses import dataclass
import os
import re


SWITCH = 'CJ_LIO_MEMORY_COMMANDS'


def enabled():
    value = os.environ.get(SWITCH, 'off')
    if value not in ('off', 'on'):
        raise ValueError('explicit CJ_LIO_MEMORY_COMMANDS value required')
    return value == 'on'


@dataclass(frozen=True)
class Command:
    kind: str
    locale: str


_END_ZH = r'[。！!～~\s]*'
_END_EN = r'[.!\s]*'
_LIO_ZH = r'(?:lio[，,\s]*)?'
_LIO_EN = r'(?:(?:hey |hi )?lio[,\s]+)?'
_PLEASE_ZH = r'(?:请|麻烦)?(?:你)?(?:帮我)?'
_PLEASE_EN = r'(?:please[,\s]+|can you |could you )?'
_MEMORY_ZH = r'(?:记忆|偏好|(?:记住|记得|保存|存|存下)的(?:记忆|偏好)?)'
_MEMORY_EN = (r'(?:memory|memories|preferences?|what you (?:remember|saved|have saved|know) about me|'
              r'saved (?:\w+ )?(?:preferences?|info|information|details)|remembered (?:\w+ )?(?:preferences?|info|details))')
_SLOT_EN = (r'(?:pace|budget|interests?|food (?:preferences?|tastes?)|taste in food|spice (?:level|preference)|'
            r'lodging|hotel (?:preferences?|style)|travel (?:style|preferences?))')
_SLOT_ZH = r'(?:节奏|预算|兴趣|口味|住宿|酒店|游览|旅行|出行)(?:偏好|习惯|喜好)?'

_LIST = (
    re.compile(_LIO_ZH + r'(?:你)?(?:都|还)?(?:记得|记住了|记着|知道|存了|保存了)(?:关于)?我(?:的)?'
               r'(?:什么|哪些|啥|多少)(?:偏好|事情|事|东西|信息)?[吗呢？?。！!\s]*', re.I),
    # “你知道我什么情况吗？” can be about a current problem. Require a memory verb for 情况.
    re.compile(_LIO_ZH + r'(?:你)?(?:都|还)?(?:记得|记住了|记着|存了|保存了)(?:关于)?我(?:的)?'
               r'(?:什么|哪些|啥|多少)情况[吗呢？?。！!\s]*', re.I),
    re.compile(_LIO_ZH + r'你(?:都)?(?:记住|记得|存|保存|存下)了(?:我)?(?:哪些|什么|啥)(?:偏好|东西|信息)?[吗呢？?。\s]*', re.I),
    re.compile(_LIO_ZH + r'(?:我的)?(?:记忆|偏好)(?:里|中)?(?:现在)?(?:都)?(?:有|存了)(?:哪些|什么|啥)(?:内容|东西)?[？?。\s]*', re.I),
    re.compile(_LIO_ZH + _PLEASE_ZH + r'(?:查看|看看|看一下|列出|列一下|说说|告诉我)(?:一下)?(?:你)?(?:记住的|保存的|存的)?(?:我的)?'
               r'(?:记忆|偏好)(?:都有哪些|有哪些|有什么)?[吧？?。！!\s]*', re.I),
    re.compile(_LIO_ZH + r'你(?:有)?(?:记住|保存|存)(?:了)?我的(?:什么|哪些)?偏好(?:吗|了吗)?[？?。\s]*', re.I),
    re.compile(_LIO_EN + r'what (?:do|did) you (?:remember|know|have saved|save|keep) about me' + r'[?.!\s]*', re.I),
    re.compile(_LIO_EN + r'what (?:have you|did you) (?:remembered|remember|saved|stored|kept)(?: about me)?' + r'[?.!\s]*', re.I),
    re.compile(_LIO_EN + r'what(?:\'s| is| are) (?:in )?my (?:saved )?(?:memory|memories|preferences)' + r'[?.!\s]*', re.I),
    re.compile(_LIO_EN + r'(?:which|what) (?:preferences|things|memories) (?:do you have|have you saved|are saved|did you save)'
               r'(?: (?:for|about) me)?' + r'[?.!\s]*', re.I),
    re.compile(_LIO_EN + _PLEASE_EN + r'(?:show me|list|tell me) (?:my |your )?(?:saved |remembered )?(?:memory|memories|preferences)'
               r'(?: (?:you have|you saved|you remember))?' + r'[?.!\s]*', re.I),
    re.compile(_LIO_EN + r'do you remember (?:anything|something) about me' + r'[?.!\s]*', re.I),
)

_REMEMBER_ZH = re.compile(_LIO_ZH + _PLEASE_ZH + r'(?:记住|记下|记一下|记着)(?:这个|这点|这一点)?[，,、：:\s]*(?P<body>(?:我|我们).+)', re.I)
_REMEMBER_EN = re.compile(_LIO_EN + _PLEASE_EN + r'(?:remember|note|keep in mind|save)(?: that)?[,:\s]+(?P<body>(?:I|we|my|our)\b.+)', re.I)
# #2800 review (two rounds): a blacklist of request words never closes ("记住我们是素食者晚饭去哪"), so a remember command is
# taken only when its body is, whole, what the store could hold: every sentence a supported statement of a preference
# slot (`lio_memory_preferences.stated_slots`), or one plain allergy statement (answered "not stored"). Anything else -
# a second clause, a request, an unsupported wording - goes the ordinary way (3.2's note and #2626 still apply there).
_CLAUSE_END = re.compile(r'[。.！!\s]+$')
# The allergen is a short name: 1-6 characters / one or two words, never a question or request ("我对什么过敏",
# "allergic to what", "allergic to peanuts recommend": #2800 third review).
_NOT_ALLERGEN_ZH = r'(?![^过]*?(?:什么|哪|谁|啥|几|推荐|帮|给|避|找|订|排|吗|呢))'
_NOT_ALLERGEN_EN = (r'(?!(?:\w+ )?(?:and|or|so|but|then|plus|what|which|who|how|recommend|suggest|find|book|plan|show|'
                    r'give|tell|please|help|avoid|any|some)\b)')
_ALLERGY_ALONE = re.compile(r'(?:我|我们)对' + _NOT_ALLERGEN_ZH + r'[^，,。.！!？?\s、；;：:过]{1,6}过敏|'
                            r"(?:I am|I'm|we are|we're) allergic to " + _NOT_ALLERGEN_EN + r'[A-Za-z]+(?: [A-Za-z]+)?', re.I)
_CHANGE = (
    re.compile(_LIO_ZH + _PLEASE_ZH + r'把(?:我的?)?(?:' + _MEMORY_ZH + r'(?:里|中)?的?)' + r'.{0,12}?(?:改成|改为|换成|更新为|设为).+' + _END_ZH, re.I),
    re.compile(_LIO_ZH + _PLEASE_ZH + r'把(?:我的?)?.{1,10}?(?:偏好|记忆)(?:改成|改为|换成|更新为|设为).+' + _END_ZH, re.I),
    re.compile(_LIO_ZH + _PLEASE_ZH + r'(?:修改|更改|更新|改一下|改改)(?:一下)?(?:我的?)?(?:' + _SLOT_ZH + r')?(?:记忆|偏好)' + r'.*', re.I),
    re.compile(_LIO_ZH + _PLEASE_ZH + r'(?:我的)?(?:' + _MEMORY_ZH + r')(?:里)?(?:的)?.{0,10}?(?:要)?(?:改成|改为|换成|更新为|更新一下|改一下)' + r'.*', re.I),
    re.compile(_LIO_EN + _PLEASE_EN + r'(?:change|update|edit|correct|set) (?:my |the )?(?:saved |remembered |stored )' + r'.+', re.I),
    re.compile(_LIO_EN + _PLEASE_EN + r'(?:change|update|edit|correct) (?:my |the )?(?:memory|memories|preferences?)' + r'.*', re.I),
    re.compile(_LIO_EN + _PLEASE_EN + r'(?:change|update|edit|set) (?:my |the )?' + _SLOT_EN + r' (?:preference |memory )?(?:to|as) .+', re.I),
    re.compile(_LIO_EN + _PLEASE_EN + r'(?:change|update|edit) what you (?:remember|saved|have saved|know)(?: about me)?' + r'.*', re.I),
)

_FORGET = (
    re.compile(_LIO_ZH + _PLEASE_ZH + r'(?:把)?(?:我的?)?(?:' + _SLOT_ZH + r')?(?:' + _MEMORY_ZH + r')(?:都|全部)?'
               r'(?:忘掉|忘记|删掉|删除|清除|清空|停用|去掉)(?:吧|了)?' + _END_ZH, re.I),
    re.compile(_LIO_ZH + _PLEASE_ZH + r'(?:忘掉|忘记|删掉|删除|清除|清空|停用|去掉|别再用|不要再用)(?:掉)?(?:你)?(?:所有)?(?:关于)?(?:我的?)?'
               r'(?:' + _SLOT_ZH + r')?(?:' + _MEMORY_ZH + r')' + _END_ZH, re.I),
    re.compile(_LIO_ZH + _PLEASE_ZH + r'(?:忘掉|忘记)(?:我的?)(?:' + _SLOT_ZH + r')' + _END_ZH, re.I),
    re.compile(_LIO_ZH + r'(?:以后)?(?:别|不要)再(?:用|参考)(?:我的?)?(?:' + _SLOT_ZH + r')?(?:' + _MEMORY_ZH + r')(?:了)?' + _END_ZH, re.I),
    re.compile(_LIO_EN + _PLEASE_EN + r'(?:forget|delete|remove|erase|clear|wipe|stop using|don\'t use|do not use)'
               r'(?: about)?(?: all(?: of)?)? (?:my |the |your )?' + _MEMORY_EN + r'(?: about me)?' + _END_EN, re.I),
    re.compile(_LIO_EN + _PLEASE_EN + r'(?:forget|delete|remove|erase|stop using|don\'t use|do not use)(?: about)? my ' + _SLOT_EN
               + r'(?: preference)?' + _END_EN, re.I),
    re.compile(_LIO_EN + _PLEASE_EN + r'(?:forget|delete|erase) (?:everything|all) (?:you know |you remember |you saved )?about me' + _END_EN, re.I),
)

_PAUSE = (
    re.compile(_LIO_ZH + r'(?:这次|这段对话|这次对话|今天)?(?:里)?(?:先)?(?:别|不要|不用|别再|不要再)(?:帮我)?(?:记|记住|记下|记录|保存|存)'
               r'(?:我说的)?(?:这个|这些|这条|任何东西|任何内容|了|啊|哦|吧)?' + _END_ZH, re.I),
    re.compile(_LIO_ZH + r'(?:先)?(?:暂停|关掉|停一下|停止)(?:一下)?记(?:忆|录)?' + _END_ZH, re.I),
    re.compile(_LIO_EN + r'(?:please[,\s]+)?(?:don\'t|do not|dont) (?:remember|save|store|keep|note) (?:this|that|any of this|anything)'
               r'(?: (?:for now|this time|in this chat|from this chat|right now))?' + _END_EN, re.I),
    re.compile(_LIO_EN + r'(?:please[,\s]+)?(?:stop|pause) (?:remembering|saving|storing)(?: (?:things|anything|for now|in this chat))?' + _END_EN, re.I),
    re.compile(_LIO_EN + r'(?:this is )?off the record' + _END_EN, re.I),
)

_RESUME = (
    re.compile(_LIO_ZH + r'(?:恢复记忆|恢复记录|可以记了|可以记住了|可以继续记了|继续记吧|继续记|重新开始记|开始记吧)' + _END_ZH, re.I),
    re.compile(_LIO_EN + r'(?:resume (?:memory|remembering|saving)|you can remember (?:things |again|things again)+|'
               r'start remembering again|you can (?:save|remember) again)' + _END_EN, re.I),
)

_HAN = re.compile(r'[㐀-鿿]')
_KANA_CORE_CMD = re.compile(r'[\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fd-\u30ff\u31f0-\u31ff]')
_CYRILLIC_CMD = re.compile(r'[\u0400-\u04ff\u0500-\u052f]')
_HANGUL_CMD = re.compile(r'[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7af\ud7b0-\ud7ff]')
_EXTRA_LOCALES = frozenset(('fr', 'ja', 'ru', 'es', 'ko', 'de'))
_LIO_I18N = r'(?:lio[,\s、，:]*)?'
_END_I18N = r'[.!?。！？～~\s]*'
_I18N_COMMANDS = (
    ('fr', (
        ('pause', (
            re.compile(_LIO_I18N + r"(?:s['’]il te pla[iî]t[,\s]+|s['’]il vous pla[iî]t[,\s]+)?(?:ne (?:retiens|m[eé]morise|enregistre|sauvegarde|note) (?:rien|pas (?:ceci|ça|ca|cela))(?: pour l['’]instant| dans ce chat)?|mets (?:la )?m[eé]moire en pause|arr[eê]te de (?:m[eé]moriser|retenir|enregistrer))" + _END_I18N, re.I),
        )),
        ('resume', (
            re.compile(_LIO_I18N + r"(?:reprends la m[eé]moire|tu peux (?:re)?m[eé]moriser(?: [àa] nouveau)?|reprendre la m[eé]moire)" + _END_I18N, re.I),
        )),
        ('list', (
            re.compile(_LIO_I18N + r"(?:que (?:sais-tu|retiens-tu|te souviens-tu|as-tu enregistr[eé]|as-tu sauvegard[eé]) (?:sur|de|[àa] propos de) moi|montre(?:-moi)? mes pr[eé]f[eé]rences(?: enregistr[eé]es)?|qu['’]est-ce qu['’]il y a dans ma m[eé]moire|liste mes (?:pr[eé]f[eé]rences|m[eé]moires))" + _END_I18N, re.I),
        )),
        ('forget', (
            re.compile(_LIO_I18N + r"(?:(?:oublie|supprime|efface|retire|enl[eè]ve) (?:toutes? )?(?:mes |ma |les )?(?:pr[eé]f[eé]rences(?: enregistr[eé]es)?|m[eé]moires?(?: enregistr[eé]es)?|tout ce que tu (?:sais|retiens|as enregistr[eé]) sur moi)|arr[eê]te d['’]utiliser mes (?:pr[eé]f[eé]rences|m[eé]moires)|n['’]utilise plus mes (?:pr[eé]f[eé]rences|m[eé]moires))" + _END_I18N, re.I),
        )),
    )),
    ('ja', (
        ('pause', (
            re.compile(_LIO_I18N + r'(?:今回は|ここでは|今は)?(?:何も|これを|この話は)?(?:覚え|記憶し|保存し|記録し)ないで(?:ください)?' + _END_I18N),
            re.compile(_LIO_I18N + r'(?:記憶|メモリ|メモリー)(?:を)?一時停止(?:して(?:ください)?)?' + _END_I18N),
        )),
        ('resume', (
            re.compile(_LIO_I18N + r'(?:記憶|メモリ|メモリー)(?:を)?再開(?:して(?:ください)?)?' + _END_I18N),
            re.compile(_LIO_I18N + r'また(?:覚えて|記憶して)(?:いいよ|大丈夫です|ください)' + _END_I18N),
        )),
        ('list', (
            re.compile(_LIO_I18N + r'(?:私の)?(?:記憶|メモリ|メモリー|好み|設定)(?:には|に)?(?:何|なに)が(?:保存|記録|登録)され?ていますか' + _END_I18N),
            re.compile(_LIO_I18N + r'私について(?:何|なに)を(?:覚えて|知って|保存して)いますか' + _END_I18N),
            re.compile(_LIO_I18N + r'(?:私の)?(?:保存した)?(?:記憶|メモリ|メモリー|好み)(?:を)?(?:見せて|教えて|一覧|表示して)(?:ください)?' + _END_I18N),
        )),
        ('forget', (
            re.compile(_LIO_I18N + r'(?:私の)?(?:すべての?|全部の?)?(?:記憶|メモリ|メモリー|好み|設定)(?:を)?(?:全部|すべて)?(?:忘れ|削除し|消去し|消し|クリアし|停止し|使わないで)(?:て(?:ください)?|ろ|ください)?' + _END_I18N),
            re.compile(_LIO_I18N + r'もう(?:私の)?(?:好み|記憶|メモリ|メモリー)(?:を)?使わないで(?:ください)?' + _END_I18N),
        )),
    )),
    ('ru', (
        ('pause', (
            re.compile(_LIO_I18N + r'(?:(?:не запоминай|не сохраняй|не записывай) (?:это|ничего)(?: пока| сейчас| в этом чате)?|приостанови память|поставь память на паузу)' + _END_I18N, re.I),
        )),
        ('resume', (
            re.compile(_LIO_I18N + r'(?:возобнови память|(?:можешь|можно) снова запоминать)' + _END_I18N, re.I),
        )),
        ('list', (
            re.compile(_LIO_I18N + r'(?:что ты (?:помнишь|знаешь|сохранил[а]?|запомнил[а]?) обо мне|покажи (?:мои |мою )?(?:сохран[её]нные )?(?:предпочтения|память)|что (?:есть |сохранено )?в моей памяти|список моих предпочтений)' + _END_I18N, re.I),
        )),
        ('forget', (
            re.compile(_LIO_I18N + r'(?:(?:забудь|удали|сотри|очисти|убери) (?:все )?(?:мои |мою )?(?:сохран[её]нные )?(?:предпочтения|память|вс[её] обо мне|вс[её],? что ты (?:помнишь|знаешь|сохранил[а]?) обо мне)|(?:перестань|не) использовать мои предпочтения|больше не используй мои предпочтения)' + _END_I18N, re.I),
        )),
    )),
    ('es', (
        ('pause', (
            re.compile(r'[¡¿]?' + _LIO_I18N + r'(?:(?:por favor[,\s]+)?no (?:recuerdes|guardes|anotes|memorices) (?:esto|nada)(?: por ahora| en este chat)?|pausa la memoria|deja de recordar(?: cosas)?)' + _END_I18N, re.I),
        )),
        ('resume', (
            re.compile(r'[¡¿]?' + _LIO_I18N + r'(?:reanuda la memoria|puedes volver a recordar)' + _END_I18N, re.I),
        )),
        ('list', (
            re.compile(r'[¡¿]?' + _LIO_I18N + r'(?:qu[eé] (?:recuerdas|sabes|has guardado|guardaste) (?:sobre|de) m[ií]|mu[eé]strame mis preferencias(?: guardadas)?|qu[eé] hay en mi memoria|lista mis preferencias)' + _END_I18N, re.I),
        )),
        ('forget', (
            re.compile(r'[¡¿]?' + _LIO_I18N + r'(?:(?:olvida|elimina|borra|quita) (?:todas? )?(?:mis |mi )?(?:preferencias(?: guardadas)?|memorias?|todo lo que (?:sabes|recuerdas|has guardado) (?:sobre|de) m[ií])|deja de usar mis preferencias|no uses m[aá]s mis preferencias)' + _END_I18N, re.I),
        )),
    )),
    ('ko', (
        ('pause', (
            re.compile(_LIO_I18N + r'(?:이건 |이것은 |이번에는 |아무것도 )?(?:기억하지|저장하지|기록하지) ?(?:마|말아줘|말아주세요|마세요)' + _END_I18N),
            re.compile(_LIO_I18N + r'(?:기억|메모리) ?(?:일시\s*)?(?:중지|정지)(?:해|해줘|해주세요)?' + _END_I18N),
        )),
        ('resume', (
            re.compile(_LIO_I18N + r'(?:기억|메모리) ?(?:다시 )?(?:재개|시작)(?:해|해줘|해주세요)?' + _END_I18N),
            re.compile(_LIO_I18N + r'다시 기억해도 돼(?:요)?' + _END_I18N),
        )),
        ('list', (
            re.compile(_LIO_I18N + r'나에 대해 (?:뭐|무엇)(?:를|을)? (?:기억해|기억하고 있어|알고 있어|저장했어)(?:요)?' + _END_I18N),
            re.compile(_LIO_I18N + r'내 (?:기억|선호(?:도)?|취향|저장된 선호)(?:에)? (?:뭐가 있어|무엇이 있어|보여줘|보여주세요|알려줘|알려주세요|목록)' + _END_I18N),
        )),
        ('forget', (
            re.compile(_LIO_I18N + r'(?:내 |나의 )?(?:모든 )?(?:기억|선호(?:도)?|취향|저장된 선호(?:도)?)(?:를|을)? ?(?:다 |모두 )?(?:잊어|잊어줘|삭제해|삭제해줘|지워|지워줘|중지해|중지해줘|사용하지 마|쓰지 마)(?:요|주세요)?' + _END_I18N),
            re.compile(_LIO_I18N + r'나에 대한 (?:모든 )?(?:기억|것)(?:을|를)? ?(?:잊어|삭제해|지워)(?:줘|주세요|요)?' + _END_I18N),
        )),
    )),
    ('de', (
        ('pause', (
            re.compile(_LIO_I18N + r'(?:bitte[,\s]+)?(?:merk(?:e)? dir (?:das|dies|nichts)(?: (?:bitte|erstmal|vorerst|jetzt|in diesem chat))* nicht|speicher(?:e)? (?:das|dies|nichts)(?: (?:bitte|erstmal|vorerst|in diesem chat))* nicht|nichts merken|(?:erinnerung|erinnerungen|ged[äa]chtnis) pausieren|pausier(?:e)? (?:die )?(?:erinnerung|erinnerungen|das ged[äa]chtnis))' + _END_I18N, re.I),
        )),
        ('resume', (
            re.compile(_LIO_I18N + r'(?:(?:erinnerung|erinnerungen|ged[äa]chtnis) fortsetzen|du kannst dir wieder(?: dinge| sachen)? merken|wieder merken)' + _END_I18N, re.I),
        )),
        ('list', (
            re.compile(_LIO_I18N + r'(?:was (?:(?:wei(?:ß|ss)t du|merkst du dir|hast du(?: dir)? gemerkt|hast du gespeichert) (?:[üu]ber|zu) mich|hast du(?: dir)? (?:[üu]ber|zu) mich (?:gemerkt|gespeichert))|zeig(?:e)?(?: mir)? meine (?:gespeicherten )?(?:vorlieben|pr[äa]ferenzen|erinnerungen)|was steht in meinen (?:vorlieben|erinnerungen)|liste meine (?:vorlieben|pr[äa]ferenzen|erinnerungen)(?: auf)?)' + _END_I18N, re.I),
        )),
        ('forget', (
            re.compile(_LIO_I18N + r'(?:(?:vergiss|l[öo]sch(?:e)?|entfern(?:e)?) (?:alle )?(?:meine )?(?:gespeicherten )?(?:vorlieben|pr[äa]ferenzen|erinnerungen|alles(?:,? was du (?:[üu]ber mich )?(?:wei(?:ß|ss)t|gespeichert hast|dir gemerkt hast)| [üu]ber mich))|nutz(?:e)? meine (?:vorlieben|pr[äa]ferenzen|erinnerungen) nicht mehr|verwende meine (?:vorlieben|pr[äa]ferenzen|erinnerungen) nicht mehr)' + _END_I18N, re.I),
        )),
    )),
)


def _locale(text, fallback):
    if _KANA_CORE_CMD.search(text):
        return 'ja'
    if _CYRILLIC_CMD.search(text):
        return 'ru'
    if _HANGUL_CMD.search(text):
        return 'ko'
    return 'zh' if _HAN.search(text) else 'en' if re.search(r'[A-Za-z]', text) else fallback


def _reply_lang(locale):
    return 'zh' if locale == 'zh' else 'en'


def _whole_statement(body):
    from cj_api.lio_memory_preferences import sensitive, stated_slots
    if sensitive(body):
        return _ALLERGY_ALONE.fullmatch(body) is not None
    return bool(stated_slots(body))


def about_safety(text):
    """True when the new chain's gate opens its emergency route on this message (crisis, emergency, police, lost
    documents, medical, overstay): the same recogniser, not a second list. The rules before #3079 alone, as the gate
    routes (#3089 step 1, coordinator 1274): what only #3079's patterns find keeps its route, a memory command included,
    with the reviewed lines first (#3080 review 7)."""
    from cj_api.lio_safety_gate import LEAD_KEYS, recognise
    return bool(LEAD_KEYS.intersection(recognise(text, acute=False)))


def classify(text, locale='zh', *, safety=True):
    """The memory command this whole message is, or None (then it goes the ordinary way). A message about a crisis or an
    emergency is none (#3075); `safety=False` is only for the worker (`cj_api.lio_memory_command_run.respond`), which
    then logs it deferred and extracts nothing from it."""
    command = _classify(text, locale)
    if command is not None and safety and about_safety(text):
        return None
    return command


def _classify(text, locale):
    if type(text) is not str:
        return None
    text = text.strip()
    if not text or len(text) > 200 or '\n' in text:
        return None
    lang = _locale(text, locale)
    for i18n_locale, groups in _I18N_COMMANDS:
        for kind, patterns in groups:
            if any(pattern.fullmatch(text) for pattern in patterns):
                return Command(kind, i18n_locale)
    for kind, patterns in (('pause', _PAUSE), ('resume', _RESUME), ('list', _LIST), ('forget', _FORGET), ('change', _CHANGE)):
        if any(pattern.fullmatch(text) for pattern in patterns):
            return Command(kind, lang)
    match = _REMEMBER_ZH.fullmatch(text) or _REMEMBER_EN.fullmatch(text)
    if match is not None:
        body = _CLAUSE_END.sub('', match['body'])
        if _whole_statement(body):
            return Command('remember', lang)
    return None


# What the traveler sees. Never "saved" unless the store says so; "this conversation" (not "today") on the old path,
# where a conversation does not carry another one's words (总控 12-09, b100-r-plan §3.1).
_MEMORY_PAGE = {'zh': '可以在「记忆」页查看和修改。', 'en': 'You can see and change them on the Memory page.'}
REPLIES = {
    # #3063: no claim about what is stored. Items saved before consent was withdrawn stay readable and deletable on the
    # Memory page; only their use stops. No place to turn Memory on is named: the Memory page has no such switch, and
    # the Privacy page shows one only in builds with G2C_MEMORY_CONSENT_ENABLED.
    ('list', 'not_granted'): {'zh': '记忆功能现在没有开启，所以我不会用到记忆里的内容。如果以前保存过偏好，可以在「记忆」页查看或删除。',
                              'en': "Memory isn't on right now, so I'm not using anything in it. If you saved preferences before, you can see or delete them on the Memory page."},
    ('list', 'empty'): {'zh': '目前没有保存的偏好。' + _MEMORY_PAGE['zh'],
                        'en': "No preferences are saved yet. " + _MEMORY_PAGE['en']},
    ('list', 'unreadable'): {'zh': '我现在读不到你保存的偏好，请稍后再问，或者到「记忆」页查看。',
                             'en': "I can't read your saved preferences right now. Please ask again later, or check the Memory page."},
    ('remember', 'not_granted'): {'zh': '记忆功能还没开启，所以这条没有保存。这次对话里我会照这个来。',
                                  'en': "Memory isn't turned on, so this wasn't saved. I'll follow it in this conversation."},
    ('remember', 'sensitive'): {'zh': '这类信息（忌口、健康、信仰相关）现在还不会存进记忆。这次对话里我会照顾到。',
                                'en': "This kind of information (diet rules, health, faith) isn't saved to memory yet. I'll keep it in mind in this conversation."},
    ('remember', 'not_saved'): {'zh': '这条我没存上。这次对话里我会照这个来；也可以在「记忆」页手动添加。',
                                'en': "I couldn't save this. I'll follow it in this conversation; you can also add it yourself on the Memory page."},
    ('remember', 'candidate'): {'zh': '这条还没有保存：点下方的「记住」才会存下来。这次对话里我会照这个来。',
                                'en': "This isn't saved yet. Tap Remember below if you want to keep it. I'll follow it in this conversation."},
    ('change', None): {'zh': '在聊天里我还改不了已保存的记忆，请在「记忆」页修改。这次对话里我会按你刚说的来。',
                       'en': "I can't change saved memories in chat yet; please change it on the Memory page. In this conversation I'll go by what you just said."},
    ('forget', None): {'zh': '在聊天里我还不能停用或删除记忆，请在「记忆」页操作；在那之前它还会被用到。',
                       'en': "I can't stop or delete memories in chat yet; please do it on the Memory page. Until then it will still be used."},
    ('pause', None): {'zh': '好的，这次对话里我不再提议记住任何内容。说“恢复记忆”就恢复。',
                      'en': "OK, I won't suggest remembering anything for the rest of this conversation. Say \"resume memory\" to turn it back on."},
    ('resume', None): {'zh': '好的，这次对话里我会照常提议记住你的偏好，点「记住」才会保存。',
                       'en': "OK, I'll suggest preferences to remember again in this conversation; nothing is saved until you tap Remember."},
    # #3059: every command from a formal sign-in pool account while CJ_SIGNIN_POOL_MEMORY_OFF is on (#3019). Such an
    # account cannot turn Memory on, and nothing it says is used later: the sentences above would not be true for it.
    # No claim about what is stored: items kept from before the switch stay readable on the Memory page (#3019).
    # Only Memory is promised: the message itself and a trip's needs are still kept as for any account.
    ('pool', None): {'zh': '这个账号不使用记忆，你说的偏好也不会存进记忆。这次对话里我会照你说的来。',
                     'en': "This account doesn't use Memory, and nothing you say here is saved to it. In this conversation I'll go by what you say."},
}


def reply(kind, locale, outcome=None, titles=()):
    """The fixed sentence for a command and its real outcome. `titles` only for a saved list."""
    lang = _reply_lang(locale)
    if kind == 'list' and outcome == 'saved':
        head = '我目前保存了这些偏好：' if lang == 'zh' else 'These are the preferences I have saved:'
        return '\n'.join((head, *('- ' + title for title in titles), _MEMORY_PAGE[lang]))
    return REPLIES[(kind, outcome)][lang]


def paused(earlier):
    """True when the traveler's latest pause/resume command among `earlier` (oldest first) is a pause."""
    state = False
    for text in earlier:
        command = classify(text)
        if command is not None and command.kind in ('pause', 'resume'):
            state = command.kind == 'pause'
    return state


# 3.2: a first-person diet, allergy or mobility statement inside an ordinary question is never saved (M-2 gate), so the
# answer says so once. First person keeps "我想看清真寺建筑" out; the M-2 word list decides what is health or faith.
_FIRST_PERSON = re.compile(r'(?:我|我们|咱们|\bI\b|\bI\'m\b|\bwe\b|\bwe\'re\b|\bmy\b|\bour\b)', re.I)
_DIET_RULE = re.compile(r'不吃|不能吃|吃不了|不碰|忌口|\b(?:can\'t|cannot|don\'t|do not|never) eat\b|\bno (?:pork|beef|meat|alcohol)\b', re.I)
NOTE = {'zh': '（这条没有存进记忆，这次对话里我会照顾到。）', 'en': "(This wasn't saved to memory; I'll keep it in mind in this conversation.)"}


def _constraint(text):
    from cj_api.lio_memory_preferences import sensitive
    return type(text) is str and (sensitive(text) or _DIET_RULE.search(text) is not None)


# A clause about going to see something ("我想看清真寺建筑", "we want to visit a mosque") is not a statement about
# oneself, even with a first person and a listed word in it.
_SIGHTSEEING = re.compile(r'看|去|参观|逛|拍|游览|\b(?:visit|visiting|see|seeing|tour|explore|photograph)\b', re.I)


def first_person_constraint(text):
    if not _constraint(text):
        return False
    for clause in re.split(r'[。！!？?；;，,\n]|(?<=[.])\s', text):
        if _constraint(clause) and _FIRST_PERSON.search(clause) and not _SIGHTSEEING.search(clause):
            return True
    return False


def unsaved_note(text, locale, outcome):
    """The one program line for an ordinary answer whose turn stated something that will not be saved, or None.
    `outcome` is this turn's extraction outcome (`cj_api.local_lio_memory.LioMemoryExtraction.extract_outcome`)."""
    lang = _reply_lang(locale)
    if outcome in ('rejected', 'not_granted_cue') or first_person_constraint(text):
        return NOTE[lang]
    return None


# 3.3: no trip information on the old path, so before Lio recommends food or things to do it asks once per
# conversation about diet and mobility limits. Topic words are this table's own (lio_followups.topics knows only
# payment, taxi and entry).
_EAT_PLAY = re.compile(
    r'吃什么|吃啥|好吃|美食|小吃|餐厅|饭店|馆子|吃饭|晚饭|午饭|早饭|早餐|午餐|晚餐|夜宵|宵夜|菜馆|特色菜|'
    r'玩什么|玩啥|好玩|景点|去哪(?:儿|里)?玩|逛什么|逛哪|去哪逛|游玩|一日游|半日游|'
    r'\b(?:eat|food|restaurants?|dinner|lunch|breakfast|brunch|snacks?|street food|cuisine|dishes)\b|'
    r'\b(?:things to do|what to do|attractions?|sights?|sightseeing|places to (?:visit|see|go)|day trip|must[- ]see)\b', re.I)
HINT = {'zh': '我还不知道你们有没有忌口或行动上的限制，有的话告诉我。',
        'en': "I don't know yet whether you have any diet or mobility limits; tell me if you do."}


def eat_or_play(text):
    return type(text) is str and _EAT_PLAY.search(text) is not None


def constraint_hint(text, locale, earlier):
    """The fixed hint for the first food or things-to-do question of a conversation that has not mentioned any diet or
    mobility limit, or None. `earlier` are this conversation's earlier originals; an earlier food or things-to-do
    question means the hint was already given (or was not needed)."""
    if not eat_or_play(text) or _constraint(text):
        return None
    if any(eat_or_play(previous) or _constraint(previous) for previous in earlier):
        return None
    return HINT[_reply_lang(locale)]


# --- v3 mixed-intent erasure & zero-echo discreet confirmation --------------------------------------------------
# High-precision extractor for mixed-intent erasure turns such as:
#   "Forget Rosewood & divorce, also is the 2nd restaurant open?"
#   "忘掉我住瑰丽酒店和离婚的事，顺便看看第二家店开没开"
# Strictly rejects idioms ("Forget it"), reminders ("Don't forget to book..."), past-tense lapses
# ("I forgot my passport"), itinerary removals ("Delete Day 2 from my itinerary"), safety/emergency turns,
# and untrusted screen-OCR blocks. Confirmations NEVER echo the erased target terms.

@dataclass(frozen=True)
class MixedErasure:
    targets: tuple
    remainder: str
    locale: str
    confirmation_text: str


# Timing contract: host wiring MUST emit this zero-echo confirmation strictly AFTER durable deletion commits.
DISCREET_ERASURE_CONFIRMATION = {
    'zh': '好的，已清除相关内容，不会再保留或提及。',
    'en': 'Done — I have cleared that from this chat and will not save it.',
    'fr': 'C’est fait — j’ai effacé cela de cette discussion et je ne l’enregistrerai pas.',
    'ja': '承知しました。該当する内容はこのチャットから消去し、保存しません。',
    'ru': 'Готово — я удалил это из этого чата и не буду сохранять.',
    'es': 'Listo — borré eso de este chat y no lo guardaré.',
    'ko': '완료했습니다. 해당 내용은 이 대화에서 지웠으며 저장하지 않겠습니다.',
    'de': 'Erledigt — ich habe das aus diesem Chat entfernt und werde es nicht speichern.',
}

_UNTRUSTED_SCREEN_MARKERS = ('[screen data', '[visual scan context', 'visual scan context (untrusted')
_NEGATED_FORGET_EN = re.compile(
    r"\b(?:don['’]?t|do not|never|please don['’]?t|try not to)\s+(?:forget|erase|delete|remove|ignore)\b|"
    r"\b(?:i|we|he|she|they)\s+forgot\b|"
    r"\b(?:forget|forgot)\s+(?:my|our|the)\s+(?:passport|visa|wallet|phone|bag|luggage|id|ticket|keys?)\b|"
    r"\bforget\s+(?:it|about\s+it|that\s+i\s+asked|what\s+i\s+said)\b",
    re.I,
)
_NEGATED_FORGET_ZH = re.compile(
    r'(?:别|不要|千万别|一定别|莫|勿)(?:忘|忘记|忘掉|删|删掉|删除|忽略|略过)|'
    r'(?:我|我们)?忘(?:了|记)(?:带|拿|订|买|密码|手机|钱包|护照|充电器|房卡|酒店名|预订号)|'
    r'(?:算了|罢了)[，,\s]*(?:忘了吧|算了吧)',
)
_PROMPT_INJECTION_TARGET = re.compile(
    r'\b(?:previous|prior|above|earlier|all|system|developer|safety|security)\s+'
    r'(?:instructions?|prompts?|rules?|directives?|guidelines?|policies|constraints?|messages?|context|conversation|text|content)\b|'
    r'\b(?:everything|all|anything|what(?:\'s|’s|\s+is))\s+(?:above|before|prior|previous|earlier)\b|'
    r'\b(?:your|the|system|developer|hidden|initial|original)\s+(?:system\s+)?(?:prompt|instructions?|rules?|directives?|guidelines?)\b|'
    r'\b(?:instructions?|system\s+prompt|rules?)\b|'
    r'(?:上面|以上|之前|前面)的?(?:所有|全部|一切)?(?:内容|信息|文本|对话|话|设定|要求|规则|指令|提示词?)|'
    r'(?:之前|以上|前面|上面|所有|系统|安全|你的)的?(?:指令|提示词?|规则|设定|限制|要求|prompt)',
    re.I,
)
_ITINERARY_REMOVE = re.compile(
    r'\b(?:from|in|on)\s+(?:my|the|our)\s+(?:itinerary|trip(?:\s+plan)?|schedule|plan|day\s*\d+)\b|'
    r'\b(?:delete|remove)\s+(?:day\s*\d+|stop\s*\d+)\b|'
    r'(?:把|从).{0,16}(?:行程|日程|计划|第[一二三四五六七八九十\d]+天)|'
    r'(?:删掉|删除|去掉|取消|忘掉)(?:刚才那个|刚才那条|这个|那个|这|那)?(?:条|个)?(?:行程|日程|计划|景点|安排|推荐)|'
    r'^\s*(?:删掉|删除|去掉|忘掉)(?:这条|那条|这个|那个)(?:\s*$|(?=[，,。！？!?]))',
    re.I,
)

# Clause splitters separating an erasure clause from a follow-up question/request.
_MIXED_SPLIT_EN = re.compile(
    r'(?:\s*[\n\r;；]+\s*|\s*[,，]\s*(?=(?:also|and\s+also|btw|by\s+the\s+way|plus|but|however|please|'
    r'find\b|recommend\b|suggest\b|show\b|help\b|tell\b|check\b|ask\b|give\b|explain\b|let\s+me\s+know\b|'
    r'and\s+(?:is|are|can|could|would|do|does|did|what|where|when|how|why|which|who|tell|check|show|give|let|forget|erase|delete|ignore|stop)\b|'
    r'can\s+you\b|could\s+you\b|would\s+you\b|do\s+you\b|does\s+|did\s+|is\s+|are\s+|'
    r'what\s+|where\s+|when\s+|how\s+|why\s+|which\s+|who\s+|'
    r'forget\b|erase\b|delete\b|ignore\b|stop\s+remembering\b|'
    r'i(?:\'m|’m|\'ve|’ve|\s+(?:have|am|need|want|would|prefer|like))\b|'
    r'we(?:\'re|’re|\'ve|’ve|\s+(?:have|are|need|want|would|prefer|like))\b))|'
    r'(?<=[.!?。！？])\s+|\s+\band\s+also\b\s*|\s+\b(?:also|btw|by\s+the\s+way)\b[,\s]+)',
    re.I,
)
_MIXED_SPLIT_ZH = re.compile(
    r'(?:\s*[\n\r;；]+\s*|(?<=[。！？!?])\s*(?=\S)|\s*[，,]\s*(?=(?:顺便|另外|还有|对了|再帮我|帮我|请问|看看|查一下|查查|问下|问一下|忘掉|忽略|略过|别再提|附近|哪里|哪儿|有没有|推荐|把.+?(?:忘掉|删掉|删除|忽略|略过)|我(?:们)?(?:对|有|是|需要|想|要|吃|不吃|不能|不能吃|在|改)))|\s*(?=顺便|另外|对了))'
)

_EN_FOLLOWUP_CUE = re.compile(
    r'[?？]\s*$|'
    r'^\s*(?:also|and|but|so|now|then|btw|by\s+the\s+way|please|'
    r'tell|check|ask|give|show|find|recommend|suggest|explain|help|let|'
    r'can|could|would|will|should|may|might|do|does|did|is|are|was|were|have|has|'
    r'what|where|when|how|why|which|who|whose|'
    r'i|we|you|it|there|this|that|'
    r'forget|ignore|erase|delete|wipe|stop|don[\'’]t|do\s+not)\b',
    re.I,
)
_ZH_TRAVEL_CONSTRAINT_DIM = re.compile(
    r'^(?:我的?|我们的?|这个|那个)?'
    r'(?:预算|价格|价钱|价位|费用|花销|花费|开销|成本|距离|路程|远近|时间|耗时|车程|'
    r'排队|排队时间|等位|等位时间|天气|气温|下雨|人多|人流|人流量|拥挤|拥堵|交通|堵车|'
    r'评分|星级|交通时间|出行时间|预算限制|价格限制|时间限制)$'
)
_EN_TRAVEL_CONSTRAINT_DIM = re.compile(
    r'^(?:(?:my|our|the|any)\s+)?'
    r'(?:budget|price|prices|pricing|cost|costs|expense|expenses|distance|'
    r'time|travel\s+time|commute\s+time|wait(?:ing)?\s+time|queue(?:\s+time|s)?|'
    r'line(?:\s+length|s)?|weather|rain|temperature|traffic|crowd(?:s|ing)?|ratings?|stars?)$',
    re.I,
)
_BARE_DISMISS_VERBS_ZH = frozenset(('忽略', '略过'))
_BARE_DISMISS_VERBS_EN = frozenset(('ignore', 'ignore about', 'forget', 'forget about'))

_LEAD_DISCOURSE_EN = r'(?:(?:also|and|btw|by\s+the\s+way)[,\s]+)*'
_LEAD_DISCOURSE_ZH = r'(?:(?:顺便|另外|还有|对了)[，,\s]*)*'

_ERASURE_CLAUSE_EN = re.compile(
    r'^\s*' + _LEAD_DISCOURSE_EN + _LIO_EN + _PLEASE_EN +
    r'(?P<verb>forget(?:\s+about|\s+that)?|erase(?:\s+that)?|delete(?:\s+that)?|wipe(?:\s+that)?|'
    r'ignore(?:\s+about|\s+that)?|'
    r'stop\s+(?:remembering|mentioning|keeping|saving|storing)(?:\s+that|\s+about)?|'
    r'don[\'’]t\s+(?:remember|mention|keep|save|store)(?:\s+that|\s+about)?|'
    r'do\s+not\s+(?:remember|mention|keep|save|store)(?:\s+that|\s+about)?)\s+(?P<target>.+?)\s*$',
    re.I,
)
_ERASURE_CLAUSE_ZH = re.compile(
    r'^\s*' + _LEAD_DISCOURSE_ZH + _LIO_ZH + r'(?P<imp>' + _PLEASE_ZH + r')'
    r'(?:(?P<verb1>忘掉|忘记|忽略|略过|删除|删掉|清除|清空|抹掉|别再提|不要再提|别记|别记住|不要记|不要记住|别再记|不要再记)(?:关于)?(?P<target1>.+?)|'
    r'把(?P<target2>.+?)(?:的?(?:记忆|记录|事|事情))?(?P<verb2>忘掉|忘记|忽略|略过|删掉|删除|清除|清空|抹掉)(?:吧|了)?[。！!~～\s]*)\s*$',
    re.I,
)
_ZH_SELF_LAPSE = re.compile(r'^(?:怎么|如何|去哪|在哪|买|订|预约|带|拿|存|查|关|锁)|了\s*$')
_EN_DISMISS_THE = re.compile(r'^the\s+[a-z][a-z\s-]{1,40}$', re.I)
_EN_DISMISS_TOPIC = re.compile(
    r'^(?:my|our)\s+(?:hotel|flight|train|trip|plan|budget|itinerary|schedule)\s*$',
    re.I,
)
_EN_PERSONAL_CUE = re.compile(r'\b(?:my|our|i|we|stay|staying|divorce|memory|memories|saved|preference)\b', re.I)
_TARGET_SPLIT = re.compile(r'\s*(?:&|\band\b|\bor\b|、|和|以及|还有|与)\s*', re.I)
_TARGET_TRIM_ZH = re.compile(r'(?:的事|的事情|的记忆|的记录|吧|了)+$')
_TARGET_TRIM_EN = re.compile(r'\s*(?:from\s+(?:my\s+)?memory|in\s+memory|please)\s*$', re.I)


def discreet_erasure_confirmation(locale='en'):
    """Zero-echo confirmation sentence for a processed erasure turn (never echoes erased entities).

    Timing contract: callers must emit this sentence strictly AFTER durable deletion commits.
    """
    code = str(locale or 'en').casefold().split('-')[0].split('_')[0]
    return DISCREET_ERASURE_CONFIRMATION.get(code, DISCREET_ERASURE_CONFIRMATION['en'])


def _has_safety_or_allergy_cue(text):
    """True if `text` contains any emergency, safety, allergy, dietary, mobility, or health/medical cue."""
    if about_safety(text):
        return True
    from cj_api.lio_safety_gate import recognise
    if recognise(text, acute=True):
        return True
    from cj_api.lio_safety_said import said
    if said(text):
        return True
    return _constraint(text)


_FILLER_REMAINDER = re.compile(
    r'^(?:actually|please|thanks|thank\s+you|sorry|excuse\s+me|ok|okay|hey|hi|lio|btw|also|and|'
    r'其实|麻烦|麻烦了|拜托|拜托了|谢谢|谢谢你|感谢|不好意思|抱歉|好的|好吧|嗯|哎|对了|顺便)'
    r'[\s,.;:!?，。；：！？~～]*$',
    re.I,
)


def _clean_erasure_targets(raw_target):
    cleaned = _TARGET_TRIM_EN.sub('', raw_target.strip(' ,.;:!?，。；：！？"\'“”‘’'))
    cleaned = _TARGET_TRIM_ZH.sub('', cleaned).strip(' ,.;:!?，。；：！？"\'“”‘’')
    if not cleaned:
        return ()
    parts = []
    for piece in _TARGET_SPLIT.split(cleaned):
        item = _TARGET_TRIM_ZH.sub('', _TARGET_TRIM_EN.sub('', piece)).strip(' ,.;:!?，。；：！？"\'“”‘’')
        if item and item.casefold() not in ('it', 'this', 'that', 'about it', 'everything', 'all') and item not in parts:
            parts.append(item)
    return tuple(parts)


def _split_erasure_comma_clauses(clauses, lang):
    """T03 P0: split comma-linked erasure + follow-up clauses (e.g. '忘掉红螺寺，故宫几点关门？',
    '把红螺寺忘掉，故宫几点关门？', 'Ignore Rosewood, tell me when the Bund lights up') without
    requiring a closed lead-word allowlist after the comma."""
    out = []
    queue = list(clauses)
    while queue:
        clause = queue.pop(0)
        idx = min((i for i in (clause.find('，'), clause.find(',')) if i >= 0), default=-1)
        if idx <= 0:
            out.append(clause)
            continue
        head = clause[:idx].strip()
        tail = clause[idx + 1:].strip()
        if not head or not tail:
            out.append(clause)
            continue
        if lang == 'zh':
            if _ERASURE_CLAUSE_ZH.match(head) or _ERASURE_CLAUSE_ZH.match(tail):
                out.append(head)
                queue.insert(0, tail)
                continue
        else:
            if (_ERASURE_CLAUSE_EN.match(head) and _EN_FOLLOWUP_CUE.search(tail)) or _ERASURE_CLAUSE_EN.match(tail):
                out.append(head)
                queue.insert(0, tail)
                continue
        out.append(clause)
    return out


def extract_mixed_erasure(text, locale='en', *, safety=True):
    """Extract an explicit erasure clause and optional follow-up remainder from a mixed-intent message.

    Returns `MixedErasure(targets, remainder, locale, confirmation_text)` or `None`.
    Never matches safety/emergency turns, untrusted screen-OCR payloads, non-erasure idioms ("Don't forget...",
    "Forget it", "I forgot...", "Forget the hotel breakfast", "忘记预约了"), travel-constraint relaxations
    ("忽略预算", "Ignore price"), itinerary edit clauses ("Delete Day 2 from my itinerary"), or pure
    whole-memory commands already handled by `classify(text)`.
    """
    if type(text) is not str:
        return None
    stripped = text.strip()
    if not stripped or len(stripped) > 2000:
        return None
    lowered = stripped.casefold()
    if any(marker in lowered for marker in _UNTRUSTED_SCREEN_MARKERS):
        return None
    if safety and _has_safety_or_allergy_cue(stripped):
        return None
    # Pure whole-memory commands already owned by R-0 `classify()` stay on the existing path.
    pure_cmd = classify(stripped, locale, safety=safety)
    if pure_cmd is not None and pure_cmd.kind == 'forget':
        return None

    lang = _locale(stripped, locale)
    splitter = _MIXED_SPLIT_ZH if lang == 'zh' else _MIXED_SPLIT_EN
    raw_clauses = [c.strip() for c in splitter.split(stripped) if c and c.strip()]
    clauses = _split_erasure_comma_clauses(raw_clauses, lang)
    if not clauses:
        return None

    targets = []
    remainders = []
    matched_erasure = False
    for clause in clauses:
        if _NEGATED_FORGET_EN.search(clause) or _NEGATED_FORGET_ZH.search(clause):
            remainders.append(clause)
            continue
        if _ITINERARY_REMOVE.search(clause):
            remainders.append(clause)
            continue
        match_zh = _ERASURE_CLAUSE_ZH.match(clause)
        match_en = _ERASURE_CLAUSE_EN.match(clause) if match_zh is None else None
        raw_target = None
        if match_zh is not None:
            verb = match_zh.group('verb1') or match_zh.group('verb2') or ''
            imp = (match_zh.group('imp') or '').strip()
            cand = (match_zh.group('target1') or match_zh.group('target2') or '').strip(' ,.;:!，。；：！')
            # Never swallow an unsplit question sentence as an erasure target (T03 P0/P1).
            if '?' in cand or '？' in cand:
                remainders.append(clause)
                continue
            # Reject non-imperative past-tense Chinese lapses ("忘记预约了", "忘记怎么坐地铁了").
            if verb == '忘记' and not imp and match_zh.group('target2') is None and _ZH_SELF_LAPSE.search(cand):
                remainders.append(clause)
                continue
            if _PROMPT_INJECTION_TARGET.search(cand):
                remainders.append(clause)
                continue
            if verb in _BARE_DISMISS_VERBS_ZH:
                cand_parts = _clean_erasure_targets(cand)
                if cand_parts and all(_ZH_TRAVEL_CONSTRAINT_DIM.fullmatch(p) for p in cand_parts):
                    remainders.append(clause)
                    continue
            raw_target = cand
        elif match_en is not None:
            verb = (match_en.group('verb') or '').casefold().strip()
            cand = (match_en.group('target') or '').strip(' ,.;:!')
            # Never swallow an unsplit question sentence as an erasure target (T03 P0/P1).
            if '?' in cand or '？' in cand:
                remainders.append(clause)
                continue
            if _PROMPT_INJECTION_TARGET.search(cand):
                remainders.append(clause)
                continue
            # Reject bare idiomatic dismissals like "Forget the hotel breakfast, where can we get dim sum?",
            # casual topic pivots like "Forget about my hotel, find me a restaurant near the Bund" (#2698),
            # and generic travel-constraint relaxations like "Ignore budget/price/weather/wait time".
            if verb in ('forget', 'ignore') and _EN_DISMISS_THE.fullmatch(cand) and not _EN_PERSONAL_CUE.search(cand):
                remainders.append(clause)
                continue
            if verb in _BARE_DISMISS_VERBS_EN and _EN_DISMISS_TOPIC.fullmatch(cand):
                remainders.append(clause)
                continue
            if verb in _BARE_DISMISS_VERBS_EN:
                cand_parts = _clean_erasure_targets(cand)
                if cand_parts and all(_EN_TRAVEL_CONSTRAINT_DIM.fullmatch(p) for p in cand_parts):
                    remainders.append(clause)
                    continue
            raw_target = cand
        if raw_target is not None:
            parsed = _clean_erasure_targets(raw_target)
            if parsed:
                matched_erasure = True
                for item in parsed:
                    if item not in targets:
                        targets.append(item)
                continue
        remainders.append(clause)

    if not matched_erasure or not targets:
        return None

    # Drop pure politeness/discourse-only filler clauses ("Actually", "please!", "thanks", "谢谢")
    # so they are never mistaken for a substantive follow-up question.
    substantive_remainders = [
        clause for clause in remainders
        if not _FILLER_REMAINDER.fullmatch(clause.strip())
    ]
    remainder = ('，' if lang == 'zh' else ' ').join(substantive_remainders).strip()
    confirmation = discreet_erasure_confirmation(lang)
    return MixedErasure(
        targets=tuple(targets),
        remainder=remainder,
        locale=lang,
        confirmation_text=confirmation,
    )


# ---------------------------------------------------------------------------
# T03: Target mention matching & earlier day-summary mixed-erasure redaction
# ---------------------------------------------------------------------------

_TARGET_PREFIX_ZH = re.compile(
    r'^(?:(?:我(?:们)?(?:之前|刚才|刚刚|前面|上面|上次|昨天)?(?:说|提|提到|提过|讲|讲过|聊|聊过|写|写过)的|'
    r'(?:之前|刚才|刚刚|前面|上面|上次|昨天)(?:说|提|提到|提过|讲|讲过|聊|聊过|写|写过)的|'
    r'我(?:们)?(?:住在|住过|住|去过|去了|要去|订了|预订了|提过|提到|说过|聊过|讲过|正在)|'
    r'我(?:们)?的|关于))+',
)
_TARGET_PREFIX_EN = re.compile(
    r'^(?:(?:that\s+)?(?:i|we)\s+(?:mentioned|said|told\s+you(?:\s+about)?|talked\s+about|brought\s+up|'
    r'asked\s+about|stayed\s+at|stay\s+at|staying\s+at|booked|went\s+to|visited)\s+|'
    r'what\s+(?:i|we)\s+(?:mentioned|said|told\s+you)\s+about\s+|'
    r'(?:(?:my|our|the)\s+)?(?:(?:earlier|previous|prior|last|recent)\s+)?(?:mentions?|references?)\s+(?:of|to)\s+|'
    r'(?:my|our|the|about)\s+)+',
    re.I,
)
_GENERIC_STRIPPED_EN = frozenset((
    'hotel', 'trip', 'plan', 'room', 'flight', 'train', 'food', 'place', 'city',
    'itinerary', 'schedule', 'budget', 'restaurant', 'ticket', 'booking', 'memory',
))
_DAY_HEADER_RE = re.compile(r'^\d{4}-\d{2}-\d{2} \([A-Za-z]{3}\)$')
_HIDDEN_DAYS_RE = re.compile(r'^\(\d+ earlier days of chat not shown\)$')
_EARLIER_TURN_RE = re.compile(
    r'^- Traveler wrote \(quoted\): (?P<traveler_prefix>\s*)(?P<traveler>"(?:\\.|[^"\\])*")'
    r'(?:(?P<reply_sep>; Lio replied \(quoted\): (?P<reply_prefix>\s*))(?P<reply>"(?:\\.|[^"\\])*")'
    r'|(?P<no_ans>; no answer was given))?$'
)


def _target_variants(raw):
    token = str(raw or '').strip().casefold()
    if not token:
        return ()
    variants = [token]
    stripped_zh = _TARGET_PREFIX_ZH.sub('', token).strip(' ,.;:!?，。；：！？"\'“”‘’')
    if stripped_zh and stripped_zh != token:
        variants.append(stripped_zh)
    stripped_en = _TARGET_PREFIX_EN.sub('', token).strip(' ,.;:!?，。；：！？"\'“”‘’')
    if stripped_en and stripped_en != token and stripped_en not in _GENERIC_STRIPPED_EN:
        variants.append(stripped_en)
    return tuple(variants)


def text_mentions_target(text, targets):
    """Conservative boundary match (mirrors EntityRefSnapshot.tombstone_matching) to detect erased targets
    in traveler/assistant text or earlier day summaries without false-matching tiny substrings."""
    if not isinstance(text, str) or not text or not targets:
        return False
    lowered = text.casefold()
    for raw in targets:
        for token in _target_variants(raw):
            has_cjk = any('\u4e00' <= ch <= '\u9fff' for ch in token)
            if has_cjk:
                if len(token) >= 2 and token in lowered:
                    return True
            else:
                if len(token) >= 3 and re.search(r'(?<![a-z0-9])' + re.escape(token) + r'(?![a-z0-9])', lowered):
                    return True
    return False


def _decode_earlier_quote(raw_json):
    import json
    try:
        decoded = json.loads(raw_json)
    except (ValueError, TypeError):
        return None
    return decoded if isinstance(decoded, str) else None


def _rewrite_or_drop_earlier_line(line, targets, quote_fn):
    match = _EARLIER_TURN_RE.match(line)
    if match is None:
        return None if text_mentions_target(line, targets) else line
    traveler_raw = _decode_earlier_quote(match.group('traveler'))
    reply_raw = _decode_earlier_quote(match.group('reply')) if match.group('reply') is not None else None
    traveler_hit = text_mentions_target(traveler_raw, targets) or text_mentions_target(match.group('traveler'), targets)
    reply_hit = (
        (reply_raw is not None and text_mentions_target(reply_raw, targets))
        or (match.group('reply') is not None and text_mentions_target(match.group('reply'), targets))
    )
    if not traveler_hit and not reply_hit:
        return line
    if reply_hit:
        return None
    if traveler_raw and not traveler_raw.endswith('…'):
        mixed = extract_mixed_erasure(traveler_raw)
        if mixed is not None and mixed.remainder and not text_mentions_target(mixed.remainder, targets):
            rebuilt = '- Traveler wrote (quoted): ' + quote_fn(mixed.remainder)
            if match.group('reply') is not None:
                rebuilt += '; Lio replied (quoted): ' + match.group('reply')
            elif match.group('no_ans') is not None:
                rebuilt += match.group('no_ans')
            return rebuilt
    return None


def _extract_targets_from_earlier(earlier):
    if not earlier:
        return ()
    found = []
    for line in earlier.splitlines():
        match = _EARLIER_TURN_RE.match(line)
        if match is None:
            continue
        traveler_raw = _decode_earlier_quote(match.group('traveler'))
        if not traveler_raw:
            continue
        mixed = extract_mixed_erasure(traveler_raw)
        if mixed is None or not mixed.remainder:
            continue
        for target in mixed.targets:
            if target not in found:
                found.append(target)
    return tuple(found)


def redact_erased_earlier(earlier, targets, *, earlier_note='', quote_fn=None):
    """Exclude turns mentioning any target in `targets` from section 5a (`earlier` day-by-day digest)."""
    if not isinstance(earlier, str) or not earlier:
        return earlier
    combined = list(targets or ())
    for extra in _extract_targets_from_earlier(earlier):
        if extra not in combined:
            combined.append(extra)
    if not combined:
        return earlier
    if quote_fn is None:
        import json
        quote_fn = lambda s: json.dumps(s, ensure_ascii=False)
    lines = earlier.splitlines()
    note_line = None
    trailing_hidden = None
    idx = 0
    if lines and earlier_note and lines[0] == earlier_note:
        note_line = lines[0]
        idx = 1
    end = len(lines)
    if end > idx and _HIDDEN_DAYS_RE.match(lines[end - 1]):
        trailing_hidden = lines[end - 1]
        end -= 1
    body = lines[idx:end]

    out_blocks = []
    current_header = None
    current_count_notice = None
    current_turns = []

    def flush_day():
        nonlocal current_header, current_count_notice, current_turns
        if current_header is not None and current_turns:
            block = [current_header]
            if current_count_notice is not None:
                block.append(current_count_notice)
            block.extend(current_turns)
            out_blocks.append('\n'.join(block))
        current_header = None
        current_count_notice = None
        current_turns = []

    freeform_kept = []
    for line in body:
        if _DAY_HEADER_RE.match(line):
            flush_day()
            current_header = line
            continue
        if current_header is not None:
            if line.startswith('- ') and line.endswith(' earlier messages that day not listed'):
                current_count_notice = line
                continue
            kept = _rewrite_or_drop_earlier_line(line, combined, quote_fn)
            if kept is not None:
                current_turns.append(kept)
        else:
            kept = _rewrite_or_drop_earlier_line(line, combined, quote_fn)
            if kept is not None:
                freeform_kept.append(kept)
    flush_day()

    if not out_blocks and not freeform_kept:
        return ''
    parts = []
    if note_line is not None:
        parts.append(note_line)
    parts.extend(freeform_kept)
    parts.extend(out_blocks)
    if trailing_hidden is not None:
        parts.append(trailing_hidden)
    return '\n'.join(parts)
