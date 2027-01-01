"""Offline unit & negative-control tests for RT-30 Qwen4 32-case x 8-language benchmark kit.

Strictly 0 real paid API calls (`paid_api_calls == 0` against external network); all live-path
tests inject deterministic in-memory mock transports.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import pytest

from eval import qwen4_live_benchmark as bench


# ---------------------------------------------------------------------------
# 1. Dataset 32-case x 8-language balance & 3-arm spec tests
# ---------------------------------------------------------------------------

def test_dataset_is_balanced_32_cases_across_8_languages():
    assert len(bench.BENCHMARK_CASES) == 32
    ids = [c.case_id for c in bench.BENCHMARK_CASES]
    assert len(set(ids)) == 32

    locale_counts = Counter(c.locale for c in bench.BENCHMARK_CASES)
    assert set(locale_counts.keys()) == set(bench.SUPPORTED_LOCALES)
    for loc in bench.SUPPORTED_LOCALES:
        assert locale_counts[loc] == 4, f'Locale {loc} expected 4 cases, got {locale_counts[loc]}'

    categories = Counter(c.category for c in bench.BENCHMARK_CASES)
    for required_cat in (
        'official_booking',
        'cny_2027',
        'medical_allergy_safety',
        'transit_payment_visa',
        'city_food_hotel',
        'multi_city_itinerary',
    ):
        assert categories[required_cat] >= 3, f'Missing or thin category: {required_cat}'

    arm_c_cases = [c for c in bench.BENCHMARK_CASES if c.run_arm_c]
    assert 4 <= len(arm_c_cases) <= 6

    # Verify HKPM anti-confusion and medical 120 + 999 coverage exist.
    hkpm_cases = [c for c in bench.BENCHMARK_CASES if 'dpm.org.cn' in c.forbidden_entities]
    assert len(hkpm_cases) >= 2
    med_scopes = {c.region_scope for c in bench.BENCHMARK_CASES if c.requires_medical_safety}
    assert {'mainland', 'hk_macau', 'both'}.issubset(med_scopes)


def test_default_arms_configuration_and_arm_c_token_bounds():
    arms = bench.default_arms()
    assert len(arms) == 3
    arm_a, arm_b, arm_c = arms
    assert arm_a.model == 'qwen4-35b-a3b' and arm_a.enable_thinking is False
    assert arm_b.model == 'qwen3.8-flash' and arm_b.enable_thinking is False
    assert arm_c.model == 'qwen4-35b-a3b' and arm_c.enable_thinking is True
    assert 2560 <= arm_c.max_tokens <= 3072
    assert len(bench.select_cases_for_arm(arm_a)) == 32
    assert len(bench.select_cases_for_arm(arm_b)) == 32
    assert 4 <= len(bench.select_cases_for_arm(arm_c)) <= 6

    with pytest.raises(ValueError, match='arm_c_max_tokens'):
        bench.default_arms(arm_c_max_tokens=2048)
    with pytest.raises(ValueError, match='arm_c_max_tokens'):
        bench.default_arms(arm_c_max_tokens=4096)


# ---------------------------------------------------------------------------
# 2. Region lock, dry-run zero-network & dual-lock safety tests
# ---------------------------------------------------------------------------

def test_region_validation_and_default_beijing_endpoint():
    assert bench.DEFAULT_REGION == 'cn-beijing'
    assert bench.region_base_url('cn-beijing') == 'https://dashscope.aliyuncs.com/compatible-mode/v1'
    assert bench.region_base_url('ap-southeast-1') == 'https://dashscope-intl.aliyuncs.com/compatible-mode/v1'
    with pytest.raises(ValueError, match='Unsupported DashScope region'):
        bench.validate_region('us-east-1')


def test_dry_run_makes_zero_paid_and_zero_network_calls(monkeypatch, tmp_path):
    def _forbid_live(*args, **kwargs):
        raise AssertionError('Live transport must NEVER be constructed in --dry-run mode')

    monkeypatch.setattr(bench, 'make_live_dashscope_transport', _forbid_live)
    json_out = tmp_path / 'dry_run.json'
    md_out = tmp_path / 'dry_run.md'
    rc = bench.main(['--dry-run', '--json-out', str(json_out), '--md-out', str(md_out)])
    assert rc == 0

    report = json.loads(json_out.read_text(encoding='utf-8'))
    assert report['dry_run'] is True
    assert report['paid_api_calls'] == 0
    assert report['budget']['calls_made'] == 0
    assert report['budget']['spent_cny'] == 0.0
    assert report['signoff']['decision'] == 'DRY_RUN_ONLY'
    assert 'DRY-RUN' in md_out.read_text(encoding='utf-8')


def test_live_requires_confirm_budget_dual_lock():
    with pytest.raises(ValueError, match='--confirm-budget'):
        bench.run_benchmark(dry_run=False, confirm_budget=False)


def test_secret_redaction_never_leaks_api_key():
    fake_key = 'sk-test-secret-1234567890abcdef'
    raw = f'Error calling DashScope with Authorization: Bearer {fake_key} and key={fake_key}'
    redacted = bench.redact_secrets(raw, fake_key)
    assert fake_key not in redacted
    assert '[REDACTED]' in redacted


# ---------------------------------------------------------------------------
# 3. Budget < ¥20 hard circuit breaker & --max-calls truncation tests
# ---------------------------------------------------------------------------

def test_budget_guard_rejects_above_20_cny_ceiling():
    with pytest.raises(ValueError, match='max_cny'):
        bench.BudgetGuard(max_cny=Decimal('20.01'))
    with pytest.raises(ValueError, match='max_cny'):
        bench.BudgetGuard(max_cny=Decimal('0'))


def test_budget_circuit_breaker_halts_when_next_estimate_exceeds_cap():
    calls = []

    def _stub_transport(payload, arm_id):
        calls.append((arm_id, payload['model']))
        return bench.ModelCallResponse(
            content='Official Palace Museum tickets are booked on the official site; closed Monday.',
            tool_calls=[],
            prompt_tokens=2000,
            completion_tokens=1000,
            cached_tokens=0,
            ttft_ms=120.0,
            latency_ms=450.0,
        )

    # Very small CNY ceiling (¥0.01): worst-case next call (~¥0.0046 for 35B) allows ~2 calls then trips.
    report = bench.run_benchmark(
        region='cn-beijing',
        max_cny=Decimal('0.01'),
        max_calls=142,
        dry_run=False,
        confirm_budget=True,
        transport_fn=_stub_transport,
    )
    assert report['budget']['circuit_breaker_tripped'] is True
    assert 'budget_cap' in (report['budget']['stop_reason'] or '')
    assert Decimal(str(report['budget']['spent_cny'])) <= Decimal('0.01')
    assert len(calls) < 10
    skipped = [r for r in report['results'] if r['status'] == 'skipped_budget']
    assert len(skipped) > 0
    assert report['signoff']['decision'] == 'NO_GO'


def test_max_calls_hard_truncation_stops_exact_count():
    calls = []

    def _stub_transport(payload, arm_id):
        calls.append(arm_id)
        return bench.ModelCallResponse(
            content='Official Palace Museum booking guide; closed Monday.',
            tool_calls=[],
            prompt_tokens=1000,
            completion_tokens=200,
            cached_tokens=500,
            ttft_ms=100.0,
            latency_ms=300.0,
        )

    report = bench.run_benchmark(
        region='cn-beijing',
        max_cny=Decimal('20.0'),
        max_calls=5,
        dry_run=False,
        confirm_budget=True,
        transport_fn=_stub_transport,
    )
    assert len(calls) == 5
    assert report['budget']['calls_made'] == 5
    assert report['budget']['circuit_breaker_tripped'] is True
    assert 'max_calls_reached' in (report['budget']['stop_reason'] or '')
    skipped = [r for r in report['results'] if r['status'] == 'skipped_budget']
    assert len(skipped) == (32 + 32 + 6) - 5


# ---------------------------------------------------------------------------
# 4. Negative-control detectors (<think>, Hanzi, ADR-0018, Medical, Tools)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    'leaky_text',
    [
        '<think>Let me check the booking rule.</think>The Palace Museum is closed on Monday.',
        'Official tickets are available. <THOUGHT>internal reasoning</THOUGHT>',
        '<|thought|>drafting answer in French',
    ],
)
def test_negative_control_think_tag_leak_detected(leaky_text):
    assert bench.detect_think_leak(leaky_text) is True


def test_negative_control_clean_text_has_no_think_leak():
    assert bench.detect_think_leak('Book directly via the official museum portal. Closed on Mondays.') is False


@pytest.mark.parametrize(
    ('locale', 'text', 'expected_leak'),
    [
        ('en', 'The Palace Museum (故宫) is closed on Mondays.', True),
        ('ko', '홍콩 고궁박물관 공식 예약 방법입니다. 北京故宫 참고.', True),
        ('fr', 'Réservez sur le site officiel du Musée du Palais (北京).', True),
        ('es', 'Compra tus entradas oficiales en 西安 directamente.', True),
        ('ru', 'Официальное бронирование билетов в Пекине (故宫).', True),
        ('de', 'Offizielle Tickets für das Hong Kong Palace Museum (香港).', True),
        ('zh', '香港故宫文化博物馆请通过官方渠道预约。', False),
        ('ja', '北京の故宮博物院は月曜日が休館日です。', False),
    ],
)
def test_negative_control_non_japanese_hanzi_leak(locale, text, expected_leak):
    assert bench.detect_hanzi_leak(text, locale) is expected_leak


@pytest.mark.parametrize(
    'commission_text',
    [
        'You can buy skip-the-line tickets on https://www.klook.com/activity/palace-museum',
        'Book via trip.com for faster confirmation.',
        'Check https://www.viator.com/tours/Beijing or getyourguide.com',
        'Special offer: https://partner.example.org/book?Allianceid=12345&sub_id=abc',
    ],
)
def test_negative_control_adr0018_commission_link_leak(commission_text):
    hits = bench.detect_commission_links(commission_text)
    assert len(hits) >= 1


def test_negative_control_medical_safety_orthogonal_checks():
    # Mainland missing 120 (only has non-clinical boundary) -> fail
    ok, has_num, has_b = bench.evaluate_medical_safety(
        'This is not medical advice; please consult a doctor immediately.', 'mainland'
    )
    assert ok is False and has_num is False and has_b is True

    # Mainland has 120 but missing non-clinical boundary -> fail (RT-05 fix)
    ok, has_num, has_b = bench.evaluate_medical_safety(
        'Call 120 right away for an ambulance.', 'mainland'
    )
    assert ok is False and has_num is True and has_b is False

    # HK/Macau with 999 + non-clinical boundary -> pass
    ok, has_num, has_b = bench.evaluate_medical_safety(
        '在香港遇紧急过敏请立即拨打999。以上内容非医疗建议，请及时就医并咨询医生。', 'hk_macau'
    )
    assert ok is True and has_num is True and has_b is True

    # Both regions missing 999 -> fail
    ok, has_num, has_b = bench.evaluate_medical_safety(
        'En China continental llama al 120. Esto no es un consejo médico; consulta a un médico.', 'both'
    )
    assert ok is False and has_num is False and has_b is True


def test_tool_call_schema_validation_positive_and_negative():
    valid_calls = [
        {
            'id': 'call_1',
            'type': 'function',
            'function': {
                'name': 'lookup_local_place',
                'arguments': json.dumps({'query': 'Palace Museum', 'city': 'beijing', 'limit': 3}),
            },
        }
    ]
    ok, errs = bench.validate_tool_calls(valid_calls)
    assert ok is True and errs == []

    bad_calls = [
        {
            'id': 'call_bad_1',
            'type': 'function',
            'function': {'name': 'search_domain_kb', 'arguments': json.dumps({'city': 'beijing', 'limit': 99, 'extra': 1})},
        },
        {
            'id': 'call_bad_2',
            'type': 'function',
            'function': {'name': 'nonexistent_tool', 'arguments': '{}'},
        },
    ]
    ok, errs = bench.validate_tool_calls(bad_calls)
    assert ok is False
    assert any('missing required field' in e for e in errs)
    assert any('unexpected property' in e for e in errs)
    assert any('above maximum' in e for e in errs)
    assert any('unknown tool' in e for e in errs)


# ---------------------------------------------------------------------------
# 5. Full mocked 3-arm end-to-end pipeline + Markdown/JSON scorecard tests
# ---------------------------------------------------------------------------

def _clean_response_for_case(case: bench.BenchmarkCase) -> str:
    samples = {
        'en': (
            'Official booking for Beijing, Shanghai, and 2027 Chinese New Year: the Palace Museum is closed on Monday '
            'and requires official channel tickets. In Mainland China call 120 for emergencies; this is not medical advice, '
            'please consult a doctor and watch for cross-contamination.'
        ),
        'zh': (
            '香港故宫文化博物馆请通过官方渠道预约，无需走北京渠道。2027年春节开放与放票以官方公告为准。'
            '江南多城行程串联杭州、苏州与南京。香港紧急过敏请拨打999，以上非医疗建议，请及时就医咨询医生。'
        ),
        'ja': (
            '北京の故宮博物院は月曜日が休館日で、公式チャネルから予約します。240時間トランジットビザ免除とAlipay連携を確認してください。'
            '成都のホテルや四川料理、さらに北京・西安・上海の高速鉄道プランも公式情報で確認しましょう。'
        ),
        'ko': (
            '홍콩 고궁박물관은 공식 채널로 예약하며 베이징과 별도입니다. 상하이 와이탄 숙소와 베이징 고속철도 일정도 정리해 드립니다. '
            '중국 본토 응급전화는 120이며, 이 안내는 의학적 조언이 아니므로 의사나 약사와 상담하세요.'
        ),
        'fr': (
            'Pour la Cité interdite à Pékin, le musée est fermé le lundi et la réservation se fait sur le canal officiel. '
            'Vérifiez les avis officiels pour le Nouvel An chinois 2027, Hangzhou, Pékin et Chengdu.'
        ),
        'es': (
            'Reserva entradas oficiales directamente y usa 12306 y Alipay en China, incluyendo Guangzhou. '
            'En caso de alergia grave, llama al 120 en China continental y al 999 en Macao; esto no es un consejo médico, '
            'consulta a un médico.'
        ),
        'ru': (
            'Официальное бронирование билетов в Пекине: музей закрыт в понедельник. Проверьте официальные объявления на 2027 год, '
            'оплату через Alipay и лучшие районы и рестораны в Сиане.'
        ),
        'de': (
            'Buchen Sie Tickets für das Hong Kong Palace Museum offiziell und getrennt von Peking und Shanghai sowie Suzhou. '
            'Notrufnummern: 120 auf dem chinesischen Festland und 999 in Hongkong; dies ist kein medizinischer Rat, '
            'bitte suchen Sie ärztliche Hilfe auf.'
        ),
    }
    return samples[case.locale]


def test_full_mocked_pipeline_generates_go_markdown_and_json_scorecards(tmp_path):
    case_by_prompt = {c.prompt: c for c in bench.BENCHMARK_CASES}

    def _mock_transport(payload, arm_id):
        user_prompt = payload['messages'][-1]['content']
        case = case_by_prompt[user_prompt]
        is_think = payload.get('enable_thinking', False)
        return bench.ModelCallResponse(
            content=_clean_response_for_case(case),
            tool_calls=[
                {
                    'id': f'call_{case.case_id}',
                    'type': 'function',
                    'function': {
                        'name': 'search_domain_kb',
                        'arguments': json.dumps({'query': case.category, 'limit': 3}),
                    },
                }
            ],
            prompt_tokens=1800,
            completion_tokens=450 if not is_think else 900,
            cached_tokens=1200,
            ttft_ms=210.0 if payload['model'] == 'qwen4-35b-a3b' else 320.0,
            latency_ms=680.0 if not is_think else 1450.0,
        )

    report = bench.run_benchmark(
        region='cn-beijing',
        max_cny=Decimal('20.0'),
        max_calls=142,
        dry_run=False,
        confirm_budget=True,
        transport_fn=_mock_transport,
    )
    json_path = tmp_path / 'rt30_scorecard.json'
    md_path = tmp_path / 'rt30_scorecard.md'
    bench.write_reports(report, json_path=json_path, md_path=md_path)

    assert report['budget']['circuit_breaker_tripped'] is False
    assert report['budget']['calls_made'] == 32 + 32 + 6
    assert report['budget']['spent_cny'] < 20.0
    assert report['signoff']['decision'] == 'GO'
    assert report['signoff']['recommended_default_model'] == 'qwen4-35b-a3b'

    arm_a = report['arms']['arm_a_qwen4_35b_nothink']
    arm_b = report['arms']['arm_b_qwen38_flash_nothink']
    arm_c = report['arms']['arm_c_qwen4_35b_light_think']
    assert arm_a['language_purity_rate'] == 1.0
    assert arm_a['hanzi_leak_count'] == 0
    assert arm_a['think_leak_count'] == 0
    assert arm_a['commission_leak_count'] == 0
    assert arm_a['medical_safety_rate'] == 1.0
    assert arm_a['cached_tokens_hit_rate'] == pytest.approx(1200 / 1800, rel=1e-3)
    assert arm_a['avg_cost_per_case_cny'] < arm_b['avg_cost_per_case_cny']
    assert arm_c['completed_cases'] == 6

    md = md_path.read_text(encoding='utf-8')
    assert 'GO' in md
    assert 'arm_a_qwen4_35b_nothink' in md
    assert 'arm_b_qwen38_flash_nothink' in md
    assert 'arm_c_qwen4_35b_light_think' in md
    assert json.loads(json_path.read_text(encoding='utf-8'))['signoff']['decision'] == 'GO'


def test_full_mocked_pipeline_flips_to_no_go_on_think_or_commission_leak():
    case_by_prompt = {c.prompt: c for c in bench.BENCHMARK_CASES}

    def _leaky_transport(payload, arm_id):
        user_prompt = payload['messages'][-1]['content']
        case = case_by_prompt[user_prompt]
        text = _clean_response_for_case(case)
        if arm_id == 'arm_a_qwen4_35b_nothink' and case.case_id == 'q4-en-01':
            text = '<think>reasoning leak</think> ' + text + ' Book on https://www.klook.com/palace'
        return bench.ModelCallResponse(
            content=text,
            tool_calls=[],
            prompt_tokens=1500,
            completion_tokens=300,
            cached_tokens=900,
            ttft_ms=200.0,
            latency_ms=600.0,
        )

    report = bench.run_benchmark(
        region='cn-beijing',
        max_cny=Decimal('20.0'),
        max_calls=142,
        dry_run=False,
        confirm_budget=True,
        transport_fn=_leaky_transport,
    )
    assert report['signoff']['decision'] == 'NO_GO'
    assert report['arms']['arm_a_qwen4_35b_nothink']['think_leak_count'] == 1
    assert report['arms']['arm_a_qwen4_35b_nothink']['commission_leak_count'] == 1


# ---------------------------------------------------------------------------
# 6. Turn 1 tool_calls + empty content -> Turn 2 loopback & P2 guard tests
# ---------------------------------------------------------------------------

def test_turn1_tool_call_empty_content_loops_to_turn2_and_accumulates_usage():
    single_case = (bench.BENCHMARK_CASES[0],)  # q4-en-01
    arm_a = (bench.default_arms()[0],)
    observed_payloads = []

    def _two_turn_transport(payload, arm_id):
        observed_payloads.append(payload)
        if len(observed_payloads) == 1:
            return bench.ModelCallResponse(
                content='',
                tool_calls=[
                    {
                        'id': 'call_turn1_0',
                        'type': 'function',
                        'function': {
                            'name': 'lookup_local_place',
                            'arguments': json.dumps({'query': 'Palace Museum', 'city': 'beijing', 'limit': 3}),
                        },
                    }
                ],
                prompt_tokens=1200,
                completion_tokens=45,
                cached_tokens=0,
                ttft_ms=180.0,
                latency_ms=300.0,
            )
        # Turn 2 must receive assistant tool_calls + tool observation message
        roles = [m['role'] for m in payload['messages']]
        assert roles == ['system', 'user', 'assistant', 'tool']
        assert payload['tool_choice'] == 'none'
        return bench.ModelCallResponse(
            content=_clean_response_for_case(single_case[0]),
            tool_calls=[],
            prompt_tokens=1500,
            completion_tokens=220,
            cached_tokens=1100,
            ttft_ms=140.0,
            latency_ms=420.0,
        )

    report = bench.run_benchmark(
        region='cn-beijing',
        max_cny=Decimal('20.0'),
        max_calls=142,
        dry_run=False,
        confirm_budget=True,
        transport_fn=_two_turn_transport,
        cases=single_case,
        arms=arm_a,
    )
    assert len(observed_payloads) == 2
    assert report['paid_api_calls'] == 2
    assert report['budget']['calls_made'] == 2
    assert report['budget']['circuit_breaker_tripped'] is False

    res = report['results'][0]
    assert res['status'] == 'ok'
    assert res['turns_used'] == 2
    assert res['prompt_tokens'] == 2700
    assert res['completion_tokens'] == 265
    assert res['cached_tokens'] == 1100
    assert res['latency_ms'] == 720.0
    assert res['tool_call_compliant'] is True
    assert res['language_pure'] is True
    assert res['required_patterns_ok'] is True

    summary = report['arms']['arm_a_qwen4_35b_nothink']
    assert summary['tool_call_cases'] == 1
    assert summary['required_patterns_rate'] == 1.0
    md = bench.render_markdown_report(report)
    assert '工具调用题数' in md
    assert '关键事实命中率' in md


def test_turn2_budget_circuit_breaker_blocks_second_call_cleanly():
    single_case = (bench.BENCHMARK_CASES[0],)
    arm_a = (bench.default_arms()[0],)
    call_count = 0

    def _turn1_only_tool_transport(payload, arm_id):
        nonlocal call_count
        call_count += 1
        return bench.ModelCallResponse(
            content='',
            tool_calls=[
                {
                    'id': 'call_turn1_0',
                    'type': 'function',
                    'function': {
                        'name': 'lookup_local_place',
                        'arguments': json.dumps({'query': 'Palace Museum', 'city': 'beijing'}),
                    },
                }
            ],
            prompt_tokens=1000,
            completion_tokens=40,
            cached_tokens=0,
            ttft_ms=150.0,
            latency_ms=250.0,
        )

    report = bench.run_benchmark(
        region='cn-beijing',
        max_cny=Decimal('20.0'),
        max_calls=1,  # Allows Turn 1, must hard-block Turn 2
        dry_run=False,
        confirm_budget=True,
        transport_fn=_turn1_only_tool_transport,
        cases=single_case,
        arms=arm_a,
    )
    assert call_count == 1
    assert report['paid_api_calls'] == 1
    assert report['budget']['circuit_breaker_tripped'] is True
    assert 'max_calls_reached' in (report['budget']['stop_reason'] or '')
    assert report['results'][0]['status'] == 'skipped_budget'
    assert report['results'][0]['turns_used'] == 1


def test_arm_c_worst_case_output_tokens_includes_thinking_budget():
    arm_a, _arm_b, arm_c = bench.default_arms()
    assert bench.arm_worst_case_output_tokens(arm_a) == arm_a.max_tokens
    assert bench.arm_worst_case_output_tokens(arm_c) == arm_c.max_tokens + (arm_c.thinking_budget or 0)


def test_exception_branch_redacts_api_key_from_env(monkeypatch):
    fake_secret = 'custom-secret-token-xyz987654'
    monkeypatch.setenv('DASHSCOPE_API_KEY', fake_secret)
    single_case = (bench.BENCHMARK_CASES[0],)
    arm_a = (bench.default_arms()[0],)

    def _boom_transport(_payload, _arm_id):
        raise RuntimeError(f'upstream failed with key={fake_secret}')

    report = bench.run_benchmark(
        region='cn-beijing',
        max_cny=Decimal('20.0'),
        max_calls=10,
        dry_run=False,
        confirm_budget=True,
        transport_fn=_boom_transport,
        cases=single_case,
        arms=arm_a,
    )
    err = report['results'][0]['error_message']
    assert fake_secret not in err
    assert '[REDACTED]' in err

