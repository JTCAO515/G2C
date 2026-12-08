"""MENU.1 menu explanation for Tools → Menu helper (#1583, contract contracts/api/MENU.1.md).

M4 item 19 with entry 9 (JT 2026-11-25): the App sends one menu photo. The server reads it once with entry 9's
image recognition model (its layout task, so each recognised line comes with its box on the photo), splits the
text into lines and takes printed prices off the line ends, then asks the
flash model, at most twice (15 lines a call), which lines are dishes and what each dish is: a short bilingual description,
main ingredients, method, portion, a spice level and the ingredients it may contain. Every dish name must be
a continuous part of its own recognised line, or the line becomes "unclear" (the App says: ask staff). The
model never sees the user's dietary needs, account or location: only the recognised menu text. The photo is
handled in memory only and never stored or logged. Explanations are cached by line text, language-neutral
(both languages in one call) and prompt version, holding public dish knowledge only.
Routes, the worker socket, the roster and deployment belong to deploy/hk (S line).
"""

from base64 import b64decode, b64encode
from collections import OrderedDict
import copy
from http.client import HTTPException, HTTPSConnection
import json
import re
from threading import Lock
import time
from typing import Annotated, Literal
import unicodedata
from uuid import UUID

from pydantic import Field, field_validator

from cj_strict_json import reject_duplicates
from cj_usage.menu_budget import CALLS_PER_MENU, MAX_OUTPUT_TOKENS, MODEL, MenuDuplicate, MenuLimit
from cj_usage.metered_exit import BudgetUnknown
from cj_usage.translation_budget import IMAGE_MODEL, TranslationDuplicate, TranslationLimit

from .plugin_tools import PluginError
from .taxi_tools import WireModel, _visible
from .translation import MAX_MEDIA, MAX_TEXT, TranslationError


VERSION = 'MENU.1'
ROUTE = '/v1/tools/menu/explain'
PROMPT_VERSION = 2  # 2: 夫妻肺片 example for descriptive English names (run -44 smoke)
LINES_PER_CALL = 15  # about 220 output tokens a dish: well inside MAX_OUTPUT_TOKENS
MAX_LINES = LINES_PER_CALL * CALLS_PER_MENU
MAX_LINE_LENGTH = 60
INGREDIENTS = ('pork', 'beef', 'lamb', 'poultry', 'fish', 'shellfish', 'peanut', 'tree_nut', 'egg', 'dairy',
               'gluten', 'soy', 'sesame', 'alcohol', 'coriander', 'animal_broth')
CERTAINTIES = ('likely', 'possible')
TEXT_FIELDS = ('summary', 'ingredients', 'method', 'portion')
FIELD_LIMITS = {'zh': 60, 'en': 160}
DEADLINE_SECONDS = 45
DASHSCOPE = 'dashscope.aliyuncs.com'
CHAT = '/compatible-mode/v1/chat/completions'
MAX_PROVIDER_RESPONSE = 256 * 1024
SUPPLIER_ID = re.compile(r'[A-Za-z0-9_-]{1,128}')

_CJK = re.compile(r'[一-鿿]')
# A printed price at the end of a line or segment (checked after NFKC, so ￥ is ¥): ¥38, 38元, 38/份, 12.5元/位.
_PRICE_TAIL = re.compile(r'\s*(?:¥\s*)?\d{1,4}(?:\.\d{1,2})?\s*(?:元)?\s*(?:/\s*(?:份|位|例|斤|只|个|碗|盘|杯|瓶|两|串))?\s*$')
# No guarantee that something is absent, and no diet label (vegetarian, halal): allergy and diet flags are the
# App's, from `contains` only.
_ABSENCE = re.compile(
    r'安全|不含|素食|全素|纯素|清真|无(?:花生|坚果|海鲜|虾|蟹|鱼|蛋|奶|麸质|麦|大豆|芝麻|酒|猪|牛|羊|肉|过敏)|'
    r'\b(?:safe|free of|vegetarians?|vegans?|halal|[a-z]+-free|does not contain|doesn\'t contain|contains no|'
    r'no (?:pork|beef|meat|nuts?|peanuts?|shellfish|fish|eggs?|dairy|milk|gluten|wheat|soy|sesame|alcohol))\b',
    re.IGNORECASE)

