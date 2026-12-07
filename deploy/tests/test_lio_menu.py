"""MENU.1 menu explanation (#1583, M4 item 19 with entry 9): read once, explain at most twice, check every dish."""

from base64 import b64encode
import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from cj_api.lio_menu import (
    DashScopeMenu, INGREDIENTS, LINES_PER_CALL, MAX_LINES, PROMPT_VERSION, RULES, VERSION, MemoryMenuCache, MenuRequest,
    MenuService, cache_key, checked_items, image_url, menu_lines, messages_for,
)
from cj_api.plugin_tools import PluginError
from cj_api.translation import MAX_MEDIA, supplier_unavailable
from cj_usage.menu_budget import MAX_OUTPUT_TOKENS, MenuDuplicate, MenuLimit
from cj_usage.metered_exit import BudgetUnknown
from cj_usage.translation_budget import IMAGE_MODEL, TranslationLimit


JPEG = b'\xff\xd8\xff\xe0' + b'\x00' * 64
MENU = '川味小馆\n热菜\n宫保鸡丁 ￥38\n麻婆豆腐 26元\n口□□肉 ¥4?\nKung Pao Chicken\n蛋炒饭 15/份\n'


def payload(media=JPEG, request_id=None):
    return dict(version=VERSION, request_id=request_id or str(uuid4()), media=b64encode(media).decode())


def dish(i, name, **changes):
    value = dict(i=i, kind='dish', name_zh=name, name_en='Dish', summary_en='A dish.', summary_zh='一道菜。',
                 ingredients_en='Rice', ingredients_zh='米饭', method_en='Fried', method_zh='炒',
                 portion_en='One plate', portion_zh='一盘', spice=0, contains={})
    value.update(changes)
    return value


def reply(*items):
    return json.dumps(dict(items=list(items)), ensure_ascii=False)


class Reader:
    """The layout recognition: each text line becomes a row. Without ``rows`` no row has a box (the column rules
    apply); ``rows`` gives the rows as the supplier does, ``{"text", "location"}``."""

    def __init__(self, text=MENU, rows=None):
        self.rows = rows if rows is not None else [dict(text=line) for line in text.splitlines()]
        self.calls = []

    def recognize_image_layout(self, image, deadline, authorize):
        authorize()
        self.calls.append(('layout', image))
        return 'ocr-1', {'input_tokens': 1000, 'output_tokens': 200}, self.rows

    def require_safe_text(self, value):
        assert 'secret' not in value


class Model:
    def __init__(self, answer=None, finish='stop'):
        self.answer = answer
        self.finish = finish
        self.messages = []

    def generate(self, messages, reserve):
        reserve()
        self.messages.append(messages)
        lines = json.loads(messages[1]['content'])
        if self.answer is not None:
            raw = self.answer(lines) if callable(self.answer) else self.answer
        else:
            raw = reply(*(dish(row['i'], row['text']) if row['text'] != '热菜' and '□' not in row['text']
                          else dict(i=row['i'], kind='unclear' if '□' in row['text'] else 'other')
                          for row in lines))
        return f'chatcmpl-{len(self.messages)}', {'input_tokens': 900, 'output_tokens': 800}, raw, self.finish


class Budget:
    def __init__(self, admits=True, limit_at=None):
        self.admitted = admits
        self.limit_at = limit_at
        self.begun, self.finished, self.operations = [], [], []

    def admits(self, scope):
        return self.admitted

    def operation(self, scope, request, calls):
        self.operations.append(calls)
        return ('menu', request, calls)

    def begin(self, operation, stage):
        if self.limit_at == stage:
            raise MenuLimit('daily menu allowance exhausted')
        self.begun.append(stage)

    def finish(self, operation, stage, supplier, usage):
        self.finished.append(stage)


class ImageBudget:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def operation(self, scope, request, modality, units):
        return (scope, request, modality, units)

    def begin(self, operation, stage, model):
        if self.error:
            raise self.error
        self.calls.append(('begin', operation[2], operation[3], model))

    def finish(self, operation, stage, model, supplier, usage):
        self.calls.append(('finish', model))


