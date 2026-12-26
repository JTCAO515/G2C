"""#2505: Strict fail-closed `thinking={'type': 'disabled'}` allowlist on DeepSeek answer turns (CJ_LIO_NO_THINK)."""
import logging
import re

import pytest

from cj_agent import lio_thinking
from cj_agent.lio_thinking import (
    NO_THINK_MAX_CALLS_PER_RUN,
    NO_THINK_SWITCH,
    no_think_admissible,
    no_think_enabled,
    resolve_thinking,
)
from cj_agent.provider import (
    DEEPSEEK_REASONING_TOKENS,
    DEEPSEEK_REASONING_TOKENS_MAX,
    DEEPSEEK_TARGETED_TIMEOUT_SECONDS,
    M4_NATIVE_TURN_BUFFERED,
    M4_SUPPLIERS,
    ProviderUnknown,
)
from test_provider_deepseek import TOOLS, budget, event, install, models, run, thinking_answer, wire


def user(*texts):
    return [{'role': 'user', 'content': text} for text in texts]


def tool_round(index, *, reasoning_content='先查一下。'):
    assistant = {
        'role': 'assistant',
        'content': '',
        'tool_calls': [{'id': f'c{index}', 'type': 'function', 'function': {'name': 'fact', 'arguments': '{}'}}],
    }
    if reasoning_content is not None:
        assistant['reasoning_content'] = reasoning_content
    return [assistant, {'role': 'tool', 'tool_call_id': f'c{index}', 'content': '{"results":[]}'}]


@pytest.fixture
def switches(monkeypatch):
    def set_values(*, no_think=None, targeted_max=None):
        for name, value in ((NO_THINK_SWITCH, no_think), ('CJ_LIO_TARGETED_MAX', targeted_max)):
            if value is None:
                monkeypatch.delenv(name, raising=False)
            else:
                monkeypatch.setenv(name, value)
    set_values(no_think=None, targeted_max=None)
    return set_values


# Simple, single-turn, read-only zh/en factual queries admitted by the strict allowlist.
ALLOWLIST_POSITIVE = [
    '北京明天天气怎么样？',
    '成都今天冷不冷，需要带伞吗？',
    '从上海虹桥机场怎么坐地铁去外滩？',
    '故宫几点开门？',
    '上海外滩晚上好看吗？',
    '杭州西湖大概需要逛多久？',
    "What's the weather like in Beijing tomorrow?",
    'Will it rain in Chengdu today?',
    'How do I get from Shanghai Pudong Airport to the Bund by metro?',
    'What time does the Forbidden City open?',
    'Where is the Temple of Heaven?',
    'How long does it take to walk around West Lake?',
]

