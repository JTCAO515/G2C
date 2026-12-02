"""Send a memory-bearing and an ordinary Lio message for one user, wait, then save that user's timeline JSON.

  python timeline_equiv.py send            # in a loadgen container
  python timeline_equiv.py read OUT.json
"""
import json, sys, time, urllib.request

API = 'http://api:8765'
tokens = json.load(open('/rig/tokens.json'))
token = tokens[sorted(tokens)[0]]
H = {'Authorization': 'Bearer ' + token}


def call(method, path, body=None):
    req = urllib.request.Request(API + path, data=body, method=method, headers=dict(H, **({'Content-Type': 'application/octet-stream'} if body else {})))
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


if sys.argv[1] == 'send':
    ids = []
    for i, text in enumerate(('I prefer quieter entrances at attractions.', 'Is tap water safe to drink in Beijing?')):
        mid = f'equiv-{int(time.time())}-{i}'
        call('POST', '/v1/lio/messages', json.dumps(dict(version='LIO-message.1', message_id=mid, text=text, locale='en')).encode())
        ids.append(mid)
        for _ in range(90):
            rows = {m['message_id']: m for m in call('GET', '/v1/lio/timeline')['messages']}
            if rows.get(mid, {}).get('status') in ('completed', 'failed', 'unknown'):
                print(mid, rows[mid]['status'], 'memory' in rows[mid] and rows[mid]['memory'] is not None)
                break
            time.sleep(1)
else:
    page = call('GET', '/v1/lio/timeline')
    json.dump(page, open(sys.argv[2], 'w'), sort_keys=True, ensure_ascii=False, indent=1)
    print(len(page['messages']), 'messages;', sum(1 for m in page['messages'] if m.get('memory')), 'with memory tags')
