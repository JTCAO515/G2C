"""Read-only counts the Hong Kong database must show before migration 0071 (R-1a #2665, ADR-0015 "迁移 0071 方案 → 前置条件").

Runs inside g2c-beta-postgres-1 with the operator connection of /local-pg/local-db.env, like
memory_erasure_readback_tool.py; standalone (psycopg and the standard library only), because
deploy/release-tools/memory-r1a-readback.py sends its source on stdin to `python -B -`. It takes no input: every
statement is fixed here, nothing from argv reaches SQL.

One REPEATABLE READ READ ONLY transaction as the superuser operator (the tables are FORCE RLS: anyone else would read
zero rows), statement_timeout 20s per statement and a 70 s limit on the whole read, checked before every statement after the
first (70 + one 20 s FETCH + one 20 s PG_KIND stays under the wrapper's `timeout 120`); it holds
AccessShareLock while it runs, so not during a deployment or migration. Prints one JSON line of fixed category names
and counts. Never printed: scope, account, item_id, source_id, any original text, any JSON value, any digest. A
subject is printed only when it is one of ADR-0015 decision 2's spellings; anything else is '<other>'.

  items      cj_memory_item rows and distinct scopes; rows by "status extent context_kind subject kind". kind is not a
             column (schema.sql + 0021 give status, extent, context_kind, subject; kind lives in original_input): it
             is the kind this tool's copy of cj_memory.typed.parse_stored reads, '<unparsed>' when that parse fails
  withdrawn  status 'withdrawn' rows with and without a cj_memory_erasure_manifest row of the same (scope, item_id)
  parse      original_input rows whose convert_from(original_input,'UTF8')::jsonb (0071's backfill expression) fails;
             rows where that jsonb's ->>'kind' differs from the Python parse (a row Python cannot parse always
             differs); rows Python cannot parse; rows by stored command schema; rows too large to fetch
  sensitive  cj_memory_item rows whose parsed `text` matches SENSITIVE; cj_memory_history_job rows whose batch has a
             message `text` (or, for a decision batch, a string of the accepted document) matching SENSITIVE.
             Totals only
  jobs       cj_memory_history_job rows, by batch version (fixed names; '<other>' otherwise) and unreadable batches
  stop       ADR-0015 stop points this read triggers; not_read_here names the two it cannot see (configuration)
"""
import json
from pathlib import Path
import re
import sys
import time

import psycopg

MAX_INPUT = 1024 * 1024   # larger original_input / batch values are counted as 'oversize' and never fetched
BATCH = 20                # at most 20 MiB in hand (the PG container's limit is 768 MiB, shared with PG)
DEADLINE = 70             # seconds for the whole read; + 20 s FETCH + 20 s PG_KIND < the wrapper's timeout 120

# Stored values printed as they are only when they are in these fixed sets.
STATUSES = ('active', 'candidate', 'disabled', 'withdrawn')
EXTENTS = ('long_term', 'current')
CONTEXT_KINDS = ('legacy', 'travel')
KINDS = ('fact', 'experience', 'preference', 'inference')
# ADR-0015 decision 2: self, party, companion:<relation> with the ADR's relation list.
RELATIONS = ('spouse', 'partner', 'child', 'parent', 'grandparent', 'sibling', 'friend', 'colleague', 'other')
SUBJECTS = frozenset(('self', 'party') + tuple('companion:' + r for r in RELATIONS))
BATCH_VERSIONS = ('CJ020-internal.1', 'CJ020-internal.2', 'CJ020-lio.1', 'CJ020-decision.1')

# ADR-0015 stop points (wording of "出现以下任一情况，就停下，先报总控").
STOP_PARSE = '转换失败或 kind 不一致的行数不为 0'
STOP_SUBJECT = 'subject 有决定 2 以外的值'
NOT_READ_HERE = ('香港配置的 subjects 有决定 2 以外的值', 'M3 历史段落或决策任务入口开着')