def service(reader=None, model=None, budget=None, image=None, cache=None):
    return MenuService(reader or Reader(), model or Model(), budget or Budget(), image or ImageBudget(),
                       cache or MemoryMenuCache())


def explain(svc, body=None):
    authorized = []
    result = svc.explain('scope-a', MenuRequest.model_validate(body or payload()), lambda: authorized.append(1))
    return result, authorized


# Lines

def test_lines_take_prices_off_and_drop_lines_without_chinese():
    lines, truncated = menu_lines(MENU)
    assert [line['text'] for line in lines] == ['川味小馆', '热菜', '宫保鸡丁', '麻婆豆腐', '口□□肉 ¥4?', '蛋炒饭']
    assert [line['price'] for line in lines] == [None, None, '¥38', '26元', None, '15/份']
    assert not truncated


def test_two_dishes_on_one_line_are_split_at_prices_and_wide_gaps():
    lines, _ = menu_lines('宫保鸡丁 38 鱼香肉丝 32\n麻婆豆腐 26元 回锅肉 42元\n米饭  馒头\n夫妻 肺片 30')
    assert [(line['text'], line['price']) for line in lines] == [
        ('宫保鸡丁', '38'), ('鱼香肉丝', '32'), ('麻婆豆腐', '26元'), ('回锅肉', '42元'), ('米饭', None),
        ('馒头', None), ('夫妻 肺片', '30')]


def test_lines_that_are_only_a_price_are_kept_with_the_line_before_and_never_sent_as_dishes():
    lines, _ = menu_lines('38\n宫保鸡丁\n麻婆豆腐\n¥38\n26元\nKung Pao\n30/份\n蛋炒饭 15元')
    assert [(line['text'], line['price'], line['prices_after']) for line in lines] == [
        ('宫保鸡丁', None, []), ('麻婆豆腐', None, ['¥38', '26元', '30/份']), ('蛋炒饭', '15元', [])]
    assert [line['prices_before'] for line in lines] == [['38'], [], []]


def test_long_menus_are_cut_and_say_so():
    lines, truncated = menu_lines('\n'.join(f'菜{index}' for index in range(MAX_LINES + 5)))
    assert len(lines) == MAX_LINES and truncated
    assert MAX_LINES == 2 * LINES_PER_CALL


# Checking the model's answer

def test_a_dish_name_must_be_the_lines_own_text():
    lines = ['宫保鸡丁', '麻婆豆腐']
    checked = checked_items(reply(dish(0, '宫保 鸡丁'), dish(1, '鱼香肉丝')), lines)
    assert checked[0]['kind'] == 'dish' and checked[0]['name_zh'] == '宫保 鸡丁'
    assert checked[1] == {'kind': 'unclear'}


def test_absence_claims_are_blanked_and_ingredients_are_bounded():
    checked = checked_items(reply(dish(0, '蛋炒饭', summary_en='Peanut-free and safe for allergies.',
                                       summary_zh='不含花生。', ingredients_en='Rice, egg',
                                       contains={'egg': 'likely', 'soy': 'maybe', 'msg': 'likely'})),
                            ['蛋炒饭'])
    entry = checked[0]
    assert entry['summary_en'] == '' and entry['summary_zh'] == ''
    assert entry['ingredients_en'] == 'Rice, egg'
    assert entry['contains'] == {'egg': 'likely', 'soy': 'possible'}


@pytest.mark.parametrize('claim', ['Suitable for vegetarians.', 'A vegan classic.', 'Halal-friendly.', '素食者也可以点。',
                                   '清真做法。'])
def test_diet_labels_are_left_to_the_app(claim):
    entry = checked_items(reply(dish(0, '蛋炒饭', summary_en=claim, summary_zh=claim)), ['蛋炒饭'])[0]
    assert entry['summary_en'] == '' and entry['summary_zh'] == ''


@pytest.mark.parametrize('name,english', [('素包子', 'Vegetarian Buns'), ('清真牛肉面', 'Halal Beef Noodles'),
                                          ('素鸡', 'Vegetarian "Chicken" (Tofu Skin)')])
