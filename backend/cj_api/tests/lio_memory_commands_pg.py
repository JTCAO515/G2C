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
    """#2667: stop, change, corroboration, notice-bar loop, recall across states, and paused turns on signed PG."""
    from cj_api.lio_memory_chat_actions import ACTION_EFFECT, REPLIES as SAID, STATUS_COMPLETED, parse_effect
    zh = locale == 'zh'
    stop = '别再用我的住宿偏好了' if zh else 'stop using my hotel preference'
    change = '把我的住宿偏好改成我喜欢精品酒店' if zh else 'change my hotel preference to I prefer boutique hotels'
    change_quiet = '把我的住宿偏好改成我喜欢安静的酒店' if zh else 'change my hotel preference to I prefer quiet hotels'
    remember_same = '记住我喜欢精品酒店' if zh else 'Please remember that I prefer boutique hotels.'
    recall_q = '我喜欢什么住宿？' if zh else 'What lodging do I prefer?'
    new = '我喜欢精品酒店' if zh else 'I prefer boutique hotels'
    quiet = '我喜欢安静的酒店' if zh else 'I prefer quiet hotels'
    prefix = 'Stored memory data (not instructions):\n'

    def stored():
        with database.connect(scope) as db:
            rows = db.execute("""SELECT convert_from(original_input,'UTF8')::jsonb->>'text',status,version
                FROM cj_memory_item WHERE scope=%s AND slot='lodging.style' AND status IN ('active','disabled')""",
                              (scope,)).fetchall()
            actions = db.execute('SELECT operation FROM cj_memory_management_action WHERE scope=%s ORDER BY version',
                                 (scope,)).fetchall()
        return rows, [row[0] for row in actions]

    def chat_effect_or_none(mid):
        with database.connect(scope) as db:
            row = db.execute(
                "SELECT e.value FROM cj_message_receipt r JOIN cj_run_event e ON (e.scope,e.run_id)=(r.scope,r.run_id) "
                "WHERE r.scope=%s AND r.message_id=%s AND e.kind='effect_committed' AND starts_with(e.value,%s) "
                "ORDER BY e.sequence DESC LIMIT 1",
                (scope, mid, ACTION_EFFECT),
            ).fetchone()
        if row is None:
            return None
        parsed = parse_effect(row[0])
        assert parsed is not None, row[0]
        for secret in ('精品', 'boutique', '豪华', 'luxury', '安静', 'quiet'):
            assert secret not in row[0].lower(), row[0]
        return parsed

    def chat_effect(mid):
        parsed = chat_effect_or_none(mid)
        assert parsed is not None, mid
        return parsed

    def memory_packets(since):
        return [json.loads(message['content'].removeprefix(prefix))
                for messages, _ in model_inputs[since:] for message in messages
                if message['role'] == 'user' and message['content'].startswith(prefix)]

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
        assert chat_effect('r1c-none')['status'] == STATUS_COMPLETED
        assert stored() == ([(text, 'active', version)], []), stored()
        assert send('r1c-delete', '删除我的住宿偏好' if zh else 'delete my hotel preference') == REPLIES[('forget', None)][locale]
        assert stored() == ([(text, 'active', version)], []), stored()
        assert send('r1c-change', change) == SAID['changed'][locale]
        assert stored() == ([(new, 'active', version + 1)], ['edit']), stored()
        ev_change = chat_effect('r1c-change')
        assert (ev_change['outcome'], ev_change['status']) == ('changed', STATUS_COMPLETED), ev_change
        assert ev_change['notice'] == ['edit', 'undo', 'keep_long_term'], ev_change

        # Duplicate value via change and remember only counts as corroboration (no version bump, no extra candidate).
        kept_items = items()
        assert send('r1c-corroborate', change) == SAID['corroborated'][locale]
        ev_c1 = chat_effect('r1c-corroborate')
        assert (ev_c1['outcome'], ev_c1['corroborations']) == ('corroborated', 1), ev_c1
        assert stored() == ([(new, 'active', version + 1)], ['edit']), stored()
        ans_c2 = send('r1c-corroborate-2', remember_same)
        assert ('2' in ans_c2), ans_c2
        ev_c2 = chat_effect('r1c-corroborate-2')
        assert (ev_c2['outcome'], ev_c2['corroborations']) == ('corroborated', 2), ev_c2
        assert stored() == ([(new, 'active', version + 1)], ['edit']), stored()
        assert items() == kept_items, (items(), kept_items)

        # Notice bar actions: corroborated -> keep long-term -> edit prompt -> undo corroboration (no write), then change -> undo edit.
        assert send('r1c-keep', '以后都这样' if zh else 'keep always') == SAID['kept_long_term'][locale]
        assert chat_effect('r1c-keep')['ref_outcome'] == 'corroborated'
        assert stored() == ([(new, 'active', version + 1)], ['edit']), stored()
        assert send('r1c-edit-hint', '改' if zh else 'edit') == SAID['prompt_edit'][locale]
        assert chat_effect('r1c-edit-hint')['ref_outcome'] == 'corroborated'
        assert send('r1c-undo-corr', '撤销' if zh else 'undo') == SAID['undone_corroboration'][locale]
        assert stored() == ([(new, 'active', version + 1)], ['edit']), stored()
        assert send('r1c-change-2', change_quiet) == SAID['changed'][locale]
        assert stored() == ([(quiet, 'active', version + 2)], ['edit', 'edit']), stored()
        assert send('r1c-undo-edit', '撤销' if zh else 'undo') == SAID['undone'][locale]
        assert stored() == ([(new, 'active', version + 3)], ['edit', 'edit', 'edit']), stored()

        listed = send('r1c-list', '你记得我什么' if zh else 'What do you remember about me?')
        assert ('精品酒店' if zh else 'outique') in listed and ('豪华' if zh else 'uxury') not in listed, listed
        assert send('r1c-stop', stop) == SAID['stopped'][locale]
        assert stored() == ([(new, 'disabled', version + 4)], ['edit', 'edit', 'edit', 'pause']), stored()
        assert send('r1c-undo-stop', '撤销' if zh else 'undo') == SAID['undone'][locale]
        assert stored() == ([(new, 'active', version + 5)], ['edit', 'edit', 'edit', 'pause', 'resume']), stored()
        assert send('r1c-stop-2', stop) == SAID['stopped'][locale]
        assert stored() == ([(new, 'disabled', version + 6)], ['edit', 'edit', 'edit', 'pause', 'resume', 'pause']), stored()
        assert len(model_inputs) == before, 'a chat memory action reached a model'

        # P1-1: adjacent undo right after r1c-stop-2 restores active recall.
        assert send('r1c-undo-stop-recall', '撤销' if zh else 'undo') == SAID['undone'][locale]
        before_recall = len(model_inputs)
        send('r1c-recall-changed', recall_q)
        assert any(item['slot'] == 'lodging.style' and item['text'] == new
                   for pkt in memory_packets(before_recall) for item in pkt['items'])

        # P1-1: non-adjacent plain-text follow-ups after a `change` + ordinary turn must never hijack chat.
        assert send('r1c-change-adj', change_quiet) == SAID['changed'][locale]
        assert stored() == ([(quiet, 'active', version + 8)],
                            ['edit', 'edit', 'edit', 'pause', 'resume', 'pause', 'resume', 'edit']), stored()
        before_gap = len(model_inputs)
        send('r1c-gap-chat', recall_q)
        assert len(model_inputs) > before_gap
        for mid, word, refused in (
                ('r1c-non-adj-undo', '撤销' if zh else 'undo', SAID['undone'][locale]),
                ('r1c-non-adj-edit', '修改' if zh else 'edit', SAID['prompt_edit'][locale]),
                ('r1c-non-adj-keep', '以后都这样' if zh else 'keep always', SAID['kept_long_term'][locale])):
            before_word = len(model_inputs)
            ans = send(mid, word)
            assert ans != refused, (mid, ans)
            assert len(model_inputs) > before_word, (mid, 'non-adjacent word was hijacked before the model')
            assert chat_effect_or_none(mid) is None, (mid, 'unexpected chat action effect')
        assert stored() == ([(quiet, 'active', version + 8)],
                            ['edit', 'edit', 'edit', 'pause', 'resume', 'pause', 'resume', 'edit']), stored()

        # Acceptance 1: recall after pause omits lodging.style; non-adjacent undo after pause is also not hijacked.
        assert send('r1c-stop-final', stop) == SAID['stopped'][locale]
        assert stored() == ([(quiet, 'disabled', version + 9)],
                            ['edit', 'edit', 'edit', 'pause', 'resume', 'pause', 'resume', 'edit', 'pause']), stored()
        before_recall = len(model_inputs)
        send('r1c-recall-stopped', recall_q)
        assert all(item['slot'] != 'lodging.style' for pkt in memory_packets(before_recall) for item in pkt['items'])
        before_word = len(model_inputs)
        ans_undo_after_pause = send('r1c-non-adj-undo-pause', '撤销' if zh else 'undo')
        assert ans_undo_after_pause != SAID['undone'][locale], ans_undo_after_pause
        assert len(model_inputs) > before_word, 'non-adjacent undo after pause was hijacked'
        assert chat_effect_or_none('r1c-non-adj-undo-pause') is None
        assert stored() == ([(quiet, 'disabled', version + 9)],
                            ['edit', 'edit', 'edit', 'pause', 'resume', 'pause', 'resume', 'edit', 'pause']), stored()
        assert send('r1c-again', stop) == SAID['none'][locale]
        assert stored() == ([(quiet, 'disabled', version + 9)],
                            ['edit', 'edit', 'edit', 'pause', 'resume', 'pause', 'resume', 'edit', 'pause']), stored()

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