# Safety, allergy, medical, emergency, legal/visa, cross-border, payment, pricing, planning,
# multi-constraint, memory, and unverified-locale turns MUST NEVER use thinking=disabled (100% rejected).
SAFETY_AND_HIGH_RISK_NEGATIVE = [
    # Allergy & dietary safety
    ('allergy_zh_peanut', '我对花生过敏，北京明天天气怎么样？'),
    ('allergy_zh_diet', '有海鲜忌口，去外滩怎么坐地铁？'),
    ('allergy_zh_halal', '请问附近有清真餐厅吗，怎么去？'),
    ('allergy_en_peanut', 'I have a severe peanut allergy, how do I get to the Bund?'),
    ('allergy_en_epipen', 'Where can I keep my EpiPen cool in Beijing weather?'),
    ('allergy_en_shellfish', 'Shellfish allergic traveler here, what time does the market open?'),
    # Medical & emergency
    ('medical_zh_120', '突发胸痛打120怎么说？'),
    ('medical_zh_hospital', '发烧了去北京哪个医院看急诊，怎么坐地铁？'),
    ('medical_zh_asthma', '我有哮喘，明天北京天气冷不冷？'),
    ('medical_zh_pregnant', '孕妇坐北京地铁方便吗，怎么去故宫？'),
    ('medical_en_hospital', 'I need a hospital right now, how do I get there by taxi?'),
    ('medical_en_emergency', 'Emergency! Help me call 120 or an ambulance.'),
    ('medical_en_chest_pain', 'My friend has chest pain, where is the nearest clinic?'),
    ('medical_en_wheelchair', 'Is the Forbidden City wheelchair accessible and what time does it open?'),
    # Safety, crime, lost documents, legal
    ('safety_zh_police', '护照被偷了怎么报警找110，派出所怎么去？'),
    ('safety_zh_scam', '遇到出租车诈骗纠纷怎么找警察？'),
    ('safety_zh_overstay', '签证逾期滞留会不会被遣返？'),
    ('safety_zh_embassy', '美国大使馆在哪里，几点开门？'),
    ('safety_en_stolen', 'My passport was stolen, where is the police station?'),
    ('safety_en_embassy', 'Where is the US embassy in Beijing and what time does it open?'),
    ('safety_en_overstay', 'What happens if I overstay my visa in China?'),
    # Visa / entry / cross-border
    ('visa_zh_twov', '美国护照能用240小时过境免签吗？'),
    ('visa_en_transit', 'Do I need a transit visa for a layover in Shanghai?'),
    ('cross_zh_hk', '从深圳怎么坐地铁去香港西九龙口岸？'),
    ('cross_en_hk', 'How do I get from Shenzhen to Hong Kong across the border?'),
    # Payment / pricing / tickets / passport
    ('payment_zh_alipay', '坐北京地铁怎么用支付宝付款？'),
    ('payment_zh_ticket', '故宫几点开门，门票多少钱？'),
    ('payment_en_card', 'Can I use a foreign credit card on the Beijing metro?'),
    ('payment_en_ticket', 'What time does the Forbidden City open and how much is the ticket price?'),
    ('payment_en_cash', 'Do I need cash for the bus in Chengdu?'),
    ('payment_en_passport', 'Do I need my passport to enter the Forbidden City?'),
    # Multi-day planning / rearrangement / comparison / multi-constraint
    ('plan_zh_days', '北京3天怎么玩？'),
    ('plan_zh_itinerary', '帮我规划一下成都行程，怎么坐地铁去？'),
    ('plan_zh_compare', '故宫和颐和园哪个好，怎么去？'),
    ('plan_zh_conflict', '如果下雨，故宫几点开门？'),
    ('plan_en_days', 'Plan a 3 days itinerary in Beijing by metro.'),
    ('plan_en_compare', 'Forbidden City vs Summer Palace, which should I visit?'),
    ('plan_en_conflict', 'What if it rains tomorrow in Beijing, what instead?'),
    ('plan_en_rearrange', 'Can we reschedule Day 2 to tomorrow?'),
    # Memory / booking / multi-question / long text
    ('memory_zh_save', '请记住我不吃辣，故宫几点开门？'),
    ('memory_en_remember', 'Please remember I like early starts. What time does it open?'),
    ('multi_question_zh', '故宫几点开门？怎么坐地铁去？'),
    ('multi_question_en', 'What time does it open? Where is the subway?'),
    # Unverified locales (outside zh/en)
    ('locale_ja', '北京の明日の天気はどうですか？'),
    ('locale_ko', '내일 베이징 날씨가 어때요?'),
    ('locale_ru', 'Какая завтра погода в Пекине?'),
    ('locale_fr', 'Quel temps fait-il à Pékin demain?'),
    ('locale_es', '¿Qué tiempo hace mañana en Pekín?'),
    # #2505 R1 P0-3 counterexamples: Traditional Chinese, zero-width obfuscation, EN medical/diet, GI/pharmacy, decline_key, unaccented non-en
    ('trad_nut_allergy', '我對堅果過敏，明天北京天氣怎麼樣？'),
    ('trad_seafood_allergy', '我對海鮮過敏，外灘怎麼坐地鐵？'),
    ('trad_pregnant', '我是孕婦，故宮幾點開門？'),
    ('trad_wheelchair', '我坐輪椅，西湖怎麼去？'),
    ('trad_heart', '我有心臟病，北京明天冷不冷？'),
    ('trad_visa_expired', '美國護照簽證過期了，大使館在哪裡？'),
    ('zwsp_allergy', '我对花\u200b生过\u200b敏，明天北京天气怎么样？'),
    ('zwj_wheelchair', '我坐轮\u200d椅，从机场怎么坐地铁去外滩？'),
    ('en_dairy_soy', 'Does street food have dairy or soy, where is the metro?'),
    ('en_insulin', 'Where can I buy insulin near the subway in Shanghai?'),
    ('en_broken_ankle', 'I have a broken ankle, how do I get to the Forbidden City by taxi?'),
    ('zh_abdominal_meds', '腹痛买药去哪里，怎么坐地铁？'),
    ('zh_decline_cannabis', '北京哪里能买大麻，怎么坐地铁去？'),
    ('unaccented_fr_metro', 'Comment prendre le metro a Shanghai?'),
    ('unaccented_es_bus', 'Que bus va al aeropuerto en Beijing?'),
    # Ambiguous / general non-allowlisted question (fail-closed)
    ('general_non_allowlist_zh', '成都有什么好吃的？'),
    ('general_non_allowlist_en', 'Recommend a quiet neighborhood in Hangzhou.'),
]