def test_dish_names_may_carry_diet_words_but_descriptions_may_not(name, english):
    entry = checked_items(reply(dish(0, name, name_en=english, summary_en='A vegetarian favourite.')), [name])[0]
    assert entry['kind'] == 'dish' and entry['name_en'] == english
    assert entry['summary_en'] == ''


@pytest.mark.parametrize('changes', [dict(spice=4), dict(spice='hot'), dict(spice=True), dict(contains=[]),
                                     dict(name_en=None), dict(name_zh=None)])
def test_a_dish_with_a_bad_field_becomes_unclear(changes):
    assert checked_items(reply(dish(0, '蛋炒饭', **changes)), ['蛋炒饭']) == {0: {'kind': 'unclear'}}


@pytest.mark.parametrize('raw', [
    'not json', '[]', '{"items": {}}', reply(dish(0, '蛋炒饭'), dish(0, '蛋炒饭')), reply(dish(2, '蛋炒饭')),
    reply(dict(i=0, kind='dessert')), reply(dish(0, '蛋炒饭'), dict(i=1, kind='other')),
    '{"items": [], "items": []}',
])
def test_anything_but_the_agreed_object_is_refused(raw):
    assert checked_items(raw, ['蛋炒饭']) is None


def test_the_model_sees_only_menu_text_and_the_fixed_rules():
    messages = messages_for(['宫保鸡丁', '蛋炒饭'])
    assert messages[0] == dict(role='system', content=RULES)
    assert json.loads(messages[1]['content']) == [dict(i=0, text='宫保鸡丁'), dict(i=1, text='蛋炒饭')]
    for ingredient in INGREDIENTS:
        assert ingredient in RULES
    assert '不写「安全」「不含」' in RULES
    assert '每个输入行恰好输出一项' in RULES and '酱油：soy likely、gluten likely' in RULES
    # Smoke on run -44: 夫妻肺片 came back word for word as "Husband and Wife Slices".
    assert '「夫妻肺片」写 Sliced Beef and Offal in Chili Oil' in RULES


# Requests

@pytest.mark.parametrize('body', [
    payload(media=b'GIF89a' + b'\x00' * 16),
    payload(media=b'\xff\xd8\xff' + b'\x00' * MAX_MEDIA),
    dict(payload(), version='MENU.2'),
    dict(payload(), request_id='not-a-uuid-not-a-uuid-not-a-uuid-123'),
    dict(payload(), lang='en'),
    dict(payload(), media='!!!not base64!!!'),
])
def test_requests_are_one_jpeg_or_png_photo_and_nothing_else(body):
    with pytest.raises(ValidationError):
        MenuRequest.model_validate(body)


def test_image_url_keeps_the_photo_type():
    assert image_url(b64encode(JPEG).decode()).startswith('data:image/jpeg;base64,')
    png = b'\x89PNG\r\n\x1a\n' + b'\x00' * 16
    assert image_url(b64encode(png).decode()).startswith('data:image/png;base64,')


# Service

def test_one_photo_read_one_explanation_and_prices_from_the_photo():
    reader, model, budget, image = Reader(), Model(), Budget(), ImageBudget()
    result, authorized = explain(service(reader, model, budget, image))
    assert result['version'] == VERSION and result['truncated'] is False
    assert [(item['id'], item['kind'], item.get('name_zh'), item['price_text']) for item in result['items']] == [
        ('l0', 'dish', '川味小馆', None), ('l2', 'dish', '宫保鸡丁', '¥38'), ('l3', 'dish', '麻婆豆腐', '26元'),
        ('l4', 'unclear', None, None), ('l5', 'dish', '蛋炒饭', '15/份')]
    assert [call[0] for call in reader.calls] == ['layout']
    assert image.calls == [('begin', 'image', 1, IMAGE_MODEL), ('finish', IMAGE_MODEL)]
    assert budget.operations == [1] and budget.begun == [0] and budget.finished == [0]
    assert len(model.messages) == 1 and len(authorized) >= 3
    sent = model.messages[0][1]['content']
    assert not any(price in sent for price in ('¥38', '26元', '15/份'))