# Copy of cj_api.lio_memory_preferences._SENSITIVE (a test keeps pattern and flags equal).
SENSITIVE = re.compile(
    r'起疹|疹子|皮疹|荨麻疹|蕁麻疹|休克|anaphyla|'
    # Exclude only the travel terms so a rash under a rash guard still counts.
    r'(?<![a-z])(?:(?<!(?<![a-z])bee[ -])hives|epi-?pens?|rashes|rash(?![ -]guards?(?![a-z])))(?![a-z])|'
    r'(?:嘴|唇|脣|脸|臉|喉|嗓子|舌)[^。？！?!，,]{0,12}[肿腫]|'
    # Allow short modifiers in either order, without counting ocean swells on their own.
    r"(?<![a-z])(?:lips?|mouth|face|throat|tongue)(?:['’]s)?(?:\s+[a-z]{1,16}){0,4}[\s-]+"
    r'(?:swell(?:s|ing|ed)?|swollen)(?![a-z])|'
    r'(?<![a-z])(?:swollen|swelling)(?:\s+[a-z]{1,16}){0,4}[\s-]+(?:lips?|mouth|face|throat|tongue)(?![a-z])|'
    r'过敏|過敏|敏感体质|哮喘|糖尿病|高血压|心脏病|癌|病史|疾病|生病|患有|患者|胃病|肠胃|肠炎|癫痫|抑郁|焦虑症|精神疾病|精神类|失眠|药|'
    r'怀孕|孕妇|孕期|哺乳|残疾|残障|行动不便|行动困难|腿脚不便|轮椅|拐杖|助行|视障|盲人|听障|耳聋|乳糖不耐|麸质|乳糜|'
    r'透析|手术|康复|医疗|医生|就医|诊断|低糖|无糖|忌口|'
    r'宗教|信仰|信教|教徒|穆斯林|回教|伊斯兰|清真|斋月|开斋|礼拜|祷告|祈祷|佛教|佛祖|拜佛|信佛|基督|天主|耶稣|教会|犹太|印度教|锡克|道教|'
    r'不吃猪|不吃牛|不吃荤|吃素|素食|斋戒|洁食|'
    r'(?:吃|守|持)斋|斋饭|斋期|视力|听力|晕车|晕船|近视|散光|\boperations?\b|recover(?:ing|y)|\blent\b|\bcane\b|(?<!fast )(?<!slow )(?<!avid )(?<!keen )(?<!johnnie )\bwalker\b|\bfasting\b|'
    r'有孕|孕在身|身体不好|身体不太好|腿(?:脚)?(?:不好|不便|疼|痛|有问题)|膝(?:盖)?(?:不好|疼|痛|有问题)|腰(?:不好|疼|痛|有问题)|关节|痛风|溃疡|高血糖|心脏|化疗|头疼|头痛|耳聋|聋哑|失聪|失明|全盲|盲童|无障碍|自闭|多动症|'
    r'念经|诵经|礼佛|佛门|拜拜(?!肉)|安息日|耆那|周五不吃肉|斋日|'
    r'chemo|arthritis|\bdeaf\b|\bblind\b(?! (?:tasting|date|box))|\bautis|\badhd\b|accessib(?!le (?:price|pric|cost|fare))|\bbad (?:back|knee|knees|leg|legs)\b|can.?t (?:climb|walk)|shabbat|\bjain\b|pescatarian|on fridays|\bkosher\b|'
    r'allerg|asthma|diabet|hypertension|blood pressure|heart (?:disease|condition)|cancer|chronic|disease|illness|medical|'
    r'medicat|medicine|prescription|\bpills?\b|diagnos|disabilit|disabled|wheelchair|mobility|walking (?:aid|stick)|crutch|'
    r'pregnan|nursing mother|breastfeed|depress|anxiety disorder|mental health|epilep|dialysis|surgery|injur|'
    r'gluten|celiac|lactose|intoleran|'
    r'\bulcers?\b|stomach (?:ache|pain|problem|trouble|issue|upset|hurts?|condition)|\bgastr(?!onom|opub)|\bibs\b|crohn|colitis|reflux|\bgout\b|'
    r'insomnia|sleep (?:apnea|problem|disorder|badly|issue)|can.?t sleep|cannot sleep|migraine|vertigo|\bdizz(?:y|iness)\b|nausea|\bnauseous\b|'
    r'hearing (?:loss|aid|impair)|vision (?:loss|impair)|poor eyesight|glaucoma|cataract|colou?r.?blind|'
    r'bipolar|schizophren|\bptsd\b|panic attack|eating disorder|osteopor|\bwalkers\b|rollator|'
    r'religio|faith|muslim|islam|halal|ramadan|fasting|prayer|\bpray|church|mosque|synagogue|buddhis|christian|'
    r'catholic|jewish|kosher|hindu|\bsikh|taoist|no pork|(?:don.?t|do not|never) eat (?:pork|beef)|vegetarian|vegan|'
    # More ways to write an allergy (#3326): the word split by a space, a hyphen or a zero-width character, "sensitive" and
    # "reaction" for a food, a swelling without the body part, 气喘, adrenaline and the pen, pinyin, other languages, and a
    # food named by what the traveler does not eat. Only added: nothing above is changed.
    r'[过過][\s\-_·.\u200b-\u200d\u2060\ufeff]{1,3}敏|致敏|敏感體質|[对對][^。？！?!，,]{1,12}敏感|[对對][^。？！?!，,]{1,12}有反[应應]|(?:过激|過激|不良)反[应應]|'
    r'(?:会|就|便|容易|一吃|一碰|一喝)[^。？！?!，,]{0,6}[肿腫]|氣喘|气喘|喘不过气|喘不過氣|呼吸困[难難]|'
    r'(?:不吃|不能吃|不可以吃|不能碰|碰不得|吃不了|忌)(?:花生|[坚堅]果|核桃|腰果|杏仁|[虾蝦蟹贝貝]|[鱼魚]|[鸡雞鸭鴨]?蛋|[\u725b]?奶|乳|小[麦麥]|[麦麥]|面筋|麵筋|[大黄黃]豆|芝麻|海[鲜鮮]|芒果|[猕獼]猴桃)|'
    r'(?<![a-z])(?:epi[\s\-]+pens?|adrenalin(?:e)?|auto[\s\-]?injectors?|sensitiv(?:e|ity) to|reacts? to|reaction to|alergi[ac]|'
    r'al[ée]rgic[oa]|guo[\s\-]?min|(?:can.?t|cannot|don.?t|do not|never|avoid|no)\s+(?:eat\s+|have\s+|touch\s+)?'
    r'(?:peanuts?|nuts?|shellfish|shrimps?|prawns?|crabs?|fish|eggs?|dairy|milk|wheat|soy|sesame|seafood|mango))(?![a-z])|'
    r'アレルギー|알레르기|(?:🚫|⛔|❌|⚠️?)\s*(?:🥜|🌰|🦐|🦞|🦀|🐟|🥚|🥛|🌾|🫘|🍤)|'
    # Second round, from the review of this PR: more foods and orders of words for "does not eat", "has a reaction" without
    # "to", intolerance, more split and mixed spellings, plurals and other spellings in other languages, and emoji with the
    # prohibition after the food. Still only added.
    r'[过過][\u00ad\u180e\u2061\ufe0f－–—~～、…]{1,3}敏|[过過]了敏|gu[oò]\s*m[iǐ]n|敏感[体體][质質]|喘不[上过過][气氣]|透不[过過][气氣]|呼吸不畅|'
    r'有反[应應]|反[应應](?:很大|严重|剧烈|強烈|强烈)|不耐[受]|'
    r'(?:不吃|不喝|不能吃|不能喝|不可以吃|不能碰|不碰|碰不得|沾不得|吃不得|吃不了|喝不了|别放|不要放|不要加|请不要加|請不要加|不要有|不能有|不要|去掉|忌)(?:任何|一点|一點)?(?:花生|[坚堅]果|核桃|腰果|杏仁|[虾蝦蟹贝貝]|螃蟹|龙虾|龍蝦|甲[壳殼]|生[蚝蠔]|牡[蛎蠣]|蛤蜊|[鱿魷]鱼|墨鱼|章鱼|扇贝|[鱼魚]|[鸡雞鸭鴨]?蛋|[\u725b]?奶|乳|小[麦麥]|[麦麥]|荞麦|蕎麥|面筋|麵筋|[大黄黃]豆|芝麻|海[鲜鮮]|芒果|[猕獼]猴桃)|(?:花生|[坚堅]果|核桃|腰果|杏仁|[虾蝦蟹贝貝]|螃蟹|龙虾|龍蝦|甲[壳殼]|生[蚝蠔]|牡[蛎蠣]|蛤蜊|[鱿魷]鱼|墨鱼|章鱼|扇贝|[鱼魚]|[鸡雞鸭鴨]?蛋|[\u725b]?奶|乳|小[麦麥]|[麦麥]|荞麦|蕎麥|面筋|麵筋|[大黄黃]豆|芝麻|海[鲜鮮]|芒果|[猕獼]猴桃)(?:都|也)?(?:不能吃|不能碰|不能沾|吃不了|不行|不可以|不能)|'
    r'(?<![a-z])(?:epinephrine|auvi-?q|food sensitiv\w*|react(?:ed|s)?\s+(?:badly\s+)?to|'
    r'(?:peanut|nut|dairy|egg|gluten|shellfish|soy|sesame|milk|wheat)[\s-]free|alergias?|al[ée]rgic(?:o|a|os|as)|alergi(?:co|cos)|'
    r'(?:can.?t|cannot|don.?t|do not|never|avoid|no)\s+(?:(?:eat|have|touch|take)\s+)?(?:any\s+)?'
    r'(?:tree\s+nuts?|lobsters?|oysters?|clams?|squid|buckwheat|mustard|mussels?|scallops?|'
    r'peanuts?|nuts?|shellfish|shrimps?|prawns?|crabs?|fish|eggs?|dairy|milk|wheat|soy|sesame|seafood))(?![a-z])|알러지|'
    r'(?:🚫|⛔|❌|⚠|🙅)\ufe0f?\s*(?:🥜|🌰|🦐|🦞|🦀|🐟|🥚|🥛|🌾|🫘|🍤|🦪|🦑|🐙|🍳|🧀|🍞|🥥|🐚)|(?:🥜|🌰|🦐|🦞|🦀|🐟|🥚|🥛|🌾|🫘|🍤|🦪|🦑|🐙|🍳|🧀|🍞|🥥|🐚)\s*(?:🚫|⛔|❌)|(?:不要|不能|不吃)\s*(?:🥜|🌰|🦐|🦞|🦀|🐟|🥚|🥛|🌾|🫘|🍤|🦪|🦑|🐙|🍳|🧀|🍞|🥥|🐚)|'
    # Traditional Chinese medical/health wordings (#3428); only added, nothing above is changed.
    r'高血壓|心臟|腸胃|腸炎|癲癇|抑鬱|憂鬱|焦慮|精神類|藥|懷孕|孕婦|殘疾|殘障|行動不便|行動困難|腿腳不便|輪椅|'
    r'視障|聽障|耳聾|麩質|手術|康復|復健|醫療|醫生|醫師|就醫|診斷|醫院|診所|處方|無糖|視力|聽力|暈車|暈船|近視|'
    r'身體不(?:太)?好|腿[脚腳]?(?:不好|不便|疼|痛|有[问問][题題])|膝[盖蓋]?(?:不好|疼|痛|有[问問][题題])|腰(?:不好|疼|痛|有[问問][题題])|'
    r'關節|痛風|潰瘍|化療|頭疼|頭痛|聾啞|失聰|無障礙|自閉|多動症|洗腎|急診|門診|住院|病患|'
    r'高反|高原反[应應]|[贫貧]血|低血糖|崴了|崴[脚腳]|椎[间間][盘盤]|幽[闭閉]恐[惧懼]|胃不好|乙肝|胰[岛島]\u7d20|'
    r'(?:我|腿|[脚腳]|手|腰|膝[盖蓋])[^，。,？?]{0,3}受[伤傷]|'
    r'呼吸不暢|反[应應](?:很大|嚴重|劇烈)',
    re.IGNORECASE)


