"""Per-supplier model prices (#2299): each receipt is priced by its own (model, region, endpoint)."""
from hashlib import sha256
import json

from cj_usage.authorization_budget import _price_receipt

DASHSCOPE=('qwen3.8-flash','cn-beijing','https://dashscope.aliyuncs.com/compatible-mode/v1')
DEEPSEEK=('deepseek-flash','cn-mainland','https://api.deepseek.com')


def receipt(model,region,endpoint,prompt=1000,completion=300):
    return json.dumps(dict(model_id=model,region=region,endpoint=endpoint,receipt_sha256=sha256(b'r').hexdigest(),
                           usage=dict(prompt_tokens=prompt,completion_tokens=completion,total_tokens=prompt+completion)))


def test_each_supplier_uses_its_own_list_price():
    assert _price_receipt('model',receipt(*DASHSCOPE))==1000*8+300*27
    assert _price_receipt('model',receipt(*DEEPSEEK))==1000*20+300*80


def test_mixed_or_unknown_supplier_keeps_the_full_hold():
    for supplier in ((DEEPSEEK[0],DASHSCOPE[1],DASHSCOPE[2]),(DASHSCOPE[0],DEEPSEEK[1],DEEPSEEK[2]),
                     (DEEPSEEK[0],DEEPSEEK[1],DEEPSEEK[2]+'/v1'),('deepseek-pro',DEEPSEEK[1],DEEPSEEK[2])):
        assert _price_receipt('model',receipt(*supplier)) is None