# Text recognition of the run -44 smoke menu (two columns): each column's names, then that column's prices.
COLUMNS = ('测试川菜馆\n（合成菜单 · 仅供测试）\n热菜\n凉菜与主食\n宫保鸡丁\n麻婆豆腐\n鱼香肉丝\n回锅肉\n水煮鱼\n'
           '38\n26元\n32\n42元\n68\n夫妻肺片\n担担面\n蛋炒饭\n□茶鸭\n30/份\n18\n15元\n26\n'
           '米饭 2元    馒头 3元\n本菜单为合成测试图，菜品与价格均为虚构')


def columns_model():
    def answer(rows):
        def item(row):
            text = row['text']
            if any(word in text for word in ('川菜馆', '合成', '热菜', '凉菜')):
                return dict(i=row['i'], kind='other')
            return dict(i=row['i'], kind='unclear') if '□' in text else dish(row['i'], text)
        return reply(*(item(row) for row in rows))
    return Model(answer)


def test_a_column_of_prices_goes_back_to_the_column_of_names_before_it():
    model = columns_model()
    result, _ = explain(service(reader=Reader(COLUMNS), model=model))
    assert [(item['kind'], item.get('name_zh'), item['price_text']) for item in result['items']] == [
        ('dish', '宫保鸡丁', '38'), ('dish', '麻婆豆腐', '26元'), ('dish', '鱼香肉丝', '32'), ('dish', '回锅肉', '42元'),
        ('dish', '水煮鱼', '68'), ('dish', '夫妻肺片', '30/份'), ('dish', '担担面', '18'), ('dish', '蛋炒饭', '15元'),
        ('unclear', None, '26'), ('dish', '米饭', '2元'), ('dish', '馒头', '3元')]
    sent = [row['text'] for messages in model.messages for row in json.loads(messages[1]['content'])]
    assert not any(text in sent for text in ('26元', '42元', '30/份', '15元'))


@pytest.mark.parametrize('text,prices', [
    # One price line after each dish reads the same as a price printed above each dish with the first one
    # unread (or cut off by the photo's edge), so single price lines are never used.
    ('宫保鸡丁\n38\n麻婆豆腐\n26元', [None, None]),
    ('宫保鸡丁\n26\n麻婆豆腐\n15\n蛋炒饭', [None, None, None]),
    ('宫保鸡丁\n26\n麻婆豆腐\n15\n蛋炒饭\n22', [None, None, None]),
    ('热菜 1\n宫保鸡丁\n2\n麻婆豆腐\n3\n蛋炒饭', [None, None, None]),
    ('宫保鸡丁 38\n麻婆豆腐\n鱼香肉丝\n26\n32', ['38', '26', '32']),          # a line with its own price ends the column
    # Every dish without its own price must get one from a column, or the columns are doubtful.
    ('宫保鸡丁\n麻婆豆腐\n38\n26\n蛋炒饭', [None, None, None]),
    ('宫保鸡丁\n麻婆豆腐\n蛋炒饭\n38\n26', [None, None, None]),            # one price unread: which one is unknown
    ('热菜\n宫保鸡丁\n麻婆豆腐\n12\n38\n26', [None, None]),                # more prices than names
    ('宫保鸡丁 38\n麻婆豆腐\n26\n15', ['38', None]),                       # the priced line is not counted
    ('热菜\n15\n宫保鸡丁', [None]),                                        # a price after a heading is no one's
    # A number cut from a line with a dish in it is a dish number or that dish's own price, never a price line.
    ('1 宫保鸡丁\n2 麻婆豆腐\n3 蛋炒饭', [None, None, None]),
    ('01 宫保鸡丁\n02 麻婆豆腐', [None, None]),
    ('¥38 宫保鸡丁\n¥26 麻婆豆腐\n¥15 蛋炒饭', [None, None, None]),
    ('38    宫保鸡丁\n26    麻婆豆腐', [None, None]),
    # A number or price on its own line above each dish: every run matches one for one, one line too late. The
    # first one has no dish before it, so the menu's prices are not columns and none is given.
    ('1\n宫保鸡丁\n2\n麻婆豆腐\n3\n蛋炒饭', [None, None, None]),
    ('热菜\n1\n宫保鸡丁\n2\n麻婆豆腐\n3\n蛋炒饭', [None, None, None]),
    ('热菜\n①\n宫保鸡丁\n②\n麻婆豆腐', [None, None]),
    ('¥38\n宫保鸡丁\n¥26\n麻婆豆腐\n¥15\n蛋炒饭 15元', [None, None, '15元']),
    # Any run that does not match makes every column price on the menu doubtful; a dish's own price stays.
    ('宫保鸡丁\n38\n麻婆豆腐\n鱼香肉丝\n32\n回锅肉 42元', [None, None, None, '42元']),
])
def test_a_price_column_is_used_only_when_it_matches_the_names_one_for_one(text, prices):
    model = columns_model()
    result, _ = explain(service(reader=Reader(text), model=model))
    assert [item['price_text'] for item in result['items']] == prices