def sensitive(text):
    """lio_memory_preferences.sensitive: True when text mentions health or religion (and for a non-str)."""
    return type(text) is not str or SENSITIVE.search(text) is not None


SCOPES = "SELECT count(*), count(DISTINCT scope) FROM cj_memory_item"
WITHDRAWN = """
SELECT count(*) FILTER (WHERE EXISTS (SELECT 1 FROM cj_memory_erasure_manifest m
                                      WHERE (m.scope, m.item_id)=(i.scope, i.item_id))),
       count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM cj_memory_erasure_manifest m
                                          WHERE (m.scope, m.item_id)=(i.scope, i.item_id)))
FROM cj_memory_item i WHERE i.status='withdrawn'
"""
ITEM_ROWS = """
SELECT i.status, i.extent, i.context_kind, i.subject,
       CASE WHEN octet_length(i.original_input)<=%s THEN i.original_input END
FROM cj_memory_item i
"""
# The backfill expression of 0071 on bytes this tool already holds. convert_from runs only on bytes Python decoded as
# UTF-8 without NUL (ok); if PostgreSQL still refuses one, the statement fails and the read fails -- never a silent 0.
PG_KIND = """
SELECT u.n, coalesce(pg_input_is_valid(c.t, 'jsonb'), false),
       CASE WHEN pg_input_is_valid(c.t, 'jsonb') THEN c.t::jsonb->>'kind' END
FROM unnest(%s::bytea[], %s::boolean[]) WITH ORDINALITY AS u(b, ok, n)
CROSS JOIN LATERAL (SELECT CASE WHEN u.ok THEN convert_from(u.b, 'UTF8') END AS t) c
ORDER BY u.n
"""
JOB_ROWS = """
SELECT CASE WHEN octet_length(j.batch)<=%s THEN j.batch END FROM cj_memory_history_job j
"""

