"""R-0 #2660 on signed PG (called from `lio_projection_pg` after a lodging preference was remembered): memory commands
are answered by the program from the real store; a pause stops extraction; "remember" yields a real candidate."""
import json
import logging
import os
import sys
from unittest.mock import patch

from cj_memory_jobs.model_v2 import SYSTEM as MEMORY_SYSTEM
from cj_message.lio_memory_commands import REPLIES
from runtime_adapter.contract import encode


def check_commands(api, headers, worker, model, model_inputs, database, scope, locale):
    zh = locale == 'zh'

    def send(mid, text):
        sent = api.post('/v1/lio/messages', headers=headers,
                        content=encode(dict(version='LIO-message.1', message_id=mid, text=text, locale=locale)))
        assert sent.status_code == 200, sent.text
        outcome, = worker.process()
        assert outcome.status == 'completed', outcome
        shown = api.get('/v1/lio/timeline', headers=headers).json()['messages'][-1]
        assert shown['message_id'] == mid and shown['status'] == 'completed', shown
        return shown['answer']

    def items():
        with database.connect(scope) as db:
            return db.execute('SELECT slot,status FROM cj_memory_item WHERE scope=%s ORDER BY slot,status', (scope,)).fetchall()

    def extraction_calls(since):
        return sum(1 for _, system in model_inputs[since:] if system == MEMORY_SYSTEM)

    audit = logging.getLogger('cj_usage.audit')
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter('audit %(message)s'))
    audit.addHandler(handler)
    audit.setLevel(logging.INFO)
    env = {'CJ_LIO_MEMORY_COMMANDS': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}
    with patch.dict(os.environ, env):
        before, stored = len(model_inputs), items()
        answer = send('r0-list', '你记得我什么' if zh else 'What do you remember about me?')
        head = '我目前保存了这些偏好：' if zh else 'These are the preferences I have saved:'
        lines = answer.split('\n')
        assert lines[0] == head and len(lines) == 3 and lines[1].startswith('- '), answer
        assert ('豪华酒店' if zh else 'uxury hotels') in lines[1], answer
        assert len(model_inputs) == before and items() == stored, 'a list command reached a model or wrote memory'

        before = len(model_inputs)
        assert send('r0-pause', '先别记' if zh else "don't remember this") == REPLIES[('pause', None)][locale]
        assert len(model_inputs) == before
        answer = send('r0-paused', '我喜欢经济型酒店。' if zh else 'I prefer budget hotels.')
        assert extraction_calls(before) == 0, ('a paused conversation called the extraction model', answer)
        assert items() == stored, ('a paused conversation wrote a suggestion', items(), stored)
        assert send('r0-resume', '恢复记忆' if zh else 'resume memory') == REPLIES[('resume', None)][locale]

        before = len(model_inputs)
        answer = send('r0-sensitive', '记住我对花生过敏' if zh else 'Please remember that I am allergic to peanuts.')
        assert answer == REPLIES[('remember', 'sensitive')][locale], answer
        assert len(model_inputs) == before and items() == stored

        answer = send('r0-remember', '记住我喜欢经济型酒店' if zh else 'Please remember that I prefer budget hotels.')
        assert answer == REPLIES[('remember', 'candidate')][locale], answer
        assert ('lodging.style', 'candidate') in items(), items()
        shown = api.get('/v1/lio/timeline', headers=headers).json()['messages'][-1]
        assert [tag['text'] for tag in shown['memory']['tags']], shown
    audit.removeHandler(handler)
    print(json.dumps(dict(case='r0-memory-commands', locale=locale, list='store', pause='no_extraction',
                          sensitive='no_model', remember='candidate_published')), flush=True)
