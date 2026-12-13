"""#3051. Only reviewed descriptions may differ from a frozen account registry."""
import json
import logging

from .control_records import STORE
from .registry import FrozenRegistry

DESCRIPTIVE_LEAF_KEYS = frozenset({
    'sensitive_fields', 'retention', 'retention_details', 'retention_category', 'owner_line',
})
DESCRIPTIVE_TOP_KEYS = frozenset({
    'version', 'evidence_tree', 'candidate_sources', 'production_activation',
})

_log = logging.getLogger(__name__)


def _semantic_document(raw):
    # Both documents have passed freeze (including duplicate/mixed-tree checks).
    # Preserve numeric tokens: Python equality otherwise conflates true with 1
    # and can round two different JSON numbers to the same float.
    def number(token):
        return (token,)

    document = json.loads(raw, parse_int=number, parse_float=number, parse_constant=number)
    for key in DESCRIPTIVE_TOP_KEYS:
        document.pop(key, None)

    def strip_leaf(node):
        children = node.get('objects', [])
        if children and isinstance(children[0], dict):
            for child in children:
                strip_leaf(child)
        else:
            for key in DESCRIPTIVE_LEAF_KEYS:
                node.pop(key, None)

    for store in document['stores']:
        if store['id'] != STORE:
            strip_leaf(store)
    return document


def compatible(stored: FrozenRegistry, current: FrozenRegistry) -> bool:
    def coverage(manifest):
        return (manifest.inventory, manifest.versions, manifest.retained_controls,
                tuple((e.registry_id, e.protocol, e.hook_available) for e in manifest.entries))

    return (not stored.gaps and not current.gaps and coverage(stored) == coverage(current)
            and _semantic_document(stored.raw) == _semantic_document(current.raw))


def account_registry(stored, current):
    """Only called for the verified, fenced original. Mismatch still goes through audit."""
    if (stored.raw, stored.inventory, stored.versions) == (current.raw, current.inventory, current.versions):
        return current
    if compatible(stored, current):
        _log.info('cleanup account registry pinned count=1')
        return stored
    _log.warning('cleanup account registry drift refused count=1')
    return current
