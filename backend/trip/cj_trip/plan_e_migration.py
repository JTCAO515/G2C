"""Build 109 WS-4 (P12): zero-tombstone incremental upgrade guard for Trip documents.

Contract invariant (P12 / R08):
- ``items[]`` and every ``items[].id`` MUST remain intact across schema/UI upgrades to Plan E.
- Renaming ``items[]`` to ``stops[]`` is strictly forbidden: ``autosave.items()`` reads ``items``
  and treats missing ids as user deletions, turning every existing stop into a deletion tombstone.
- Pure version migration MUST produce ``new_tombstones == 0`` and preserve 100% of ``items[].id``.
"""
import copy
import json

from . import autosave


def upgrade_document_plan_e_compat(document):
    """Return a Plan E compatible copy of a structured.3/.4 Trip document.

    Preserves the ``items`` key and every ``items[].id`` byte-for-byte without renaming
    to ``stops`` or mutating existing item identities, so pure upgrade produces 0 tombstones.
    """
    if type(document) is not dict:
        raise ValueError('trip document object required')
    if 'stops' in document and 'items' not in document:
        raise ValueError('P12 violation: items[] must never be renamed to stops[]')
    if type(document.get('items')) is not list:
        raise ValueError('trip document items[] array required')
    upgraded = copy.deepcopy(document)
    verify_zero_tombstone_upgrade(document, upgraded)
    return upgraded


def verify_zero_tombstone_upgrade(previous_doc, upgraded_doc):
    """Assert that upgrading ``previous_doc`` -> ``upgraded_doc`` preserves ``items[]``,
    all ``items[].id`` values, and produces ``new_tombstones == 0``.

    Returns a diagnostic dict ``{source_count, upgraded_count, new_tombstones, preserved_ids}``.
    Raises ``ValueError`` on any P12 violation (including renaming ``items`` -> ``stops``).
    """
    if type(previous_doc) is not dict or type(upgraded_doc) is not dict:
        raise ValueError('trip document objects required')
    if 'items' not in previous_doc or type(previous_doc.get('items')) is not list:
        raise ValueError('source document missing items[]')
    if 'stops' in upgraded_doc and 'items' not in upgraded_doc:
        dead = autosave.tombstones(autosave.USER, autosave.items(previous_doc), autosave.items(upgraded_doc))
        raise ValueError(f'P12 violation: items[] renamed to stops[] (new_tombstones={len(dead)})')
    if 'items' not in upgraded_doc or type(upgraded_doc.get('items')) is not list:
        raise ValueError('upgraded document missing items[]')
    if 'stops' in upgraded_doc:
        raise ValueError('P12 violation: top-level stops[] key is forbidden alongside items[]')

    prev_items = autosave.items(previous_doc)
    next_items = autosave.items(upgraded_doc)
    prev_ids = [item.get('id') for item in prev_items]
    next_ids = [item.get('id') for item in next_items]
    dead = autosave.tombstones(autosave.USER, prev_items, next_items)
    if len(dead) != 0:
        raise ValueError(f'P12 violation: pure upgrade created {len(dead)} new tombstones')
    if prev_ids != next_ids:
        raise ValueError(f'P12 violation: items[].id changed during upgrade ({prev_ids!r} != {next_ids!r})')
    return dict(
        source_count=len(prev_items),
        upgraded_count=len(next_items),
        new_tombstones=len(dead),
        preserved_ids=tuple(next_ids),
    )


def verify_zero_tombstone_bytes(previous_bytes, upgraded_bytes):
    """Convenience wrapper accepting UTF-8 JSON bytes."""
    return verify_zero_tombstone_upgrade(json.loads(previous_bytes), json.loads(upgraded_bytes))
