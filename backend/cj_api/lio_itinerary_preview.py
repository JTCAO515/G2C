"""Pure read-only itinerary preview reader (Spec §6.1 stateless port).

Extracted from the retired legacy planning module so dialogue read routes inspect
historical `lio_itinerary_preview.1:` effects without importing `local_lio_planning`
or `local_lio_national`. Carries zero routing authority and zero write capability.
"""
from __future__ import annotations

from hashlib import sha256
import json
import re

from cj_message.lio_context import (
    DISCUSSION_MAX_PREVIEW_DAYS,
    DISCUSSION_VISIT_PERIODS,
    DISCUSSION_VISIT_VERBS,
    display_answer,
)
from cj_needs.domain import InvalidInput, decode

ITINERARY_PREVIEW_VERSION = 'LIO-itinerary-preview.1'
_ITINERARY_PREVIEW_EFFECT = 'lio_itinerary_preview.1:'
_CANCELLED_PLACE = re.compile(
    r'取消|停办|暂停|停运|停业|闭馆|关闭|不开放|无法参观'
    r'|\b(?:cancel(?:l?ed|l?ation)|closed|suspended|no visit|no access|not open)\b',
    re.I,
)


def _preview_line(text, limit):
    return (
        type(text) is str
        and text == text.strip()
        and text.isprintable()
        and 0 < len(text.encode('utf-8')) <= limit
    )


def _preview_days(value, count):
    if type(value) is not list or not 1 <= count <= DISCUSSION_MAX_PREVIEW_DAYS or len(value) != count:
        return None
    for index, day in enumerate(value, 1):
        if (
            type(day) is not dict
            or day.keys() != {'day_index', 'activities'}
            or type(day['day_index']) is not int
            or day['day_index'] != index
            or type(day['activities']) is not list
            or not 1 <= len(day['activities']) <= 8
        ):
            return None
        for activity in day['activities']:
            if (
                type(activity) is not dict
                or activity.keys() != {'place_name', 'verb', 'period'}
                or not _preview_line(activity['place_name'], 240)
                or _CANCELLED_PLACE.search(activity['place_name']) is not None
                or type(activity['verb']) is not str
                or activity['verb'] not in DISCUSSION_VISIT_VERBS
                or activity['period'] is not None
                and (
                    type(activity['period']) is not str
                    or activity['period'] not in DISCUSSION_VISIT_PERIODS
                )
            ):
                return None
    return value


def _preview_digest(text, days):
    raw = json.dumps((text, days), ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    return sha256(raw.encode()).hexdigest()


def read_itinerary_preview(state, locale):
    """Read and integrity-verify a historical itinerary preview effect from completed RUN state."""
    if (
        state is None
        or state.status != 'completed'
        or state.draft_outcome is not None
        or state.trip_proposal_published
        or not state.text.strip()
        or display_answer(state.text, locale) != state.text
    ):
        return None
    records = [
        entry.removeprefix(_ITINERARY_PREVIEW_EFFECT)
        for entry in state.effects
        if entry.startswith(_ITINERARY_PREVIEW_EFFECT)
    ]
    if len(records) != 1:
        return None
    try:
        record = decode(records[0].encode())
        if (
            type(record) is not dict
            or record.keys() != {'content_sha256', 'days'}
            or type(record['days']) is not list
            or record['content_sha256'] != _preview_digest(state.text, record['days'])
        ):
            return None
        days = _preview_days(record['days'], len(record['days']))
    except (InvalidInput, UnicodeError):
        return None
    if days is None:
        return None
    return dict(
        destination=None,
        days=[
            dict(
                day_index=day['day_index'],
                activities=[
                    dict(place_name=activity['place_name'], cancelled=False)
                    for activity in day['activities']
                ],
            )
            for day in days
        ],
    )
