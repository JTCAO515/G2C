"""Per-supplier model prices (#2299, #2969): each receipt is priced by its own (model, region, endpoint)."""
from hashlib import sha256
import json

import pytest

from cj_usage.authorization_budget import (
    DASHSCOPE_BEIJING_ENDPOINT,
    DASHSCOPE_SINGAPORE_ENDPOINT,
    MODEL_PRICES,
    _price_receipt,
)

DASHSCOPE = ('qwen3.8-flash', 'cn-beijing', DASHSCOPE_BEIJING_ENDPOINT)
DASHSCOPE_SG = ('qwen3.8-flash', 'ap-southeast-1', DASHSCOPE_SINGAPORE_ENDPOINT)
DEEPSEEK = ('deepseek-flash', 'cn-mainland', 'https://api.deepseek.com')


def receipt(model, region, endpoint, prompt=1000, completion=300):
    return json.dumps(dict(model_id=model, region=region, endpoint=endpoint, receipt_sha256=sha256(b'r').hexdigest(),
                           usage=dict(prompt_tokens=prompt, completion_tokens=completion, total_tokens=prompt + completion)))


def test_each_supplier_uses_its_own_list_price():
    assert _price_receipt('model', receipt(*DASHSCOPE)) == 1000 * 8 + 300 * 27
    assert _price_receipt('model', receipt(*DEEPSEEK)) == 1000 * 20 + 300 * 80


@pytest.mark.parametrize('model,region,endpoint,expected_in,expected_out', [
    ('qwen3.8-flash', 'cn-beijing', DASHSCOPE_BEIJING_ENDPOINT, 8, 27),
    ('qwen-plus', 'cn-beijing', DASHSCOPE_BEIJING_ENDPOINT, 8, 20),
    ('qwen3.7-plus', 'cn-beijing', DASHSCOPE_BEIJING_ENDPOINT, 8, 20),
    ('qwen4-35b-a3b', 'cn-beijing', DASHSCOPE_BEIJING_ENDPOINT, 4, 24),
    ('qwen4-max', 'cn-beijing', DASHSCOPE_BEIJING_ENDPOINT, 100, 300),
    ('qwen3.8-flash', 'ap-southeast-1', DASHSCOPE_SINGAPORE_ENDPOINT, 12, 34),
    ('qwen-plus', 'ap-southeast-1', DASHSCOPE_SINGAPORE_ENDPOINT, 30, 90),
    ('qwen3.7-plus', 'ap-southeast-1', DASHSCOPE_SINGAPORE_ENDPOINT, 30, 90),
    ('qwen4-35b-a3b', 'ap-southeast-1', DASHSCOPE_SINGAPORE_ENDPOINT, 5, 27),
    ('qwen4-max', 'ap-southeast-1', DASHSCOPE_SINGAPORE_ENDPOINT, 113, 338),
])
def test_all_dashscope_regions_and_qwen_tiers_are_priced(model, region, endpoint, expected_in, expected_out):
    assert MODEL_PRICES[(model, region, endpoint)] == (expected_in, expected_out)
    assert _price_receipt('model', receipt(model, region, endpoint, 1000, 300)) == 1000 * expected_in + 300 * expected_out


@pytest.mark.parametrize('model,usd_in,usd_out', [
    ('qwen4-35b-a3b', 0.06, 0.36),
    ('qwen4-max', 1.50, 4.50),
    ('qwen-plus', 0.40, 1.20),
    ('qwen3.7-plus', 0.40, 1.20),
    ('qwen3.8-flash', 0.15, 0.45),
])
def test_singapore_cny_conversion_never_underestimates_usd_breaker(model, usd_in, usd_out):
    """International prices converted at 7.5 ceil must stay >= true USD when divided by 7.0 in public_launch_runtime."""
    cny_in, cny_out = MODEL_PRICES[(model, 'ap-southeast-1', DASHSCOPE_SINGAPORE_ENDPOINT)]
    # 1M tokens -> cny_fixed = 1_000_000 * rate; micro_usd = ceil(cny_fixed / 70) >= usd * 1_000_000.
    assert (1_000_000 * cny_in) / 70 >= usd_in * 1_000_000
    assert (1_000_000 * cny_out) / 70 >= usd_out * 1_000_000


def test_mixed_or_unknown_supplier_keeps_the_full_hold():
    for supplier in (
        (DEEPSEEK[0], DASHSCOPE[1], DASHSCOPE[2]),
        (DASHSCOPE[0], DEEPSEEK[1], DEEPSEEK[2]),
        (DASHSCOPE[0], 'ap-southeast-1', DASHSCOPE_BEIJING_ENDPOINT),
        (DASHSCOPE[0], 'cn-beijing', DASHSCOPE_SINGAPORE_ENDPOINT),
        (DEEPSEEK[0], DEEPSEEK[1], DEEPSEEK[2] + '/v1'),
        ('deepseek-pro', DEEPSEEK[1], DEEPSEEK[2]),
        ('qwen-turbo', 'cn-beijing', DASHSCOPE_BEIJING_ENDPOINT),
    ):
        assert _price_receipt('model', receipt(*supplier)) is None
