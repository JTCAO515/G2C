"""Zero-network loader & anti-counterfeit guard for the 4-hub China Sourcing Pro knowledge base (Build 111-B).

Reads `knowledge/sourcing/{guangzhou,shenzhen,foshan,yiwu}.v1.json`, strictly enforces schema
integrity, duplicate-key rejection, honest verification metadata, and zero-tolerance anti-counterfeit
filtering on every load.
"""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Mapping

from cj_strict_json import reject_duplicates
from .policy import FactFailure

REPO_ROOT = Path(__file__).resolve().parents[3]
SOURCING_DIR = REPO_ROOT / 'knowledge' / 'sourcing'
SOURCING_HUB_IDS: tuple[str, ...] = ('guangzhou', 'shenzhen', 'foshan', 'yiwu')
SOURCING_VERSION = 'g2c-sourcing-markets.1'

# Mirrors knowledge/sourcing/validate.py zero-tolerance anti-counterfeit guard across 8 languages.
COUNTERFEIT_GUARD_RE = re.compile(
    r'(?:'
    r'高仿|超A货?|精仿|复刻表|复刻包|仿牌|假名牌|A货市场|原单尾货|山寨名牌|'
    r'三元里皮具城假|站西钟表仿|罗湖商业城仿|桂花岗高仿|'
    r'\b(?:counterfeit|superfake|super-fake|knockoff|knock-off|replica\s+(?:watch|bag|shoe|luxury|market|goods|designer)|'
    r'fake\s+(?:luxury|designer|rolex|gucci|louis\s+vuitton|hermes|chanel|nike|bag|watch)|'
    r'1:1\s+(?:copy|replica)|rep\s+market|bootleg\s+luxury)\b|'
    r'contrefa[çc]on|fausse\s+marque|f[äa]lschung|plagiat|'
    r'コピー品|偽ブランド|짝퉁|이미테이션|подделк\w*|контрафакт\w*|falsificaci[óo]n'
    r')',
    re.IGNORECASE,
)


def assert_no_counterfeit_content(value: Any, *, context: str = 'sourcing') -> None:
    """Fail closed with FactFailure if any counterfeit/replica/IP-infringing content is detected."""
    if isinstance(value, str):
        if COUNTERFEIT_GUARD_RE.search(value):
            raise FactFailure(f'sourcing_counterfeit_prohibited:{context}')
        return
    if isinstance(value, Mapping):
        for k, v in value.items():
            assert_no_counterfeit_content(k, context=f'{context}.key')
            assert_no_counterfeit_content(v, context=f'{context}.{k}')
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            assert_no_counterfeit_content(item, context=context)


def load_sourcing_hub(hub_id: str, *, directory: Path = SOURCING_DIR) -> dict[str, Any]:
    """Load and validate one sourcing hub JSON file (`guangzhou` / `shenzhen` / `foshan` / `yiwu`)."""
    clean = (hub_id or '').strip().lower()
    if clean not in SOURCING_HUB_IDS:
        raise FactFailure('unknown_sourcing_hub')
    path = Path(directory) / f'{clean}.v1.json'
    try:
        raw = path.read_bytes()
    except OSError:
        raise FactFailure('sourcing_knowledge_unavailable') from None
    try:
        doc = json.loads(
            raw.decode('utf-8'),
            object_pairs_hook=reject_duplicates(FactFailure, 'duplicate_sourcing_key'),
        )
    except (ValueError, UnicodeError):
        raise FactFailure('invalid_sourcing_json') from None
    if (
        not isinstance(doc, dict)
        or doc.get('version') != SOURCING_VERSION
        or doc.get('hub_id') != clean
        or not isinstance(doc.get('markets'), list)
        or not doc['markets']
        or not isinstance(doc.get('transit_cards'), list)
        or not doc['transit_cards']
    ):
        raise FactFailure('invalid_sourcing_knowledge')
    comp = doc.get('compliance')
    if not isinstance(comp, dict) or comp.get('counterfeit_excluded') is not True or comp.get('adr_0010_advisory_only') is not True:
        raise FactFailure('sourcing_compliance_missing')
    assert_no_counterfeit_content(doc, context=f'hub:{clean}')
    return doc


@lru_cache(maxsize=2)
def load_all_sourcing_hubs(directory: str | None = None) -> Mapping[str, dict[str, Any]]:
    """Load and cache all 4 supply-chain sourcing hubs."""
    base = SOURCING_DIR if directory is None else Path(directory)
    return MappingProxyType({hub: load_sourcing_hub(hub, directory=base) for hub in SOURCING_HUB_IDS})


def list_sourcing_markets(
    hub_id: str | None = None,
    *,
    directory: Path | None = None,
) -> list[dict[str, Any]]:
    """Return compliant market entries for a single hub or all 4 hubs."""
    if hub_id is not None:
        doc = load_sourcing_hub(hub_id, directory=SOURCING_DIR if directory is None else directory)
        return [dict(m, hub_id=doc['hub_id'], adcode=doc['adcode']) for m in doc['markets']]
    hubs = load_all_sourcing_hubs(None if directory is None else str(directory))
    out: list[dict[str, Any]] = []
    for doc in hubs.values():
        for market in doc['markets']:
            out.append(dict(market, hub_id=doc['hub_id'], adcode=doc['adcode']))
    return out


def search_sourcing_markets(
    query: str,
    *,
    hub_id: str | None = None,
    directory: Path | None = None,
) -> list[dict[str, Any]]:
    """Case-insensitive substring search over compliant sourcing markets; rejects counterfeit queries."""
    assert_no_counterfeit_content(query, context='search_query')
    needle = (query or '').strip().casefold()
    markets = list_sourcing_markets(hub_id, directory=directory)
    if not needle:
        return markets
    hits: list[dict[str, Any]] = []
    for market in markets:
        blob = ' '.join([
            str(market.get('name_zh', '')),
            str(market.get('name_en', '')),
            str(market.get('category', '')),
            *(f"{fl.get('focus_zh', '')} {fl.get('focus_en', '')}" for fl in market.get('floors', ())),
        ]).casefold()
        if needle in blob:
            hits.append(market)
    return hits
