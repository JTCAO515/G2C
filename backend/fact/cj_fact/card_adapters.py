"""Read the five existing fact data shapes as unified fact cards (F-1, #2733).

Each reader below calls the existing module's loader (and so its shape checks), then builds cards from every
entry, expired ones included: whether a card still gives a conclusion is card.state's decision, not the loader's.
The data files and the old readers are not changed, and nothing here is used by the old chain.

review_on is the day the old chain stops serving the entry, so before it both chains agree:
- arrival rules: checked_at + review_every_days (the whole file, as lio_entry_rules uses it);
- attraction booking: checked_on + review_days;
- visitor, travel and business entries: expires_on.
hard_deadline is review_on plus the risk level's grace days (card_keys.GRACE_DAYS); an entry policy is also capped
at the day after its valid_until.
"""
from dataclasses import replace
from datetime import date, timedelta
import json
from pathlib import Path
import sys

from . import arrival, attraction, business, card_keys, travel, visitor
from .card import CardSource, FactCard
from .policy import FactFailure

ROOT = Path(__file__).resolve().parents[3]
ENTRY_HOTLINE = '12367'
_EMPTY = {'zh': (), 'en': ()}


def _pair(zh, en):
    return {'zh': tuple(zh), 'en': tuple(en)}


def _day(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise FactFailure('invalid_fact_card_date') from None


def _hard(key, review_on, *, cap=None):
    hard = review_on + timedelta(days=card_keys.GRACE_DAYS[card_keys.RISK[key.split('.')[0]]])
    return min(hard, cap) if cap is not None else hard


def _sourced(rows):
    return tuple(CardSource(row['url'], row.get('publisher'), _day(row['published']) if row.get('published') else None)
                 for row in rows)


def _urls(urls):
    return tuple(CardSource(url) for url in urls)


# Arrival rules -------------------------------------------------------------------------------------------------------

def _policy_line(policy, locale):
    days = policy['max_stay_days']
    if policy['kind'] == 'transit':
        return (f'过境免签（经中国前往第三国或地区，停留不超过 {days} 天）' if locale == 'zh' else
                f'visa-free transit (on the way to a third country or region, staying up to {days} days)')
    return f'免签入境（停留不超过 {days} 天）' if locale == 'zh' else f'visa-free entry (staying up to {days} days)'


def _period(policy, locale):
    start, end = policy['valid_from'], policy['valid_until']
    if locale == 'zh':
        return f'有效期：{start or "已生效"} 至 {end or "未定"}'
    return f'valid from {start or "now"} to {end or "no end date set"}'


def _ends(policy):
    """The first day the policy no longer holds, or None."""
    return _day(policy['valid_until']) + timedelta(days=1) if policy['valid_until'] else None


def _dated_line(policy, locale, verified_on):
    line = _policy_line(policy, locale)
    start = _day(policy['valid_from']) if policy['valid_from'] else None
    if start is not None and start > verified_on:
        line += f'，自 {start.isoformat()} 起' if locale == 'zh' else f', from {start.isoformat()}'
    if policy['valid_until']:
        line += f'，至 {policy["valid_until"]}' if locale == 'zh' else f', until {policy["valid_until"]}'
    return line


_TRANSIT_ONLY = ('上面是过境政策，只适用于经中国前往第三国或地区，不能用来判断单纯来华旅游要不要签证。',
                 'These are transit rules for travellers going on to a third country or region; they do not tell '
                 'whether a visit to China alone needs a visa.')


def from_arrival(rules=None):
    rules = arrival.load_rules() if rules is None else rules
    review_on = arrival.review_due(rules)
    official = _sourced(rules['official_fallback'])
    policies = {row['id']: row for row in rules['policies']}
    cards = []
    for policy in rules['policies']:
        checked, cap = _day(policy['checked_at']), _ends(policy)
        if cap is not None and cap <= checked:
            continue  # already over when it was checked: no card, as entry_reply lists only policies in force
        key = card_keys.policy_key(policy)
        listed_rows = [row for row in rules['countries'] if policy['id'] in row['policies']]
        listed = [row['name'] for row in listed_rows]
        title = _policy_line(policy, 'zh')[:-1] + f'，名单 {len(listed)} 国）', \
            (_policy_line(policy, 'en')[:-1] + f', {len(listed)} countries listed)').capitalize()
        cards.append(FactCard(
            key, f'arrival:policy:{policy["id"]}', {'zh': title[0], 'en': title[1]},
            dict(policy['summary']),
            _pair([_period(policy, 'zh'), f'最长停留 {policy["max_stay_days"]} 天'],
                  [_period(policy, 'en').capitalize(), f'stay of up to {policy["max_stay_days"]} days']),
            _pair([policy['not_covered']['zh']], [policy['not_covered']['en']]),
            _pair(['适用国家：' + '、'.join(name['zh'] for name in listed)],
                  ['Countries: ' + ', '.join(name['en'] for name in listed)]),
            _pair(['名单外国家是否适用'], ['whether it applies to a country not on the list']),
            _sourced(policy['sources']), official, ENTRY_HOTLINE, checked, None,
            min(review_on, cap) if cap else review_on, _hard(key, review_on, cap=cap),
            countries=tuple(row['code'] for row in listed_rows)))
    for country in rules['countries']:
        key = card_keys.check(f'entry.country.{country["code"].lower()}')
        checked = _day(country['checked_at'])
        # Policies already over when the country was checked are left out; one that ends later ends the card too,
        # and one that starts later is listed with its start day.
        own = [policies[name] for name in country['policies'] if name in policies
               and (_ends(policies[name]) is None or _ends(policies[name]) > checked)]
        ends = [_ends(row) for row in own if _ends(row) is not None]
        country_review = min([review_on, *ends])
        zh = [_dated_line(row, 'zh', checked) for row in own]
        en = [_dated_line(row, 'en', checked) for row in own]
        otherwise = country['otherwise']
        exceptions_zh, exceptions_en = [], []
        if own and all(row['kind'] == 'transit' for row in own):
            exceptions_zh.append(_TRANSIT_ONLY[0]); exceptions_en.append(_TRANSIT_ONLY[1])
        if otherwise == 'visa_required':
            exceptions_zh.append('不符合以上条件的，需要在出发前办好签证。')
            exceptions_en.append('If none of these apply, get a visa before you travel.')
        unknown = (_pair(['其他情况（不符合以上政策时要不要签证）'], ['anything else (whether a visa is needed outside these policies)'])
                   if otherwise == 'check_official' else _EMPTY)
        sources = tuple(source for row in own for source in _sourced(row['sources']))
        cards.append(FactCard(
            key, f'arrival:country:{country["code"]}',
            {'zh': f'持{country["name"]["zh"]}普通护照入境', 'en': f'Entry with an ordinary passport issued by {country["name"]["en"]}'},
            {'zh': '名单里可适用：' + '；'.join(zh) + '。' if zh else '名单里没有可适用的免签或过境政策。',
             'en': 'On the list: ' + '; '.join(en) + '.' if en else 'No visa-free or transit policy on the list applies.'},
            _pair([], []), _pair(exceptions_zh, exceptions_en),
            _pair([country['name']['zh']], [country['name']['en']]), unknown,
            sources or official, official, ENTRY_HOTLINE, checked, None,
            country_review, _hard(key, country_review), countries=(country['code'],)))
    card = rules['arrival_card']
    key = card_keys.check('entry.arrival_card')
    cards.append(FactCard(
        key, 'arrival:arrival_card', {'zh': '外国人入境卡', 'en': 'Arrival card'}, dict(card['summary']),
        _pair([], []), _pair([], []), _pair(['入境卡填报'], ['filling in the arrival card']), _EMPTY,
        _sourced(card['sources']), official, ENTRY_HOTLINE, _day(card['checked_at']), None, review_on, _hard(key, review_on)))
    return cards


# Attraction booking --------------------------------------------------------------------------------------------------

_REQUIREMENT = {
    'required': ('需要提前预约。', 'Booking ahead is required.'),
    'booking_or_on_site': ('可以提前预约，也可以现场购票。', 'You can book ahead or buy on site.'),
    'not_required': ('不需要预约。', 'No booking is needed.'),
}
_WEEKDAYS = {'monday': ('周一', 'Monday'), 'tuesday': ('周二', 'Tuesday'), 'wednesday': ('周三', 'Wednesday'),
             'thursday': ('周四', 'Thursday'), 'friday': ('周五', 'Friday'), 'saturday': ('周六', 'Saturday'),
             'sunday': ('周日', 'Sunday')}
_ISO_WEEKDAY = {name: index for index, name in enumerate(_WEEKDAYS, start=1)}


def from_attractions(doc=None):
    doc = attraction.load_rules() if doc is None else doc
    cards = []
    for rule in doc['rules']:
        key = card_keys.check('attraction.booking.' + card_keys.segment(rule['id']))
        if rule['requirement'] not in _REQUIREMENT:
            raise FactFailure('invalid_fact_card')
        zh, en, unknown_zh, unknown_en = [], [], [], []
        values = {'requirement': rule['requirement']}
        if rule['passport'] == 'accepted':
            values['passport_accepted'] = True  # 'not_stated' is unknown, never False
        for name in ('window_days', 'release_time'):
            if rule[name] is not None:
                values[name] = rule[name]
        if rule['closed_weekdays'] is not None:
            values['closed_weekdays'] = tuple(_ISO_WEEKDAY[day] for day in rule['closed_weekdays'])
        if rule['window_days'] is None:
            unknown_zh.append('提前几天开放预约'); unknown_en.append('how many days ahead booking opens')
        else:
            zh.append(f'提前 {rule["window_days"]} 天开放预约'); en.append(f'booking opens {rule["window_days"]} days ahead')
        if rule['release_time'] is None:
            unknown_zh.append('放票时间'); unknown_en.append('ticket release time')
        else:
            zh.append(f'放票时间 {rule["release_time"]}'); en.append(f'tickets released at {rule["release_time"]}')
        if rule['closed_weekdays'] is None:
            unknown_zh.append('固定闭馆日'); unknown_en.append('regular closing days')
        elif rule['closed_weekdays']:
            closed_zh = '闭馆：' + '、'.join(_WEEKDAYS[day][0] for day in rule['closed_weekdays'])
            closed_en = 'closed on ' + ', '.join(_WEEKDAYS[day][1] for day in rule['closed_weekdays'])
            if rule['open_on_public_holidays'] is True:
                closed_zh += '（法定节假日除外，假期安排请查馆方公告）'
                closed_en += " except on Chinese public holidays. Check the venue's notice for holiday hours"
            zh.append(closed_zh)
            en.append(closed_en)
        else:
            zh.append('没有固定闭馆日'); en.append('no regular closing day')
        if rule['passport'] == 'accepted':
            zh.append('可以用护照预约'); en.append('a passport is accepted for booking')
        else:
            unknown_zh.append('能否用护照预约'); unknown_en.append('whether a passport is accepted for booking')
        review_on = attraction.review_due(doc, rule)
        channel = rule['official_channel']
        cards.append(FactCard(
            key, f'attraction:{rule["id"]}', dict(rule['name']),
            {'zh': _REQUIREMENT[rule['requirement']][0], 'en': _REQUIREMENT[rule['requirement']][1]},
            _pair(zh + list(rule['limits']['zh']), en + list(rule['limits']['en'])),
            _pair(rule['notes']['zh'], rule['notes']['en']),
            _pair([f'{rule["city"]["zh"]}·{rule["name"]["zh"]}'], [f'{rule["name"]["en"]}, {rule["city"]["en"]}']),
            _pair(unknown_zh, unknown_en), _urls(rule['sources']), (CardSource(channel['url'], dict(channel['name'])),),
            None, _day(rule['checked_on']), None, review_on, _hard(key, review_on), values,
            cities=(rule['id'].split('.')[0],), names=(rule['name']['zh'], rule['name']['en'], *rule['aliases'])))
    return cards


# Text entries: visitor, travel, business -----------------------------------------------------------------------------

def _text_card(key, source_id, title, entry, covers, unknown, cities=()):
    sources = _urls(entry['source_urls'])
    review_on = _day(entry['expires_on'])
    return FactCard(key, source_id, title, {'zh': entry['text_zh'], 'en': entry['text_en']}, _pair([], []), _pair([], []),
                    covers, unknown, sources, sources[:1], ENTRY_HOTLINE if key.startswith('entry.') else None,
                    _day(entry['checked_on']), None, review_on, _hard(key, review_on), cities=tuple(cities))


def from_travel(doc=None):
    doc = travel.load_catalogue() if doc is None else doc
    return [_text_card(card_keys.text_entry_key(entry['topic'], entry['id'], 'travel.'), f'travel:{entry["id"]}',
                       dict(entry['title']), entry, _pair(['全国'], ['nationwide']), _EMPTY) for entry in doc['entries']]


def from_business(doc=None):
    doc = business.load_catalogue() if doc is None else doc
    city = doc['city']
    return [_text_card(card_keys.text_entry_key(entry['topic'], entry['id'], 'business.'), f'business:{entry["id"]}',
                       dict(entry['title']), entry, _pair([f'商务：{city}'], [f'business: {city}']),
                       _pair(['其他城市的情况'], ['other cities']), (city,)) for entry in doc['entries']]


_VISITOR_TITLES = {
    'payment': ('支付', 'Paying'), 'passport_booking': ('凭护照预约', 'Booking with a passport'),
    'transport': ('交通', 'Getting around'), 'internet': ('上网', 'Getting online'), 'emergency': ('紧急情况', 'Emergencies'),
}
_CITY_NAMES = {'beijing': ('北京', 'Beijing'), 'chengdu': ('成都', 'Chengdu'), 'xian': ('西安', "Xi'an"),
               'shanghai': ('上海', 'Shanghai'), 'hangzhou': ('杭州', 'Hangzhou'), 'chongqing': ('重庆', 'Chongqing'),
               'shenzhen': ('深圳', 'Shenzhen')}


def visitor_directory():
    """The deployed copy when present (what the server serves), otherwise the repository's catalog."""
    deployed = Path(sys.prefix) / 'share/g2c/visitor/entries'
    return deployed if deployed.is_dir() else ROOT / 'knowledge/visitor/entries'


def from_visitor(directory=None):
    directory = visitor_directory() if directory is None else Path(directory)
    paths = sorted(directory.glob('*.json'))
    if not paths:
        raise FactFailure('visitor_catalogue_unavailable')
    cards = []
    for path in paths:
        values = visitor._load(path.read_bytes(), visitor.MAX_CATALOGUE_BYTES)
        if type(values) is not list or not values:
            raise FactFailure('invalid_visitor_catalogue_file')
        for value in values:
            entry = visitor.Entry.parse(value, date.max)  # every entry, expired ones included
            if set(entry.cities) == visitor.CITIES:
                covers, unknown = _pair(['全国'], ['nationwide']), _EMPTY
            else:
                covers = _pair(['、'.join(_CITY_NAMES[c][0] for c in entry.cities)],
                               [', '.join(_CITY_NAMES[c][1] for c in entry.cities)])
                unknown = _pair(['其他城市的情况'], ['other cities'])
            title = _VISITOR_TITLES[entry.topic]
            cards.append(_text_card(card_keys.text_entry_key(entry.topic, entry.entry_id, 'visitor.'),
                                    f'visitor:{entry.entry_id}', {'zh': title[0], 'en': title[1]},
                                    entry.public_value(), covers, unknown,
                                    () if set(entry.cities) == visitor.CITIES else entry.cities))
    return cards


REVIEWS = Path(__file__).with_name('card_reviews.v1.json')
_REVIEW_KEYS = frozenset({'key', 'verified_on', 'by', 'record'})


def reviews(path=REVIEWS):
    """card key -> (verified_on, verified_by) from card_reviews.v1.json (F-8, #2740): who re-checked the card and the
    review record that holds the per-entry basis. `by` names a content line, never a person."""
    try:
        doc = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise FactFailure('invalid_fact_card_reviews') from error
    if type(doc) is not dict or doc.get('version') != 'g2c-fact-card-reviews.1' or type(doc.get('reviews')) is not list:
        raise FactFailure('invalid_fact_card_reviews')
    out = {}
    for row in doc['reviews']:
        if (type(row) is not dict or row.keys() != _REVIEW_KEYS or row['key'] in out
                or not all(type(row[name]) is str and row[name].strip() for name in _REVIEW_KEYS)
                or not row['record'].startswith('knowledge/') or not row['record'].endswith('/' + row['verified_on'] + '.md')
                or '@' in row['by'] or len(row['by']) > 40):
            raise FactFailure('invalid_fact_card_reviews')
        out[row['key']] = (_day(row['verified_on']), row['by'] + ' · ' + row['record'])
    return out


def all_cards(*, visitor_dir=None, review_path=REVIEWS):
    """Every card from the five shapes; keys are unique across them. A card gets its reviewer from card_reviews.v1.json
    only while the recorded check is the card's latest one (the same verified_on)."""
    cards = from_arrival() + from_attractions() + from_travel() + from_business() + from_visitor(visitor_dir)
    keys = [card.key for card in cards]
    if len(set(keys)) != len(keys):
        raise FactFailure('duplicate_fact_card_key')
    recorded = reviews(review_path)
    return [replace(card, verified_by=recorded[card.key][1])
            if card.key in recorded and recorded[card.key][0] == card.verified_on else card for card in cards]
