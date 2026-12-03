"""Public-price estimate for complete Beijing receipts, never an invoice.

No implicit-cache/free-credit/discount assumption, no reservation release, and
no effect on B's actual spending/authorization guard.
"""
from decimal import Decimal
from collections import Counter

SOURCE='https://help.aliyun.com/zh/model-studio/qwen3-8-flash'
AS_OF='2026-11-05'
INPUT=Decimal('0.8')
OUTPUT=Decimal('2.7')
# Public list prices per (model, region), CNY per million tokens: (input, output, source, as_of).
# deepseek-flash answers Lio when CJ_MODEL_PROVIDER=deepseek (#2299); its peak price, no off-peak or cache discount.
PRICES={
    ('qwen3.8-flash','cn-beijing'):(INPUT,OUTPUT,SOURCE,AS_OF),
    ('deepseek-flash','cn-mainland'):(Decimal('2'),Decimal('8'),
                                      'https://api-docs.deepseek.com/zh-cn/quick_start/pricing','2026-12-03'),
}


def receipt_tokens(row):
    receipt=row.get('receipt')
    usage=None if receipt is None else receipt.get('usage')
    if row['state']!='RECEIVED' or not isinstance(usage,dict):return None
    values=[usage.get(k) for k in ('prompt_tokens','completion_tokens','total_tokens')]
    if any(type(v)is not int or v<0 for v in values) or values[2]!=values[0]+values[1]:return None
    return dict(zip(('prompt_tokens','completion_tokens','total_tokens'),values))


def token_estimate(attempts):
    known=0;unknown=0;input_tokens=0;output_tokens=0;models=Counter();tokens={}
    for row in attempts:
        if row['kind']!='model':continue
        receipt=row.get('receipt')
        usage=receipt_tokens(row)
        supplier=None if usage is None else (receipt.get('model_id'),receipt.get('region'))
        price=PRICES.get(supplier) if supplier is not None and all(type(v) is str for v in supplier) else None
        if price is None:
            unknown+=1;continue
        known+=1;input_tokens+=usage['prompt_tokens'];output_tokens+=usage['completion_tokens'];models[supplier]+=1
        prompt,completion=tokens.get(supplier,(0,0))
        tokens[supplier]=(prompt+usage['prompt_tokens'],completion+usage['completion_tokens'])
    # Per supplier as before (same digits for a qwen-only report), then summed across suppliers.
    parts=[(Decimal(prompt)*PRICES[supplier][0]+Decimal(completion)*PRICES[supplier][1])/Decimal(1000000)
           for supplier,(prompt,completion) in sorted(tokens.items())]
    subtotal=sum(parts[1:],parts[0]) if parts else (Decimal(0)*INPUT+Decimal(0)*OUTPUT)/Decimal(1000000)
    prices={model+'@'+region:dict(input_per_million=str(PRICES[(model,region)][0]),output_per_million=str(PRICES[(model,region)][1]),
                                  source=PRICES[(model,region)][2],source_as_of=PRICES[(model,region)][3],receipts=count)
            for (model,region),count in sorted(models.items())}
    return dict(currency='CNY',basis='estimated_public_price_not_billed',source=SOURCE,source_as_of=AS_OF,
        model='qwen3.8-flash',region='cn-beijing',input_per_million=str(INPUT),output_per_million=str(OUTPUT),prices=prices,
        complete_model_receipts=known,unknown_model_attempts=unknown,prompt_tokens=input_tokens,completion_tokens=output_tokens,
        known_receipt_subtotal_cny=str(subtotal),entire_model_estimate_cny=str(subtotal) if known and not unknown else None,
        actual_billed_cny='UNKNOWN',tool_monetary_cost='UNKNOWN',
        exclusions='Incomplete windows, tools, cache discounts, credits and invoice adjustments are not inferred; UNKNOWN holds stay reserved')


def usage(attempts):
    """Derived audit only; never reserve, settle or release any original intent."""
    kinds=Counter(v['kind'] for v in attempts);tokens=Counter();missing=0
    for row in attempts:
        if row['kind']!='model':continue
        known=receipt_tokens(row)
        if known is None:missing+=1
        else:tokens.update(known)
    return dict(call_attempts_by_kind=dict(kinds),
        complete_receipts=dict(Counter(v['kind'] for v in attempts if v['state']=='RECEIVED')),
        unknown_intents=dict(Counter(v['kind'] for v in attempts if v['state']=='INTENT')),
        model_tokens_from_complete_receipts=dict(tokens),token_unknown_model_attempt_n=missing,
        conservative_hold_cny=dict(model=kinds['model'],tool=sum(kinds[k] for k in ('place','route','weather'))),
        token_price_estimate=token_estimate(attempts),actual_billed_cny='UNKNOWN',
        note='Original authorization/call attempts; not every uncertain intent is proven sent. No invoice supplied.')