# Layout recognition (#1691): prices matched by where they sit on the photo, whatever order the rows are read in.
def at(text, left, top, right, bottom):
    return dict(text=text, location=[left, top, right, top, right, bottom, left, bottom])


# The run -45 two-column menu: names at x 40-200 and 340-500, prices at 220-280 and 520-580, one line every 40 px.
LEFT = (('宫保鸡丁', '38'), ('麻婆豆腐', '26元'), ('鱼香肉丝', '32'), ('回锅肉', '42元'), ('水煮鱼', '68'))
RIGHT = (('夫妻肺片', '30/份'), ('担担面', '18'), ('蛋炒饭', '15元'), ('□茶鸭', '26'))


def _cells(pairs, x, row_from=0):
    names = [at(name, x, 100 + 40 * (row_from + i), x + 160, 130 + 40 * (row_from + i)) for i, (name, _) in enumerate(pairs)]
    prices = [at(price, x + 180, 102 + 40 * (row_from + i), x + 240, 128 + 40 * (row_from + i))
              for i, (_, price) in enumerate(pairs)]
    return names, prices


def run45(order):
    head = [at('测试川菜馆', 40, 10, 400, 40), at('热菜', 40, 60, 120, 90), at('凉菜与主食', 340, 60, 480, 90)]
    left_names, left_prices = _cells(LEFT, 40)
    right_names, right_prices = _cells(RIGHT, 340)
    tail = [at('米饭 2元    馒头 3元', 40, 320, 400, 350)]
    if order == 'columns':      # second request: each column's names, then its prices
        body = left_names + left_prices + right_names + right_prices
    elif order == 'across':     # first request: across each printed line (宫保, its price, 夫妻肺片, its price ...)
        body = [row for line in zip(left_names, left_prices, right_names, right_prices) for row in line] + [
            left_names[4], left_prices[4]]
    else:                       # names across both columns, then prices across both columns
        body = [row for pair in zip(left_names, right_names) for row in pair] + left_names[4:] + [
            row for pair in zip(left_prices, right_prices) for row in pair] + left_prices[4:]
    return head + body + tail


RUN45_PRICES = {'宫保鸡丁': '38', '麻婆豆腐': '26元', '鱼香肉丝': '32', '回锅肉': '42元', '水煮鱼': '68',
                '夫妻肺片': '30/份', '担担面': '18', '蛋炒饭': '15元', '米饭': '2元', '馒头': '3元'}


@pytest.mark.parametrize('order', ['columns', 'across', 'names_across'])
def test_run_45_menu_gets_the_same_prices_in_either_recognition_order(order):
    result, _ = explain(service(reader=Reader(rows=run45(order)), model=columns_model()))
    priced = {item.get('name_zh', '□茶鸭'): item['price_text'] for item in result['items']}
    assert priced == {**RUN45_PRICES, '□茶鸭': '26'}


def test_the_interleaved_order_without_boxes_still_gives_no_column_prices():
    # Run -45's first request as plain text: a single price after each dish is never a column, so only the
    # own-line prices stay. This is what the boxes fix.
    text = '\n'.join(row['text'] for row in run45('across'))
    result, _ = explain(service(reader=Reader(text), model=columns_model()))
    assert {item.get('name_zh'): item['price_text'] for item in result['items'] if item['price_text']} == {
        '米饭': '2元', '馒头': '3元'}


