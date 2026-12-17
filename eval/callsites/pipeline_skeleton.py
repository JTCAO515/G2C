"""Call point 9, first half (#2650, from #1763): the trip pipeline's skeleton call.

System prompt, payload (`skeleton_data`), the strict json_schema, the output limit and the validator are imported from
production. Three differences from the production request: production prepends the conversation through `host._input`,
here it is the traveler's one sentence followed by the same data object; the schema is also appended to the system
prompt for every candidate, the strict one included, because json_object candidates get no server-side schema; and the
sentences cj_agent.provider appends to a system prompt are not added. `format_ok`: the output validates as the production `Skeleton` schema.
`correct`: production's `parse_skeleton` accepts it (every day once, code-selected sight counts and meal periods,
distinct stops). Whether the named venues exist is not checked: that is the map lookup's job and needs Gaode.
The wording call (second half of row 9) is not covered. Nothing is sent without --real.
"""
import json
from pathlib import Path

from pydantic import ValidationError

from cj_agent.provider import M4_REAL_OUTPUT_TOKENS
from cj_api.lio_pipeline_model import SKELETON_SYSTEM, skeleton_data
from cj_api.lio_pipeline_skeleton import CapacityExceeded, SkeletonUnavailable, parse_skeleton, recipes
from cj_message.lio_exploration_schema import response_format
from cj_message.lio_pipeline_schema import SKELETON, Skeleton
from cj_needs.domain import InvalidInput, decode

from .core import Score

CASES = Path(__file__).with_name('pipeline_skeleton_cases.v1.json')
MAX_TOKENS = M4_REAL_OUTPUT_TOKENS   # a structured exploration call gets the whole real-output limit


def expected(case):
    return recipes(case['days'], case['pace'], light_first=case['light_first'], light_last=case['light_last'])


class PipelineSkeleton:
    name = 'model.lio_exploration.1:skeleton'

    def cases(self, path=CASES):
        cases = json.loads(Path(path).read_text(encoding='utf-8'))['cases']
        if len({case['id'] for case in cases}) != len(cases):
            raise ValueError('duplicate case id')
        for case in cases:
            if case['locale'] not in ('zh', 'en') or not expected(case):
                raise ValueError(f"{case['id']}: zh or en and a usable recipe")
        return cases

    def request(self, case):
        data = skeleton_data(dict(city=case['city'], duration_days=case['days'], pace=case['pace']), expected(case),
                             locale=case['locale'])
        schema = response_format(SKELETON)
        # json_object candidates get no server-side schema, so the schema also travels in the prompt for every candidate
        system = SKELETON_SYSTEM + '\nJSON schema:\n' + json.dumps(schema['json_schema']['schema'], ensure_ascii=False)
        return dict(system=system, max_tokens=MAX_TOKENS, response_format=schema,
                    messages=[dict(role='user', content=case['text'] + '\n' + json.dumps(data, ensure_ascii=False))])

    def failed_extra(self, case):
        return {}

    def score(self, case, text):
        raw = text.encode()
        try:
            Skeleton.model_validate(decode(raw))
        except (ValidationError, InvalidInput) as error:
            return Score(False, False, f'schema: {type(error).__name__}')
        try:
            parse_skeleton(raw, expected(case), id_prefix='eval')
        except (SkeletonUnavailable, CapacityExceeded) as error:
            return Score(True, False, str(error))
        return Score(True, True)