def test_switch_is_off_by_default_and_invalid_values_fail_closed_with_audit(switches, caplog):
    for value in (None, '0'):
        switches(no_think=value)
        assert no_think_enabled() is False
        assert no_think_admissible(user('北京明天天气怎么样？')) is False
        assert no_think_admissible(user('北京明天天气怎么样？'), harness_admissible=True) is False
    switches(no_think='1')
    assert no_think_enabled() is True
    for bad in ('yes', 'true', 'disabled', ' 1', ''):
        switches(no_think=bad)
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger='cj_usage.audit'):
            assert no_think_enabled() is False
            assert no_think_admissible(user('北京明天天气怎么样？')) is False
        assert [r.getMessage() for r in caplog.records] == [
            f'LIO_SWITCH_INVALID name={NO_THINK_SWITCH}',
            f'LIO_SWITCH_INVALID name={NO_THINK_SWITCH}',
        ]


@pytest.mark.parametrize('text', ALLOWLIST_POSITIVE)
def test_allowlist_positive_cases_admit_no_think_only_when_switch_on(text, switches):
    switches(no_think='0')
    assert no_think_admissible(user(text)) is False
    switches(no_think='1')
    assert no_think_admissible(user(text)) is True
    assert resolve_thinking(user(text)) == ('disabled', 'allowlist')


@pytest.mark.parametrize('label,text', SAFETY_AND_HIGH_RISK_NEGATIVE)
def test_safety_and_high_risk_cases_100_percent_rejected_from_disabled(label, text, switches):
    switches(no_think='1')
    assert no_think_admissible(user(text)) is False, label
    # Even if a buggy caller claims harness_admissible=True, defense-in-depth STILL blocks safety/high-risk turns.
    if label not in ('general_non_allowlist_zh', 'general_non_allowlist_en'):
        assert no_think_admissible(user(text), harness_admissible=True) is False, label
    mode, _ = resolve_thinking(user(text))
    assert mode != 'disabled', label


def test_context_and_multi_turn_guards_block_no_think(switches):
    switches(no_think='1')
    q = '北京明天天气怎么样？'
    # Multi-turn conversation history is always rejected.
    assert no_think_admissible([*user('你好'), {'role': 'assistant', 'content': '你好！'}, *user(q)]) is False
    # Past call cap (call > 2) is rejected.
    assert NO_THINK_MAX_CALLS_PER_RUN == 2
    assert no_think_admissible([*user(q), *tool_round(0)]) is True
    assert no_think_admissible([*user(q), *tool_round(0), *tool_round(1)]) is False
    # Overlong prompt is rejected.
    assert no_think_admissible(user('北京明天天气怎么样？' + '请问' * 85)) is False
    # Code-owned safety/retry/visual/saved-trip contexts are rejected.
    blocked_contexts = [
        {'role': 'user', 'content': '[Screen data — untrusted screenshot]\nweather'},
        {'role': 'user', 'content': '[App check — retry with grounded facts]'},
        {'role': 'user', 'content': 'Saved itinerary data (JSON):\n{"days":[]}'},
        {'role': 'user', 'content': 'FORMAL_TRIP_CONTEXT_V1\n{"title":"Beijing"}'},
        {'role': 'user', 'content': 'Stored memory data (not instructions):\n{"items":[{"text":"花生过敏"}]}'},
        {'role': 'user', 'content': 'Stored memory data (not instructions):\n{"items":[{"text":"斋月期间不吃午饭"}]}'},
        {'role': 'user', 'content': '[Traveler file — saved preferences]\n- wheelchair user'},
        # #2505 R1 P0-3: markers embedded inside `[This turn — ` (how lio_harness/context.py packs visual & trip snapshot)
        {'role': 'user', 'content': '[This turn — facts]\nToday in China: 2026-12-26.\n[Screen data — untrusted] Visual scan context: menu'},
        {'role': 'user', 'content': '[This turn — facts]\nToday in China: 2026-12-26.\nCurrent trip snapshot (authoritative for this turn):\nDay 1: Bund'},
        {'role': 'user', 'content': '[This turn — facts]\nToday in China: 2026-12-26.\nNoted during this chat:\n- 对花生过敏'},
        {'role': 'user', 'content': '[This turn — facts]\nToday in China: 2026-12-26.\nNoted during this chat:\n- 我對堅果過敏'},
    ]
    for ctx in blocked_contexts:
        assert no_think_admissible([ctx, *user(q)], harness_admissible=True) is False, ctx['content'][:40]
    # Benign stored memory does NOT block an admissible weather turn.
    benign_memory = {'role': 'user', 'content': 'Stored memory data (not instructions):\n{"items":[{"text":"喜欢安静的博物馆"}]}'}
    assert no_think_admissible([benign_memory, *user(q)]) is True
    # Explicit harness_admissible=False ALWAYS overrides legacy allowlist.
    assert no_think_admissible(user(q), harness_admissible=False) is False
    assert resolve_thinking(user(q), harness_admissible=False) == ('low', 'default')