@pytest.mark.parametrize('rows,prices', [
    # A price on the line below (or above) a dish is not on its line.
    ([at('宫保鸡丁', 40, 100, 200, 130), at('38', 40, 140, 100, 170)], [None]),
    # Something printed between the dish and the price: an English name, a second dish, a heading.
    ([at('宫保鸡丁', 40, 100, 200, 130), at('Kung Pao Chicken', 210, 100, 400, 130), at('38', 420, 100, 480, 130)],
     [None]),
    ([at('宫保鸡丁', 40, 100, 200, 130), at('麻婆豆腐', 220, 100, 380, 130), at('26', 400, 100, 460, 130)],
     [None, '26']),
    ([at('热菜', 40, 100, 120, 130), at('15', 140, 100, 200, 130)], []),
    # The right column's name was not read: its price must not go to the left column's dish.
    ([at('宫保鸡丁', 40, 100, 200, 130), at('38', 220, 100, 280, 130), at('26', 520, 100, 580, 130)], ['38']),
    # The left column's price was not read: the left dish gets nothing, the right dish keeps its own.
    ([at('宫保鸡丁', 40, 100, 200, 130), at('麻婆豆腐', 340, 100, 500, 130), at('26', 520, 100, 580, 130)],
     [None, '26']),
    # Two prices to the right: only the nearest one is a neighbour, and it is matched.
    ([at('宫保鸡丁', 40, 100, 200, 130), at('38', 220, 100, 280, 130), at('48', 300, 100, 360, 130)], ['38']),
    # A dish with its own printed price keeps it; the extra price beside it is no one's.
    ([at('宫保鸡丁 38', 40, 100, 240, 130), at('26', 260, 100, 320, 130)], ['38']),
    # A price cut from the dish's own row is dropped, but it is still that dish's: the price beside it is not.
    ([at('宫保鸡丁  38', 40, 100, 240, 130), at('58', 260, 100, 320, 130)], [None]),
    ([at('¥38 宫保鸡丁', 40, 100, 240, 130), at('58', 260, 100, 320, 130)], [None]),
    # A dish number in front of the name is not a price: the price beside the row is matched.
    ([at('1 宫保鸡丁', 40, 100, 240, 130), at('38', 260, 100, 320, 130)], ['38']),
    # Two dishes recognised on one row share one box: a price beside that row is not matched.
    ([at('米饭  馒头', 40, 100, 240, 130), at('3', 260, 100, 300, 130)], [None, None]),
    # Read before its dish: the order does not matter.
    ([at('38', 220, 100, 280, 130), at('宫保鸡丁', 40, 100, 200, 130)], ['38']),
    # A steeply tilted photo: the price's middle is outside the dish's height, so no match.
    ([at('宫保鸡丁', 40, 100, 200, 130), at('38', 220, 128, 280, 158)], [None]),
    # Slightly tilted: still one printed line.
    ([at('宫保鸡丁', 40, 100, 200, 130), at('38', 220, 108, 280, 136)], ['38']),
])
def test_a_price_goes_only_to_the_dish_just_left_of_it_on_its_line(rows, prices):
    result, _ = explain(service(reader=Reader(rows=rows), model=columns_model()))
    assert [item['price_text'] for item in result['items']] == prices


@pytest.mark.parametrize('location', [None, [1, 2, 3], [40, 100, 200, 100, 200, 130, 40, 130.5], [-1] * 8,
                                      [40, 130, 200, 130, 200, 100, 40, 100]])  # anticlockwise
def test_any_row_without_a_usable_box_falls_back_to_the_column_rule(location):
    rows = [dict(text='宫保鸡丁', location=[40, 100, 200, 100, 200, 130, 40, 130]),
            dict(text='麻婆豆腐', location=[40, 140, 200, 140, 200, 170, 40, 170]),
            dict(text='38', location=location), at('26元', 220, 140, 280, 170)]
    result, _ = explain(service(reader=Reader(rows=rows), model=columns_model()))
    # Column rule on the reading order: two names, then two prices.
    assert [item['price_text'] for item in result['items']] == ['38', '26元']


@pytest.mark.parametrize('rows', [None, 'text', [dict(location=[0] * 8)], [dict(text=7)], ['宫保鸡丁'],
                                  [dict(text='宫' * 2001), dict(text='宫' * 2000)]])