RULES = """你在帮外国游客看懂一张中文菜单。输入是菜单照片识别出的若干行，JSON 数组，每项 {"i": 行号, "text": 该行文字}。
逐行判断：
- dish：这一行是一道菜（含主食、汤、饮品）的名字；
- unclear：看起来是菜名，但字缺失或错乱，看不出是什么菜；
- other：店名、分类标题、说明文字等，不是菜。
只输出一个 JSON 对象 {"items": [...]}：每个输入行恰好输出一项，按行号顺序，不要重复同一行，不要多写。kind 为 unclear 或 other 时只写 "i" 和 "kind"。
kind 为 dish 时的字段（字数是上限，越短越好）：
- "name_zh"：该行里的菜名原文，必须是该行文字中连续的一段，不改字、不补字；一行里有几道菜时只取第一道。
- "name_en"：有通行英文名就用通行名（如 Kung Pao Chicken）；没有就用「主料 + 做法」的描述性名称，不要逐字直译（如「蚂蚁上树」写 Glass Noodles with Minced Pork，「夫妻肺片」写 Sliced Beef and Offal in Chili Oil）。不超过 50 个字符。
- "summary_en"、"summary_zh"：一句话说清是什么、什么口味（如 sweet and sour、savory、numbing）。花椒的麻（numbing / 麻）和辣是两回事，川菜要点出。名字有典故的可在这里一句带过。英文不超过 100 个字符，中文不超过 30 个字。
- "ingredients_en"、"ingredients_zh"：主要食材，用短词列出，不写句子。英文不超过 60 个字符，中文不超过 20 个字。
- "method_en"、"method_zh"：做法，一两个词，如 Stir-fried / 爆炒。
- "portion_en"、"portion_zh"：常见分量，如 Shared plate / 一盘，约 2 人份；拿不准写 null。
- "spice"：辣度 0 不辣、1 微辣、2 中辣、3 很辣，只看辣椒，不算花椒；拿不准写 null。
- "contains"：对象，只列这道菜按常见做法会用到的配料，没有的键不写。键只能从 pork, beef, lamb, poultry, fish, shellfish, peanut, tree_nut, egg, dairy, gluten, soy, sesame, alcohol, coriander, animal_broth 中选；值 "likely" 表示通常会用，"possible" 表示常作调料、油、高汤或点缀。宁可多列 possible，不要漏。shellfish 包括虾、蟹、贝类以及鱿鱼、章鱼等软体海鲜。
隐性配料要按下面的对应标出：
- 酱油：soy likely、gluten likely（酿造酱油含小麦）；大多数炒菜、红烧、凉拌都有酱油。
- 蚝油、虾皮、虾米、XO 酱：shellfish；鱼露：fish。
- 炒菜常用花生油：peanut possible；猪油：pork possible；高汤、鸡精、鸡粉：animal_broth possible，素菜也一样。
- 料酒、绍兴酒（红烧、炖、炒肉常用）：alcohol possible。
- 香油、芝麻酱、芝麻：sesame。豆瓣酱、甜面酱：soy，gluten possible。腐乳：soy。
- 面条、饺子皮、包子、面糊、勾芡：gluten；炒饭、蛋饺、面糊：egg。宫保类有的店用腰果：tree_nut possible。香菜点缀：coriander possible。
规则：按这道菜在中国常见的做法写，各店可能不同；拿不准的字段写 null，不要编造。不写价格，不写「正宗」「必点」「招牌」这类评价，不写「安全」「不含」「无××」这类保证。
完整示例（输入 {"i": 0, "text": "宫保鸡丁"}）：
{"i": 0, "kind": "dish", "name_zh": "宫保鸡丁", "name_en": "Kung Pao Chicken", "summary_en": "Diced chicken stir-fried with peanuts and dried chili; sweet, sour and a little numbing.", "summary_zh": "鸡丁与花生、干辣椒同炒，酸甜微麻。", "ingredients_en": "Chicken, peanuts, dried chili, Sichuan pepper", "ingredients_zh": "鸡肉、花生、干辣椒、花椒", "method_en": "Stir-fried", "method_zh": "爆炒", "portion_en": "Shared plate, 2 people", "portion_zh": "一盘，约 2 人份", "spice": 2, "contains": {"poultry": "likely", "peanut": "likely", "soy": "likely", "gluten": "likely", "alcohol": "possible", "tree_nut": "possible"}}"""