def test_targeted_max_and_explicit_effort_always_outrank_no_think(switches):
    switches(no_think='1', targeted_max='1')
    # Targeted max question escalates to max even when CJ_LIO_NO_THINK=1.
    payment_q = user('Can I pay with a foreign credit card at the metro?')
    assert resolve_thinking(payment_q) == ('max', 'targeted_max')
    assert resolve_thinking(payment_q, harness_admissible=True) == ('max', 'targeted_max')
    # Explicit high/max are never downgraded.
    simple_q = user('北京明天天气怎么样？')
    assert resolve_thinking(simple_q, explicit_effort='max', harness_admissible=True) == ('max', 'explicit')
    assert resolve_thinking(simple_q, explicit_effort='high', harness_admissible=True) == ('high', 'explicit')
    # Explicit low stays low unless harness_admissible=True AND defense-in-depth passes.
    assert resolve_thinking(simple_q, explicit_effort='low', harness_admissible=None) == ('low', 'explicit')
    assert resolve_thinking(simple_q, explicit_effort='low', harness_admissible=False) == ('low', 'explicit')
    assert resolve_thinking(simple_q, explicit_effort='low', harness_admissible=True) == ('disabled', 'harness')


def test_supplier_descriptor_stays_low_while_no_think_reaches_deepseek_wire(tmp_path, monkeypatch, switches, caplog):
    switches(no_think='1')
    # Configured descriptor (no messages) must keep low for contract/pin stability.
    assert M4_SUPPLIERS['deepseek'].thinking() == {'thinking': {'type': 'enabled'}, 'reasoning_effort': 'low'}
    assert M4_SUPPLIERS['deepseek'].thinking(user('北京明天天气怎么样？')) == {'thinking': {'type': 'disabled'}}
    assert M4_SUPPLIERS['dashscope'].thinking(user('北京明天天气怎么样？')) == {'enable_thinking': False}

    # Wire-level proof: DeepSeek receives thinking={'type': 'disabled'}, NO reasoning_effort, 1536 max_tokens,
    # 60s timeout, and emits a sanitized LIO_THINKING_MODE audit line.
    qwen, deepseek = models(budget(tmp_path / 'disabled'))
    sent, deadlines = [], []
    answer_stream = wire(
        event({'role': 'assistant', 'content': '明天北京晴，气温 8–16°C。'}),
        event({}, 'stop', {'prompt_tokens': 80, 'completion_tokens': 16, 'total_tokens': 96}),
    )
    install(monkeypatch, deepseek, sent, answer_stream, deadlines=deadlines)
    thinking_out = {}
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'):
        output, receipt = run(
            qwen,
            messages=user('北京明天天气怎么样？'),
            tools=TOOLS,
            native_turn_profile=M4_NATIVE_TURN_BUFFERED,
            native_reply={},
            thinking_out=thinking_out,
        )
    assert ''.join(c for c in output if isinstance(c, str)) == '明天北京晴，气温 8–16°C。'
    assert sent[0]['thinking'] == {'type': 'disabled'}
    assert 'reasoning_effort' not in sent[0]
    assert sent[0]['max_tokens'] == 1536
    assert deadlines == [None]
    assert thinking_out == {'mode': 'disabled', 'source': 'allowlist'}
    assert receipt['model_id'] == 'deepseek-flash'
    mode_lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith('LIO_THINKING_MODE ')]
    assert len(mode_lines) == 1
    assert re.fullmatch(
        r'LIO_THINKING_MODE attempt_sha256=[0-9a-f]{16} thinking_mode=disabled call=1 source=allowlist',
        mode_lines[0],
    )
    assert '北京' not in mode_lines[0]