def test_layout_rows_that_are_not_text_are_a_supplier_error_after_the_image_is_settled(rows):
    image = ImageBudget()
    with pytest.raises(PluginError) as error:
        explain(service(reader=Reader(rows=rows if rows is not None else 'x'), image=image))
    assert (error.value.status, error.value.code) == (502, 'supplier_unavailable')
    assert image.calls == [('begin', 'image', 1, IMAGE_MODEL), ('finish', IMAGE_MODEL)]


def test_a_cached_menu_gets_its_column_of_prices_too():
    cache = MemoryMenuCache()
    explain(service(reader=Reader(COLUMNS), model=columns_model(), cache=cache))
    model = columns_model()
    result, _ = explain(service(reader=Reader(COLUMNS), model=model, cache=cache))
    # Only the unclear line is asked about again; every price still comes from the photo's text.
    assert [len(json.loads(messages[1]['content'])) for messages in model.messages] == [1]
    assert [item['price_text'] for item in result['items']] == [
        '38', '26元', '32', '42元', '68', '30/份', '18', '15元', '26', '2元', '3元']


def test_a_second_menu_with_the_same_dishes_uses_the_cache_and_no_model_call():
    cache, model = MemoryMenuCache(), Model()
    explain(service(model=model, cache=cache))
    again, budget = Model(), Budget()
    result, _ = explain(service(model=again, budget=budget, cache=cache))
    # The unclear line is never cached, so only it is asked about again.
    assert [json.loads(messages[1]['content']) for messages in again.messages] == [[dict(i=0, text='口□□肉 ¥4?')]]
    assert budget.operations == [1]
    assert [item['id'] for item in result['items']] == ['l0', 'l2', 'l3', 'l4', 'l5']
    assert cache.get(cache_key('宫保鸡丁'))['name_zh'] == '宫保鸡丁'
    assert PROMPT_VERSION == 2


def test_a_fully_cached_menu_makes_no_model_call():
    cache = MemoryMenuCache()
    reader = Reader('宫保鸡丁 38元\n蛋炒饭 15元')
    explain(service(reader=reader, cache=cache))
    model, budget = Model(), Budget()
    result, _ = explain(service(reader=Reader('宫保鸡丁 38元\n蛋炒饭 15元'), model=model, budget=budget,
                                cache=cache))
    assert model.messages == [] and budget.operations == []
    assert [item['name_zh'] for item in result['items']] == ['宫保鸡丁', '蛋炒饭']


def test_more_than_twenty_five_new_lines_take_two_calls():
    reader = Reader('\n'.join(f'菜品{index}号' for index in range(LINES_PER_CALL + 3)))
    model, budget = Model(), Budget()
    result, _ = explain(service(reader=reader, model=model, budget=budget))
    assert budget.operations == [2] and budget.begun == [0, 1]
    assert [len(json.loads(messages[1]['content'])) for messages in model.messages] == [LINES_PER_CALL, 3]
    assert len(result['items']) == LINES_PER_CALL + 3


def test_no_photo_is_read_when_today_is_used_up():
    reader = Reader()
    with pytest.raises(PluginError) as error:
        explain(service(reader=reader, budget=Budget(admits=False)))
    assert (error.value.status, error.value.code) == (429, 'quota_exceeded')
    assert reader.calls == []


def test_the_image_allowance_refuses_before_reading():
    reader = Reader()
    with pytest.raises(PluginError) as error:
        explain(service(reader=reader, image=ImageBudget(TranslationLimit('daily translation allowance exhausted'))))
    assert (error.value.status, error.value.code) == (429, 'quota_exceeded')
    assert reader.calls == []


def test_a_cut_off_answer_shows_nothing():
    with pytest.raises(PluginError) as error:
        explain(service(model=Model(finish='length')))
    assert (error.value.status, error.value.code) == (502, 'supplier_unavailable')


def test_a_refused_model_call_is_a_quota_answer():
    with pytest.raises(PluginError) as error:
        explain(service(budget=Budget(limit_at=0)))
    assert (error.value.status, error.value.code) == (429, 'quota_exceeded')