class MenuRequest(WireModel):
    version: Literal['MENU.1']
    request_id: Annotated[str, Field(min_length=36, max_length=36)]
    media: Annotated[str, Field(min_length=8, max_length=(MAX_MEDIA * 4) // 3 + 4)]

    @field_validator('request_id')
    @classmethod
    def valid_id(cls, value):
        if str(UUID(value)) != value.lower():
            raise ValueError('explicit request UUID required')
        return value

    @field_validator('media')
    @classmethod
    def photo(cls, value):
        image_url(value)
        return value


def image_url(media):
    """A data URL for one JPEG or PNG photo of at most MAX_MEDIA bytes, or ValueError."""
    data = b64decode(media, validate=True)
    if not 0 < len(data) <= MAX_MEDIA:
        raise ValueError('photo size')
    if data.startswith(b'\xff\xd8\xff'):
        kind = 'image/jpeg'
    elif data.startswith(b'\x89PNG\r\n\x1a\n'):
        kind = 'image/png'
    else:
        raise ValueError('JPEG or PNG photo required')
    return f'data:{kind};base64,{b64encode(data).decode("ascii")}'


def menu_lines(text):
    """`menu_rows` for plain recognised text (no boxes): the lines and whether some were cut."""
    lines, truncated, _ = menu_rows([(raw, None) for raw in text.splitlines()])
    return lines, truncated


def menu_rows(rows):
    """Recognised lines that may name a dish, whether some were cut, and every recognised row on the photo.

    `rows` are (text, box) in recognition order; box is (left, top, right, bottom) or None. Each line is
    {text, price: its own printed price or None, prices_after: the lines that were only a price and came right
    after it, row: its row's index}. Price-only lines before the first line are kept as the first line's
    `prices_before`. A price-only line is never sent to the model; see `line_prices` and `position_prices`.
    The third value describes each row for `position_prices`: {box, lines: the indexes of the lines cut from it,
    price: the price when the whole row is only a price, cut_price: a price was cut from the row and dropped}."""
    lines, leading, placed = [], [], []
    for row, (raw, box) in enumerate(rows):
        segments = _segments(unicodedata.normalize('NFKC', raw).strip())
        entry = dict(box=box, lines=[], price=None, cut_price=False)
        placed.append(entry)
        for position, line in enumerate(segments):
            if len(line) > MAX_LINE_LENGTH or not _visible(line):
                continue
            price = None
            match = _PRICE_TAIL.search(line)
            if match and re.search(r'\d', match.group(0)):
                if match.start() == 0:
                    # Only a whole recognised line can be part of a price column: a number cut from a line with
                    # a dish in it ("1 宫保鸡丁", "¥38 宫保鸡丁") is a dish number or that dish's own price.
                    if len(segments) == 1:
                        (lines[-1]['prices_after'] if lines else leading).append(line.strip())
                        entry['price'] = line.strip()
                    elif position or re.search('[¥元]', line):
                        # A price cut from after a dish ("宫保鸡丁  38") or marked as one ("¥38 宫保鸡丁") is
                        # that row's own price even though it is dropped here: no price beside the row is its.
                        entry['cut_price'] = True
                    continue
                price, line = match.group(0).strip(), line[:match.start()].strip()
            if _CJK.search(line):
                entry['lines'].append(len(lines))
                lines.append(dict(text=line, price=price, prices_before=[] if lines else leading, prices_after=[],
                                  row=row))
    return lines[:MAX_LINES], len(lines) > MAX_LINES, placed


def line_prices(lines, results):
    """Each line's printed price: its own, or one from a column of prices read after a column of names.

    Text recognition often reads a column of dish names and then that column's prices. A run of k >= 2 price-only
    lines goes, in order, to the dish or unclear lines right before it, when exactly k of them come in a row with no
    price of their own; a heading, a priced line or an earlier price run ends that row.

    A wrong price is worse than none, so the menu's price-only lines are used only if every run fits that way and
    every dish or unclear line without its own price gets one. Anything else means they are not columns of prices:
    a single price line after each dish reads the same as a price printed above each dish whose first one was
    unread or cut off by the photo's edge; a run after a heading, a priced line or nothing, or of a different
    count, is a number above each dish or a price left unread. A line's own price always stays."""
    own = [line['price'] for line in lines]
    if not any(line['prices_after'] for line in lines):
        return own
    if lines[0]['prices_before']:
        return own
    prices = list(own)
    for end, line in enumerate(lines):
        column = line['prices_after']
        if not column:
            continue
        if len(column) < 2 or results[end]['kind'] == 'other' or line['price'] is not None:
            return own
        start = end
        while (start > 0 and results[start - 1]['kind'] != 'other' and lines[start - 1]['price'] is None
               and not lines[start - 1]['prices_after']):
            start -= 1
        if end + 1 - start != len(column):
            return own
        prices[start:end + 1] = column
    if any(price is None and results[index]['kind'] != 'other' for index, price in enumerate(prices)):
        return own
    return prices


def _same_line(a, b):
    """Each box's vertical middle lies within the other's height: one printed line, even on a slightly tilted photo."""
    return a[1] <= (b[1] + b[3]) / 2 <= a[3] and b[1] <= (a[1] + a[3]) / 2 <= b[3]


def _neighbour(rows, me, step):
    """The row nearest to ``me`` on its printed line, to the right (step 1) or left (step -1), or None."""
    box = rows[me]['box']
    side = [index for index, row in enumerate(rows) if index != me and _same_line(box, row['box'])
            and (row['box'][0] + row['box'][2]) * step > (box[0] + box[2]) * step]
    if not side:
        return None
    return min(side, key=lambda index: rows[index]['box'][0]) if step > 0 else max(
        side, key=lambda index: rows[index]['box'][2])


def position_prices(lines, results, rows):
    """Each line's printed price, matched by where the text sits on the photo (#1691), or None without boxes.

    A row that is only a price goes to the dish or unclear line printed just left of it on the same line, when
    each is the other's nearest neighbour there: the dish's own row (one line, no printed price of its own) has
    the price as its nearest row to the right, and the price has the dish as its nearest row to the left. A row
    with a price cut from it (`menu_rows` drops "宫保鸡丁  38"'s 38) has a price of its own and takes none. Any
    other row in between (a heading, an English name, a priced dish, a second column) leaves both unmatched, and
    so does a price above or below a dish. This does not depend on the order recognition reads the rows in, so a
    two-column menu read across the columns still gets its prices. Every recognised row counts as a neighbour,
    including rows that are not menu lines. A wrong price is worse than none: anything unmatched stays None, and
    a line's own price always stays. Without a box for every row (an old reader, or a box that failed its
    check), returns None and the caller keeps `line_prices`."""
    if not rows or any(row['box'] is None for row in rows):
        return None
    prices = [line['price'] for line in lines]
    for index, row in enumerate(rows):
        if row['price'] is None:
            continue
        left = _neighbour(rows, index, -1)
        if (left is None or len(rows[left]['lines']) != 1 or rows[left]['cut_price']
                or _neighbour(rows, left, 1) != index):
            continue
        line = rows[left]['lines'][0]
        if line < len(lines) and lines[line]['price'] is None and results[line]['kind'] != 'other':
            prices[line] = row['price']
    return prices


def layout_rows(words, require_safe_text):
    """(text, box) for each row of the layout recognition, in its order; box None when its location fails a check.

    The text is checked as plain recognition text was (a string, at most MAX_TEXT in all, no key and no NUL);
    a reply that is not a list of rows is a supplier failure. The box is the bounding box of the row's four
    corners, which must be whole non-negative numbers going round clockwise (as translation's layout checks)."""
    if type(words) is not list:
        raise PluginError(502, 'supplier_unavailable')
    rows, total = [], 0
    for word in words:
        text = word.get('text') if type(word) is dict else None
        if type(text) is not str:
            raise PluginError(502, 'supplier_unavailable')
        total += len(text)
        if total > MAX_TEXT:
            raise PluginError(502, 'supplier_unavailable')
        try:
            text.encode('utf-8')
            require_safe_text(text)
        except (TranslationError, UnicodeError):
            raise PluginError(502, 'supplier_unavailable') from None
        rows.append((text, _box(word.get('location'))))
    return rows


def _box(location):
    if (type(location) is not list or len(location) != 8
            or any(type(c) is not int or not 0 <= c <= 100_000 for c in location)):
        return None
    corners = list(zip(location[0::2], location[1::2]))
    for a, b, c in zip(corners, corners[1:] + corners[:1], corners[2:] + corners[:2]):
        if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) <= 0:
            return None
    xs, ys = location[0::2], location[1::2]
    return (min(xs), min(ys), max(xs), max(ys))


# Two dishes recognised on one line: split at wide gaps, tabs, or a price followed by more Chinese text.
_SPLIT = re.compile(r'\s{2,}|\t|(?<=\d元)\s+|(?<=/份)\s+|(?<=\d)\s+(?=[\u4e00-\u9fff])')


def _segments(line):
    return [part.strip() for part in _SPLIT.split(line) if part.strip()]


def cache_key(line):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', line))


class MemoryMenuCache:
    """Line text → checked explanation; public dish knowledge only, never photos or user data."""

    def __init__(self, limit=5000):
        self.limit = limit
        self.values = OrderedDict()
        self.lock = Lock()

    def get(self, key):
        with self.lock:
            value = self.values.get((key, PROMPT_VERSION))
            if value is not None:
                self.values.move_to_end((key, PROMPT_VERSION))
            return copy.deepcopy(value)

    def put(self, key, value):
        with self.lock:
            self.values[(key, PROMPT_VERSION)] = copy.deepcopy(value)
            self.values.move_to_end((key, PROMPT_VERSION))
            while len(self.values) > self.limit:
                self.values.popitem(last=False)


def messages_for(lines):
    rows = [dict(i=index, text=line) for index, line in enumerate(lines)]
    return [dict(role='system', content=RULES), dict(role='user', content=json.dumps(rows, ensure_ascii=False))]


def _field(value, language, *, claims_checked=True):
    if value is None:
        return ''
    if (type(value) is not str or len(value.strip()) > FIELD_LIMITS[language] or not _visible(value)
            or claims_checked and _ABSENCE.search(unicodedata.normalize('NFKC', value))):
        return ''
    return value.strip()


def _dish(item, line):
    """A checked dish for one line, or None when the name is not the line's own text."""
    name = item.get('name_zh')
    if type(name) is not str:
        return None
    name = unicodedata.normalize('NFKC', name).strip()
    if not _CJK.search(name) or not _visible(name) or cache_key(name) not in cache_key(line):
        return None
    # A dish's name is a name, not a promise: "Vegetarian Buns" (素包子) stays readable. Descriptions are checked.
    name_en = _field(item.get('name_en'), 'en', claims_checked=False)
    if not name_en:
        return None
    spice = item.get('spice')
    if spice is not None and (type(spice) is not int or not 0 <= spice <= 3):
        return None
    contains = item.get('contains')
    if contains is None:
        contains = {}
    if type(contains) is not dict:
        return None
    # Unknown ingredients are not shown; an unclear certainty for a known one is read as "possible".
    contains = {key: value if value in CERTAINTIES else 'possible'
                for key, value in contains.items() if key in INGREDIENTS}
    dish = dict(kind='dish', name_zh=name, name_en=name_en, spice=spice, contains=contains)
    for field in TEXT_FIELDS:
        for language in ('en', 'zh'):
            dish[f'{field}_{language}'] = _field(item.get(f'{field}_{language}'), language)
    return dish


def checked_items(raw, lines):
    """Line index → checked entry for the model's JSON, or None when it is not the agreed object.

    A dish whose name is not its own line's text, or whose fields fail, becomes "unclear": the App then asks
    the user to ask staff instead of showing a guess."""
    try:
        value = json.loads(raw, object_pairs_hook=reject_duplicates(ValueError, 'duplicate menu field'))
    except (TypeError, ValueError):
        return None
    items = value.get('items') if type(value) is dict else None
    if type(items) is not list or len(items) > len(lines):
        return None
    result = {}
    for item in items:
        index = item.get('i') if type(item) is dict else None
        if type(index) is not int or not 0 <= index < len(lines) or index in result:
            return None
        kind = item.get('kind')
        if kind == 'dish':
            result[index] = _dish(item, lines[index]) or dict(kind='unclear')
        elif kind in ('unclear', 'other'):
            result[index] = dict(kind=kind)
        else:
            return None
    return result


class DashScopeMenu:
    """Minimal Beijing DashScope chat client for flash, JSON output, no thinking, bounded output."""

    def __init__(self, api_key, *, connection=None, timeout=40):
        if type(api_key) is not str or not api_key:
            raise ValueError('server-side DashScope key required')
        self._api_key = api_key
        self._connection = connection or (lambda: HTTPSConnection(DASHSCOPE, timeout=timeout))

    def generate(self, messages, reserve):
        body = json.dumps(dict(model=MODEL, messages=messages, max_tokens=MAX_OUTPUT_TOKENS, temperature=0.2,
                               response_format={'type': 'json_object'}, enable_thinking=False),
                          ensure_ascii=False).encode()
        connection = self._connection()
        try:
            if hasattr(connection, 'connect'):
                connection.connect()  # DNS and TLS first; the call is reserved only when it can be sent
            reserve()
            connection.request('POST', CHAT, body, {'Authorization': 'Bearer ' + self._api_key,
                                                    'Content-Type': 'application/json'})
            response = connection.getresponse()
            data = response.read(MAX_PROVIDER_RESPONSE + 1)
            if response.status != 200 or len(data) > MAX_PROVIDER_RESPONSE:
                raise PluginError(502, 'supplier_unavailable')
            reply = json.loads(data, object_pairs_hook=reject_duplicates(ValueError, 'duplicate DashScope field'))
            choice, = reply['choices']
            supplier, text, finish = reply['id'], choice['message']['content'], choice['finish_reason']
            usage = {'input_tokens': reply['usage']['prompt_tokens'],
                     'output_tokens': reply['usage']['completion_tokens']}
            if (reply['model'] != MODEL or type(supplier) is not str or SUPPLIER_ID.fullmatch(supplier) is None
                    or type(text) is not str or finish not in ('stop', 'length') or self._api_key in text):
                raise ValueError('unexpected receipt')
        except PluginError:
            raise
        except (KeyError, TypeError, ValueError, OSError, HTTPException):
            raise PluginError(502, 'supplier_unavailable') from None
        finally:
            connection.close()
        return supplier, usage, text, finish


def _wire(index, entry, price):
    item = dict(id=f'l{index}', kind=entry['kind'], price_text=price)
    if entry['kind'] == 'dish':
        item.update({key: value for key, value in entry.items() if key != 'kind'})
    return item


class MenuService:
    def __init__(self, reader, model, budget, image_budget, cache, *, clock=time.monotonic):
        self.reader = reader              # entry 9 image recognition (`translation.DashScopeTranslation`)
        self.model = model                # `DashScopeMenu`
        self.budget = budget              # `menu_budget.MenuBudget`
        self.image_budget = image_budget  # `translation_budget.TranslationBudget`
        self.cache = cache
        self.clock = clock

    def _read(self, scope, request, authorize, deadline):
        """Entry 9: one image recognition, recorded in the translation journal (50 images per day).

        The layout task of the same model (as translation's image layout): one call, one image, and each row
        comes with its box, so prices are matched by position (#1691). Returns the (text, box) rows."""
        operation = self.image_budget.operation(scope, UUID(request.request_id), 'image', 1)
        try:
            self.image_budget.begin(operation, 0, IMAGE_MODEL)
        except TranslationDuplicate:
            raise PluginError(409, 'request_already_used') from None
        except TranslationLimit:
            raise PluginError(429, 'quota_exceeded') from None

        def authorize_send():
            if self.clock() >= deadline:
                raise PluginError(503, 'unavailable')
            authorize()

        try:
            supplier, usage, words = self.reader.recognize_image_layout(image_url(request.media), deadline,
                                                                         authorize_send)
        except TranslationError:
            raise PluginError(502, 'supplier_unavailable') from None
        # A billed receipt is settled even when its rows then fail their checks.
        self.image_budget.finish(operation, 0, IMAGE_MODEL, supplier, usage)
        return layout_rows(words, self.reader.require_safe_text)

    def explain(self, scope, request, authorize):
        authorize()
        deadline = self.clock() + DEADLINE_SECONDS
        try:
            admitted = self.budget.admits(scope)
        except Exception:
            raise PluginError(503, 'unavailable') from None  # nothing was sent
        if not admitted:
            raise PluginError(429, 'quota_exceeded')
        try:
            lines, truncated, rows = menu_rows(self._read(scope, request, authorize, deadline))
            results, todo = {}, []
            for index, line in enumerate(lines):
                cached = self.cache.get(cache_key(line['text']))
                if cached is None:
                    todo.append(index)
                else:
                    results[index] = cached
            chunks = [todo[start:start + LINES_PER_CALL] for start in range(0, len(todo), LINES_PER_CALL)]
            if chunks:
                operation = self.budget.operation(scope, UUID(request.request_id), len(chunks))
                for stage, chunk in enumerate(chunks):
                    if self.clock() >= deadline:
                        raise PluginError(503, 'unavailable')

                    def reserve(stage=stage):
                        authorize()
                        self.budget.begin(operation, stage)

                    texts = [lines[index]['text'] for index in chunk]
                    supplier, usage, raw, finish = self.model.generate(messages_for(texts), reserve)
                    self.budget.finish(operation, stage, supplier, usage)
                    checked = checked_items(raw, texts) if finish == 'stop' else None
                    if checked is None:
                        raise PluginError(502, 'supplier_unavailable')
                    for local, index in enumerate(chunk):
                        # A line the model skipped is not shown and not cached, so a later menu asks again.
                        entry = checked.get(local, dict(kind='other'))
                        results[index] = entry
                        if local in checked and entry['kind'] != 'unclear':
                            self.cache.put(cache_key(lines[index]['text']), entry)
        except MenuDuplicate:
            raise PluginError(409, 'request_already_used') from None
        except MenuLimit:
            raise PluginError(429, 'quota_exceeded') from None
        except BudgetUnknown:
            raise PluginError(503, 'unavailable') from None
        prices = position_prices(lines, results, rows)
        if prices is None:
            prices = line_prices(lines, results)
        items = [_wire(index, results[index], prices[index]) for index in range(len(lines))
                 if results[index]['kind'] != 'other']
        authorize()
        return dict(version=VERSION, items=items, truncated=truncated)
