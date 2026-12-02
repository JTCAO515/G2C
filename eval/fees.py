"""Public-price estimate for complete Beijing receipts, never an invoice.

No implicit-cache/free-credit/discount assumption, no reservation release, and
no effect on B's actual spending/authorization guard.
"""
from decimal import Decimal
from collections import Counter

# Public Beijing list prices, CNY per million tokens: (input, output, source, as_of).
# qwen4-max became Lio's model on 2026-12-02 (cj_agent.provider.M4_MODEL); older runs carry qwen3.8-flash receipts.
PRICES={
    'qwen3.8-flash':(Decimal('0.8'),Decimal('2.7'),'https://help.aliyun.com/zh/model-studio/qwen3-8-flash','2026-11-05'),
    'qwen4-max':(Decimal('10'),Decimal('30'),'https://help.aliyun.com/zh/model-studio/qwen4-max','2026-12-02'),
}


def receipt_tokens(row):
    receipt=row.get('receipt')
    usage=None if receipt is None else receipt.get('usage')
    if row['state']!='RECEIVED' or not isinstance(usage,dict):return None
    values=[usage.get(k) for k in ('prompt_tokens','completion_tokens','total_tokens')]
    if any(type(v)is not int or v<0 for v in values) or values[2]!=values[0]+values[1]:return None
    return dict(zip(('prompt_tokens','completion_tokens','total_tokens'),values))


def token_estimate(attempts):
    known=0;unknown=0;input_tokens=0;output_tokens=0;subtotal=Decimal(0);models=Counter()
    for row in attempts:
        if row['kind']!='model':continue
        receipt=row.get('receipt')
        usage=receipt_tokens(row)
        price=None if usage is None else PRICES.get(receipt.get('model_id'))
        if price is None or receipt.get('region')!='cn-beijing':
            unknown+=1;continue
        known+=1;input_tokens+=usage['prompt_tokens'];output_tokens+=usage['completion_tokens']
        models[receipt['model_id']]+=1
        subtotal+=(Decimal(usage['prompt_tokens'])*price[0]+Decimal(usage['completion_tokens'])*price[1])/Decimal(1000000)
    prices={m:dict(input_per_million=str(PRICES[m][0]),output_per_million=str(PRICES[m][1]),source=PRICES[m][2],
                   source_as_of=PRICES[m][3],receipts=n) for m,n in sorted(models.items())}
    return dict(currency='CNY',basis='estimated_public_price_not_billed',region='cn-beijing',prices=prices,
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