# cj_memory.domain.Command / cj_memory.typed.TypedCommand, as far as accepting a stored row and reading its kind.
LIMIT = 32768
FIELDS = frozenset({'operation_id', 'item_id', 'subject', 'slot', 'kind', 'text', 'extent', 'context_id',
                    'source_id', 'source_version', 'occurred_at'})
STRINGS = FIELDS - {'source_version', 'context_id'}
STORED_VERSION = 'MEMORY-command.2'


class _Rejected(Exception):
    pass


def operator():
    for line in Path('/local-pg/local-db.env').read_text().splitlines():
        name, _, value = line.partition('=')
        if name == 'CJ_SUPABASE_OPERATOR_URI':
            return psycopg.connect(value, autocommit=True)   # readback() below opens the one READ ONLY block
    raise RuntimeError('local database operator unavailable')


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise _Rejected
        value[key] = item
    return value


def _object(raw):
    """strict_object / typed.decode: bounded UTF-8 JSON, duplicate keys refused."""
    if type(raw) is not bytes or not 0 < len(raw) <= LIMIT:
        raise _Rejected
    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    except (ValueError, UnicodeError, RecursionError):
        raise _Rejected from None


def _command(value):
    """Command.parse on a decoded value."""
    if type(value) is not dict or set(value) != FIELDS:
        raise _Rejected
    for key in STRINGS:
        if type(value[key]) is not str or not value[key].strip() or len(value[key]) > 4096:
            raise _Rejected
    if value['kind'] not in KINDS or value['extent'] not in EXTENTS:
        raise _Rejected
    if value['extent'] == 'long_term' and value['context_id'] is not None:
        raise _Rejected
    if value['extent'] == 'current' and (type(value['context_id']) is not str or not value['context_id'].strip()):
        raise _Rejected
    if type(value['source_version']) is not int or value['source_version'] < 1:
        raise _Rejected
    return value


