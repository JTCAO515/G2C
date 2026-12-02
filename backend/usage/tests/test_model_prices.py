"""Model receipts are priced by their own model; an unlisted model stays unpriced (full hold)."""
from hashlib import sha256
import json

from cj_usage.authorization_budget import MODEL_PRICES, _price_receipt


def receipt(model, prompt=1294, completion=129, **changes):
    value = dict(endpoint='https://dashscope.aliyuncs.com/compatible-mode/v1', region='cn-beijing',
                 model_id=model, receipt_sha256=sha256(model.encode()).hexdigest(),
                 usage=dict(prompt_tokens=prompt, completion_tokens=completion, total_tokens=prompt + completion))
    return json.dumps({**value, **changes})


def test_flash_price_is_unchanged():
    assert _price_receipt('model', receipt('qwen3.8-flash')) == 1294 * 8 + 129 * 27


def test_qwen4_max_uses_its_public_price():
    # https://help.aliyun.com/zh/model-studio/qwen4-max (2026-12-02): CNY 10 / 30 per million tokens.
    assert MODEL_PRICES['qwen4-max'] == (100, 300)
    assert _price_receipt('model', receipt('qwen4-max')) == 1294 * 100 + 129 * 300


def test_lio_model_is_priced():
    from cj_agent.provider import M4_MODEL
    assert M4_MODEL in MODEL_PRICES


def test_unlisted_model_or_other_region_is_not_priced():
    assert _price_receipt('model', receipt('qwen-unlisted')) is None
    assert _price_receipt('model', receipt('qwen4-max', region='ap-southeast-1')) is None
