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


def check_chat_actions(send, items, extraction_calls, model_inputs, database, scope, locale, env):
    """#2667: stop and change from chat on the saved lodging preference, and a paused conversation over several turns."""
    from cj_api.lio_memory_chat_actions import REPLIES as SAID
    zh = locale == 'zh'
    stop = '别再用我的住宿偏好了' if zh else 'stop using my hotel preference'
    change = '把我的住宿偏好改成我喜欢精品酒店' if zh else 'change my hotel preference to I prefer boutique hotels'

    def stored():
        with database.connect(scope) as db:
            rows = db.execute("""SELECT convert_from(original_input,'UTF8')::jsonb->>'text',status,version
                FROM cj_memory_item WHERE scope=%s AND slot='lodging.style' AND status IN ('active','disabled')""",
                              (scope,)).fetchall()
            actions = db.execute('SELECT operation FROM cj_memory_management_action WHERE scope=%s ORDER BY version',
                                 (scope,)).fetchall()
        return rows, [row[0] for row in actions]

    (text, status, version), = stored()[0]
    assert status == 'active' and stored()[1] == [], stored()
    with patch.dict(os.environ, env):
        # Switch absent: R-0's sentence, nothing written.
        os.environ.pop('CJ_LIO_MEMORY_CHAT_ACTIONS', None)
        assert send('r1c-off', stop) == REPLIES[('forget', None)][locale]
        assert stored() == ([(text, 'active', version)], []), stored()
    with patch.dict(os.environ, dict(env, CJ_LIO_MEMORY_CHAT_ACTIONS='on')):
        before = len(model_inputs)
        other = '别再用我的节奏偏好了' if zh else 'stop using my pace preference'
        assert send('r1c-none', other) == SAID['none'][locale]
        assert stored() == ([(text, 'active', version)], []), stored()
        assert send('r1c-delete', '删除我的住宿偏好' if zh else 'delete my hotel preference') == REPLIES[('forget', None)][locale]
        assert stored() == ([(text, 'active', version)], []), stored()
        assert send('r1c-change', change) == SAID['changed'][locale]
        new = '我喜欢精品酒店' if zh else 'I prefer boutique hotels'
        assert stored() == ([(new, 'active', version + 1)], ['edit']), stored()
        listed = send('r1c-list', '你记得我什么' if zh else 'What do you remember about me?')
        assert ('精品酒店' if zh else 'outique') in listed and ('豪华' if zh else 'uxury') not in listed, listed
        assert send('r1c-stop', stop) == SAID['stopped'][locale]
        assert stored() == ([(new, 'disabled', version + 2)], ['edit', 'pause']), stored()
        assert send('r1c-again', stop) == SAID['none'][locale]
        assert stored() == ([(new, 'disabled', version + 2)], ['edit', 'pause']), stored()
        assert len(model_inputs) == before, 'a chat memory action reached a model'

        # Acceptance 2: nothing said while paused is kept, over several turns and several kinds of preference.
        before, kept = len(model_inputs), items()
        assert send('r1c-pause', '先别记' if zh else "don't remember this") == REPLIES[('pause', None)][locale]
        for number, said in enumerate(('我喜欢慢节奏的旅行。', '我喜欢博物馆。', '我喜欢川菜。') if zh else
                                      ('I prefer slow-paced trips.', 'I like museums.', 'I prefer Sichuan food.')):
            send('r1c-paused-' + str(number), said)
            assert extraction_calls(before) == 0 and items() == kept, (said, items(), kept)
        assert send('r1c-resume', '恢复记忆' if zh else 'resume memory') == REPLIES[('resume', None)][locale]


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
    check_chat_actions(send, items, extraction_calls, model_inputs, database, scope, locale, env)
    audit.removeHandler(handler)
    print(json.dumps(dict(case='r0-memory-commands', locale=locale, list='store', pause='no_extraction',
                          sensitive='no_model', remember='candidate_published')), flush=True)