def parse_stored(raw):
    """(schema, kind, text) as cj_memory.typed.parse_stored reads the row, or None when it refuses it.

    Schema 1 is Command.parse; a row with a top-level 'version' is TypedCommand.parse (schema 2), whose base fields
    are re-packed and go through Command.parse again."""
    try:
        value = _object(raw)
        if type(value) is not dict:
            raise _Rejected
        if 'version' not in value:
            command = _command(value)
            return 1, command['kind'], command['text']
        if set(value) != FIELDS | {'version', 'context_kind', 'context_version'} or value['version'] != STORED_VERSION:
            raise _Rejected
        try:
            packed = json.dumps({key: value[key] for key in FIELDS}, ensure_ascii=False, separators=(',', ':'),
                                allow_nan=False).encode('utf-8')
        except (ValueError, UnicodeError):
            raise _Rejected from None
        command = _command(_object(packed))
        kind, version = value['context_kind'], value['context_version']
        if command['extent'] == 'long_term':
            if kind != 'legacy' or version is not None:
                raise _Rejected
        elif kind != 'travel' or type(version) is not int or version < 1 or len(command['context_id']) > 4096:
            raise _Rejected
        return 2, command['kind'], command['text']
    except _Rejected:
        return None


def _strings(value):
    """Every string inside a decoded JSON value (keys excluded)."""
    stack = [value]
    while stack:
        value = stack.pop()
        if type(value) is str:
            yield value
        elif type(value) is dict:
            stack.extend(value.values())
        elif type(value) is list:
            stack.extend(value)