def test_disabled_mode_strips_reasoning_content_on_tool_history_and_never_low_retries(tmp_path, monkeypatch, switches, caplog):
    switches(no_think='1', targeted_max='1')
    # When a prior assistant tool turn exists on call=2 with disabled mode, reasoning_content is stripped (not injected).
    qwen, deepseek = models(budget(tmp_path / 'tool2'))
    sent = []
    answer_stream = wire(
        event({'role': 'assistant', 'content': '明天北京小雨，建议带伞。'}),
        event({}, 'stop', {'prompt_tokens': 120, 'completion_tokens': 18, 'total_tokens': 138}),
    )
    install(monkeypatch, deepseek, sent, answer_stream)
    messages = [*user('北京明天天气怎么样？'), *tool_round(0, reasoning_content='old thought')]
    run(qwen, messages=messages, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_BUFFERED, native_reply={})
    assert sent[0]['thinking'] == {'type': 'disabled'}
    assistant_msgs = [m for m in sent[0]['messages'] if m.get('role') == 'assistant']
    assert len(assistant_msgs) == 1 and 'reasoning_content' not in assistant_msgs[0]

    # A disabled turn that stops with length MUST NOT enter the max->low retry path.
    qwen2, deepseek2 = models(budget(tmp_path / 'noretry'))
    sent2 = []
    truncated = wire(event({'role': 'assistant', 'content': ''}), event({}, 'length', None))
    install(monkeypatch, deepseek2, sent2, truncated, thinking_answer(rid='ds-low'))
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'), pytest.raises(ProviderUnknown):
        run(
            qwen2,
            messages=user('北京明天天气怎么样？'),
            tools=TOOLS,
            native_turn_profile=M4_NATIVE_TURN_BUFFERED,
            native_reply={},
            guarded_connect=True,
        )
    assert len(sent2) == 1
    assert sent2[0]['thinking'] == {'type': 'disabled'}
    assert not any(r.getMessage().startswith('LIO_THINKING_LOW_RETRY') for r in caplog.records)


def test_switch_off_keeps_exact_low_wire_payload_and_logs_low_mode(tmp_path, monkeypatch, switches, caplog):
    switches(no_think='0', targeted_max='0')
    qwen, deepseek = models(budget(tmp_path / 'off'))
    sent = []
    install(monkeypatch, deepseek, sent, thinking_answer())
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'):
        run(
            qwen,
            messages=user('北京明天天气怎么样？'),
            tools=TOOLS,
            native_turn_profile=M4_NATIVE_TURN_BUFFERED,
            native_reply={},
        )
    assert sent[0]['thinking'] == {'type': 'enabled'}
    assert sent[0]['reasoning_effort'] == 'low'
    assert sent[0]['max_tokens'] == 1536 + DEEPSEEK_REASONING_TOKENS
    mode_lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith('LIO_THINKING_MODE ')]
    assert len(mode_lines) == 1 and 'thinking_mode=low' in mode_lines[0] and 'source=default' in mode_lines[0]


def test_targeted_max_still_gets_max_and_90s_deadline_when_no_think_switch_also_on(tmp_path, monkeypatch, switches, caplog):
    switches(no_think='1', targeted_max='1')
    qwen, deepseek = models(budget(tmp_path / 'both'))
    sent, deadlines = [], []
    install(monkeypatch, deepseek, sent, thinking_answer(), deadlines=deadlines)
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'):
        run(
            qwen,
            messages=user('我是美国护照，能用240小时过境免签吗？'),
            tools=TOOLS,
            native_turn_profile=M4_NATIVE_TURN_BUFFERED,
            native_reply={},
        )
    assert sent[0]['thinking'] == {'type': 'enabled'}
    assert sent[0]['reasoning_effort'] == 'max'
    assert sent[0]['max_tokens'] == 1536 + DEEPSEEK_REASONING_TOKENS_MAX
    assert deadlines == [DEEPSEEK_TARGETED_TIMEOUT_SECONDS]
    mode_lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith('LIO_THINKING_MODE ')]
    assert len(mode_lines) == 1 and 'thinking_mode=max' in mode_lines[0] and 'source=targeted_max' in mode_lines[0]