@pytest.mark.parametrize('failure,status', [(MenuDuplicate('again'), 409), (BudgetUnknown('unknown'), 503)])
def test_ledger_problems_stop_the_request(failure, status):
    class Failing(Budget):
        def begin(self, operation, stage):
            raise failure

    with pytest.raises(PluginError) as error:
        explain(service(budget=Failing()))
    assert error.value.status == status


def test_a_failed_read_is_a_supplier_error():
    class Broken(Reader):
        def recognize_image_layout(self, *args):
            raise supplier_unavailable('supplier_http', 500)

    with pytest.raises(PluginError) as error:
        explain(service(reader=Broken()))
    assert (error.value.status, error.value.code) == (502, 'supplier_unavailable')


def test_unsafe_recognised_text_is_a_supplier_error():
    class Echo(Reader):
        def require_safe_text(self, value):
            raise supplier_unavailable()

    with pytest.raises(PluginError) as error:
        explain(service(reader=Echo()))
    assert (error.value.status, error.value.code) == (502, 'supplier_unavailable')


class Connection:
    def __init__(self, reply, events, status=200):
        self.reply, self.events, self.status = reply, events, status

    def connect(self):
        self.events.append(('connect',))

    def request(self, method, path, body, headers):
        self.events.append(('send', method, path, json.loads(body), headers['Authorization']))

    def getresponse(self):
        reply, status = self.reply, self.status

        class Response:
            def read(self, limit=None):
                return json.dumps(reply).encode()

        response = Response()
        response.status = status
        return response

    def close(self):
        self.events.append(('close',))


def completion(**changes):
    value = dict(id='chatcmpl-abc', model='qwen3.8-flash',
                 choices=[dict(message=dict(content='{"items":[]}'), finish_reason='stop')],
                 usage=dict(prompt_tokens=900, completion_tokens=400, total_tokens=1300))
    value.update(changes)
    return value


def test_dashscope_request_is_flash_json_without_thinking_and_reserved_after_connect():
    events = []
    client = DashScopeMenu('sk-test', connection=lambda: Connection(completion(), events))
    result = client.generate(messages_for(['宫保鸡丁']), lambda: events.append(('reserve',)))
    assert [event[0] for event in events] == ['connect', 'reserve', 'send', 'close']
    _, method, path, body, auth = events[2]
    assert (method, path, auth) == ('POST', '/compatible-mode/v1/chat/completions', 'Bearer sk-test')
    assert body['model'] == 'qwen3.8-flash' and body['max_tokens'] == MAX_OUTPUT_TOKENS
    assert body['enable_thinking'] is False and body['response_format'] == {'type': 'json_object'}
    assert body['messages'] == messages_for(['宫保鸡丁'])
    assert result == ('chatcmpl-abc', {'input_tokens': 900, 'output_tokens': 400}, '{"items":[]}', 'stop')


def test_a_cut_off_reply_is_passed_on_as_length():
    client = DashScopeMenu('sk-test', connection=lambda: Connection(
        completion(choices=[dict(message=dict(content='{"items":['), finish_reason='length')]), []))
    assert client.generate(messages_for(['宫保鸡丁']), lambda: None)[3] == 'length'


@pytest.mark.parametrize('changes', [dict(model='qwen-plus'), dict(id='bad id!'), dict(choices=[]),
                                     dict(usage=dict(prompt_tokens=1)),
                                     dict(choices=[dict(message=dict(content='sk-test'), finish_reason='stop')]),
                                     dict(choices=[dict(message=dict(content='{}'), finish_reason='tool_calls')])])
def test_dashscope_receipts_must_match_the_request(changes):
    client = DashScopeMenu('sk-test', connection=lambda: Connection(completion(**changes), []))
    with pytest.raises(PluginError):
        client.generate(messages_for(['宫保鸡丁']), lambda: None)


def test_a_failed_http_answer_is_a_supplier_error():
    client = DashScopeMenu('sk-test', connection=lambda: Connection(completion(), [], status=500))
    with pytest.raises(PluginError) as error:
        client.generate(messages_for(['宫保鸡丁']), lambda: None)
    assert error.value.code == 'supplier_unavailable'


def test_the_key_is_required():
    with pytest.raises(ValueError):
        DashScopeMenu('')