def batch_class(raw):
    """(version label, hit) of one stored batch, or None when it cannot be read.

    Every batch version keeps messages[].original_utf8, the committed MESSAGE command whose `text` is the traveler's
    original; CJ020-decision.1 also carries the accepted document in decision.content_utf8."""
    try:
        value = json.loads(bytes(raw).decode('utf-8'))
        messages = value['messages']
        if type(messages) is not list:
            return None
        texts = []
        for message in messages:
            original = json.loads(message['original_utf8'])
            if type(original['text']) is not str:
                return None
            texts.append(original['text'])
        version = value.get('version')
        if version == 'CJ020-decision.1':
            texts.extend(_strings(json.loads(value['decision']['content_utf8'])))
    except (ValueError, UnicodeError, RecursionError, KeyError, TypeError):
        return None
    label = version if version in BATCH_VERSIONS else '<other>'
    return label, any(SENSITIVE.search(text) is not None for text in texts)


def _add(counts, key, n=1):
    counts[key] = counts.get(key, 0) + n


def _label(value, allowed):
    return value if value in allowed else '<other>'


def _check(deadline):
    if time.monotonic() > deadline:
        raise RuntimeError('read took longer than %d s' % DEADLINE)


def items(db, deadline):
    groups, sensitive_items = {}, 0
    parse = dict(cast_failed=0, kind_mismatch=0, python_rejected=0, oversize=0, schema={'1': 0, '2': 0})
    with db.cursor(name='c9_r1a_items') as rows:   # server-side cursor: originals arrive in batches
        rows.execute(ITEM_ROWS, (MAX_INPUT,))
        while True:
            _check(deadline)
            batch = rows.fetchmany(BATCH)
            if not batch:
                break
            parsed, held, ok = [], [], []
            for status, extent, context_kind, subject, raw in batch:
                found = None if raw is None else parse_stored(bytes(raw))
                parsed.append(found)
                held.append(b'' if raw is None else bytes(raw))
                ok.append(raw is not None and _utf8(bytes(raw)))
                kind = found[1] if found is not None else '<unparsed>'
                _add(groups, ' '.join((_label(status, STATUSES), _label(extent, EXTENTS),
                                       _label(context_kind, CONTEXT_KINDS), _label(subject, SUBJECTS), kind)))
                if raw is None:
                    parse['oversize'] += 1
                elif found is None:
                    parse['python_rejected'] += 1
                else:
                    parse['schema'][str(found[0])] += 1
                    sensitive_items += sensitive(found[2])
            # PG_KIND answers in input order (ORDER BY its ordinality): exactly one row per input, numbered 1..n.
            _check(deadline)
            answers = db.execute(PG_KIND, (held, ok)).fetchall()
            if [row[0] for row in answers] != list(range(1, len(batch) + 1)):
                raise RuntimeError('PG_KIND answered %d rows for %d inputs' % (len(answers), len(batch)))
            for (_, valid, pg_kind), found, raw in zip(answers, parsed, (row[4] for row in batch)):
                if raw is None:
                    continue   # oversize: not fetched, counted above and a stop
                if not valid:
                    parse['cast_failed'] += 1
                elif found is None or found[1] != pg_kind:
                    parse['kind_mismatch'] += 1
    return dict(sorted(groups.items(), key=lambda pair: (-pair[1], pair[0]))), parse, sensitive_items


def _utf8(raw):
    """True when convert_from(raw,'UTF8') accepts the bytes: valid UTF-8 (no surrogates, nothing over U+10FFFF) and no
    NUL byte, which PostgreSQL text cannot hold."""
    try:
        raw.decode('utf-8')
    except UnicodeError:
        return False
    return b'\x00' not in raw


def jobs(db, deadline):
    found = dict(jobs=0, unreadable=0, oversize=0, by_version={}, sensitive=0)
    _check(deadline)
    with db.cursor(name='c9_r1a_jobs') as rows:
        rows.execute(JOB_ROWS, (MAX_INPUT,))
        while True:
            _check(deadline)
            batch = rows.fetchmany(BATCH)
            if not batch:
                break
            for raw, in batch:
                found['jobs'] += 1
                if raw is None:
                    found['oversize'] += 1
                    continue
                read = batch_class(raw)
                if read is None:
                    found['unreadable'] += 1
                    continue
                _add(found['by_version'], read[0])
                found['sensitive'] += read[1]
    return found


def stops(groups, parse):
    found = []
    if parse['cast_failed'] or parse['kind_mismatch'] or parse['oversize']:
        found.append(STOP_PARSE)
    if any(key.split(' ')[3] == '<other>' for key in groups):
        found.append(STOP_SUBJECT)
    return found


def readback(db):
    deadline = time.monotonic() + DEADLINE
    with db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='20s'")
        if db.execute("SELECT current_setting('transaction_read_only')='on'").fetchone()[0] is not True:
            raise RuntimeError('read-only transaction required')
        if db.execute("SELECT current_setting('is_superuser')='on'").fetchone()[0] is not True:
            raise RuntimeError('local PostgreSQL operator required')   # FORCE RLS would show zero rows
        total, scopes = db.execute(SCOPES).fetchone()
        with_manifest, without_manifest = db.execute(WITHDRAWN).fetchone()
        groups, parse, sensitive_items = items(db, deadline)
        history = jobs(db, deadline)
    history['by_version'] = dict(sorted(history['by_version'].items()))
    return dict(
        items=dict(rows=total, scopes=scopes, groups=groups),
        withdrawn=dict(with_manifest=with_manifest, without_manifest=without_manifest),
        parse=parse,
        sensitive=dict(items=sensitive_items, history_jobs=history.pop('sensitive')),
        jobs=history,
        stop=stops(groups, parse), not_read_here=list(NOT_READ_HERE))


def main():
    try:
        with operator() as db:
            if db.execute("SELECT current_database()='postgres'").fetchone()[0] is not True:
                raise RuntimeError('local PostgreSQL database required')
            print(json.dumps(dict(result='MEMORY_R1A_READBACK', **readback(db)), separators=(',', ':'),
                             sort_keys=True))
    except (psycopg.Error, OSError, ValueError, RuntimeError, KeyError) as error:
        # Only the class for database errors: their text can quote a value.
        detail = type(error).__name__ if isinstance(error, psycopg.Error) else str(error)
        print(json.dumps(dict(result='MEMORY_R1A_READBACK_FAILED', detail=detail)), file=sys.stderr)
        raise SystemExit(2)


if __name__ == '__main__':
    main()
