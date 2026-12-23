"""#1883 formal sign-in worker logic (cj_auth.formal_signin) on a fresh restricted PG (pg_suites formal_signin).

Locally generated RSA keys sign Apple- and Google-shaped ID tokens; a capturing mailer stands in for email.
Covers ADR-0011 L0: tampered/expired/wrong key/aud/iss/azp, nonce mismatch and replay; code wrong, spent,
replayed, link code bound to its identity; unverified email never merges; every merge branch; admission;
pool exhaustion; concurrent first sign-in; erasure racing a sign-in (write order, review P2-4).
Synthetic values only; the cluster owner is used only for setup and inspection.
"""
import json
import os
from pathlib import Path
import sys
import threading
import time

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
from cj_auth.formal_signin import (Configuration, Denied, FormalSignin, LinkRequired, NotOpen, ProviderProfile,  # noqa: E402
                                   Unavailable, nonce_hash)
from cj_auth.signin_cleanup import SigninIdentityHook  # noqa: E402
from cj_cleanup.coordinator import Coordinator  # noqa: E402
from cj_cleanup.core import digest, encode  # noqa: E402
from cj_cleanup.hooks_v1_1 import Selection  # noqa: E402
from cj_cleanup.registry import freeze  # noqa: E402
from cj_cleanup.store import Store  # noqa: E402

PREFIX = 'local:https://local.g2c.invalid:m4-synthetic-demo-'
APPLE_AUD, GOOGLE_AUD = 'space.go2china.app', 'synthetic-ios-client.apps.googleusercontent.com'
APPLE_WEB = 'space.go2china.demo-web'
GOOGLE_WEB = '123456789012-abcdefghijklmnopqrstuvwx.apps.googleusercontent.com'
KEY, OTHER = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))


class Mail:
    """Email codes are sent off the request path (timing, P2 review P2-4): wait() for the expected count."""
    def __init__(self):
        self.sent, self.changed = [], threading.Condition()

    def send_code(self, email, code, language):
        with self.changed:
            self.sent.append((email, code, language))
            self.changed.notify_all()

    def wait(self, count, timeout=5):
        with self.changed:
            assert self.changed.wait_for(lambda: len(self.sent) >= count, timeout), (count, self.sent)
        time.sleep(0.2)  # and no more than that
        return self.sent


def token(provider, sub, nonce, *, key=KEY, kid='k1', email=None, verified=True, aud=None, iss=None, exp=600,
          azp=None, hd=None, extra=None):
    now = int(time.time())
    claims = dict(iss=iss or ('https://appleid.apple.com' if provider == 'apple' else 'https://accounts.google.com'),
                  aud=aud or (APPLE_AUD if provider == 'apple' else GOOGLE_AUD), sub=sub, iat=now - 5, exp=now + exp,
                  nonce=nonce_hash(nonce))
    if email is not None:
        claims.update(email=email, email_verified='true' if provider == 'apple' and verified else verified)
    if azp is not None:
        claims['azp'] = azp
    if hd is not None:
        claims['hd'] = hd
    claims.update(extra or {})
    return jwt.encode(claims, key, algorithm='RS256', headers={'kid': kid})


def main(config):
    owner = lambda: psycopg.connect(**config)
    worker = lambda: psycopg.connect(**dict(config, user='cj_signin_worker'))
    cleanup = lambda: psycopg.connect(**dict(config, user='cj_local_cleanup'))
    keys = lambda kid: KEY.public_key() if kid == 'k1' else None
    profiles = dict(apple=ProviderProfile('apple', APPLE_AUD, keys), google=ProviderProfile('google', GOOGLE_AUD, keys))
    allowed = set()
    log = []

    def service(admission='open', methods=('apple', 'google', 'email'), provider_profiles=profiles):
        conf = Configuration(methods, admission, frozenset(allowed), b'i' * 32, b'c' * 32, provider_profiles)
        return FormalSignin(conf, worker, mail, log=log.append)

    def pool(*suffixes):
        with owner() as conn:
            for s in suffixes:
                conn.execute('INSERT INTO cj_signin_pool(scope) VALUES (%s)', (PREFIX + s,))

    def apple(svc, sub, **kw):
        n = svc.issue_nonce('apple')
        return svc.sign_in_token('apple', n['nonce_id'], n['nonce'], token('apple', sub, n['nonce'], **kw))

    def google(svc, sub, **kw):
        n = svc.issue_nonce('google')
        return svc.sign_in_token('google', n['nonce_id'], n['nonce'], token('google', sub, n['nonce'], **kw))

    def denied(fn, *args, kind=Denied):
        try:
            fn(*args)
        except kind:
            return True
        return False

    mail = Mail()
    pool(*(f'{n:012d}' for n in range(1, 9)))

    # 1. Closed admission: unknown identities never take an account; no email is sent.
    closed = service('closed')
    assert denied(apple, closed, 'apple-1', kind=NotOpen)
    challenge = closed.email_challenge('Nobody@Example.invalid', 'en')
    time.sleep(0.3)
    assert mail.sent == [] and set(challenge) == {'challenge_id', 'expires_at'}
    assert denied(closed.sign_in_code, 'email', challenge['challenge_id'], '000000')
    with owner() as conn:
        assert conn.execute("SELECT count(*) FROM cj_signin_pool WHERE state<>'unbound'").fetchone() == (0,)
    print('PASS closed admission: unknown identity 403, email answer identical but nothing sent, no pool account used')

    # 2. Open: Apple first sign-in takes one account and binds Apple + verified email in one transaction.
    svc = service()
    a = apple(svc, 'apple-1', email='Traveller@Example.invalid')
    assert a.startswith(PREFIX) and apple(svc, 'apple-1', email='traveller@example.invalid') == a
    with owner() as conn:
        assert conn.execute('SELECT provider FROM cj_signin_identity WHERE scope=%s ORDER BY 1', (a,)).fetchall() == [('apple',), ('email',)]
        assert conn.execute("SELECT count(*) FROM cj_signin_pool WHERE state='bound'").fetchone() == (1,)
    print('PASS first Apple sign-in binds Apple and its verified email to one pool account; the next sign-in returns it')

    # 3. Token negatives (each with a fresh nonce): nothing is bound.
    n = svc.issue_nonce('apple')
    good = token('apple', 'apple-1', n['nonce'])
    cases = [token('apple', 'apple-1', n['nonce'], key=OTHER),            # wrong key
             token('apple', 'apple-1', n['nonce'], kid='k2'),             # unknown kid
             token('apple', 'apple-1', n['nonce'], aud='other.app'),      # wrong audience
             token('apple', 'apple-1', n['nonce'], iss='https://accounts.google.com'),
             token('apple', 'apple-1', n['nonce'], exp=-120),             # expired beyond leeway
             token('apple', 'apple-1', 'x' * 43),                         # nonce mismatch
             good[:-4] + ('AAAA' if not good.endswith('AAAA') else 'BBBB'),  # tampered signature
             jwt.encode(dict(sub='apple-1'), 'secret', algorithm='HS256', headers={'kid': 'k1'})]
    for bad in cases:
        assert denied(svc.sign_in_token, 'apple', n['nonce_id'], n['nonce'], bad)
    assert svc.sign_in_token('apple', n['nonce_id'], n['nonce'], good) == a   # the nonce survived the refusals
    assert denied(svc.sign_in_token, 'apple', n['nonce_id'], n['nonce'], good)  # replay
    g = svc.issue_nonce('google')
    assert denied(svc.sign_in_token, 'google', g['nonce_id'], g['nonce'],
                  token('google', 'g-1', g['nonce'], azp='someone-else'))
    assert denied(svc.sign_in_token, 'google', g['nonce_id'], g['nonce'],
                  token('google', 'g-1', g['nonce'], iss='https://evil.example'))
    print('PASS token refusals: wrong key/kid, audience, issuer, expired, nonce mismatch, tampered, HS256, Google azp; '
          'nonce single use (replay refused)')

    # 4. Google with the same verified Gmail-held email: never merged automatically; link code to that email.
    b = google(svc, 'g-2', email='trip@gmail.com')  # new account, verified gmail
    assert b != a

    # Same provider/subject owns one account when explicitly signed for either registered client.
    # An unchanged, native-only deployment must still reject both web clients.
    dual = service(provider_profiles={
        'apple': ProviderProfile('apple', APPLE_AUD, keys, web_audience=APPLE_WEB),
        'google': ProviderProfile('google', GOOGLE_AUD, keys, web_audience=GOOGLE_WEB)})
    assert denied(lambda: apple(svc, 'apple-1', aud=APPLE_WEB))
    assert denied(lambda: google(svc, 'g-2', aud=GOOGLE_WEB, azp=GOOGLE_WEB))
    assert apple(dual, 'apple-1', aud=APPLE_WEB) == a
    assert google(dual, 'g-2', aud=GOOGLE_WEB, azp=GOOGLE_WEB) == b
    assert google(dual, 'g-2', aud=GOOGLE_AUD, azp=GOOGLE_AUD) == b
    n_web = dual.issue_nonce('google')
    sign = lambda **kw: token('google', 'g-2', n_web['nonce'], **kw)
    for bad in (sign(aud=GOOGLE_WEB, azp=GOOGLE_AUD), sign(aud=GOOGLE_AUD, azp=GOOGLE_WEB),
                sign(aud=[GOOGLE_WEB], azp=GOOGLE_WEB), sign(aud=[GOOGLE_AUD,GOOGLE_WEB]),
                sign(aud=APPLE_WEB), sign(aud=GOOGLE_WEB, iss='https://appleid.apple.com'),
                sign(aud=GOOGLE_WEB, key=OTHER), sign(aud=GOOGLE_WEB, exp=-120),
                token('google','g-2','x'*43,aud=GOOGLE_WEB)):
        assert denied(dual.sign_in_token,'google',n_web['nonce_id'],n_web['nonce'],bad)
    assert denied(lambda: apple(dual,'apple-1',aud=GOOGLE_WEB))
    # Review of #2974: an Apple audience array, each provider given the other's native client, Google's web client
    # without azp (accepted, as on the native client).
    assert denied(lambda: apple(dual, 'apple-1', aud=[APPLE_WEB]))
    assert denied(lambda: apple(dual, 'apple-1', aud=[APPLE_AUD, APPLE_WEB]))
    assert denied(lambda: apple(dual, 'apple-1', aud=GOOGLE_AUD))
    assert denied(lambda: google(dual, 'g-2', aud=APPLE_AUD))
    assert google(dual, 'g-2', aud=GOOGLE_WEB) == b
    good_web = sign(aud=GOOGLE_WEB, azp=GOOGLE_WEB)
    assert dual.sign_in_token('google',n_web['nonce_id'],n_web['nonce'],good_web) == b
    assert denied(dual.sign_in_token,'google',n_web['nonce_id'],n_web['nonce'],good_web)
    print('PASS native and explicitly registered web clients resolve the same two owner accounts; '
          'wrong/multiple audiences, crossed azp, forged/expired/wrong issuer/nonce and replay denied')
    before = len(mail.sent)
    try:
        apple(svc, 'apple-2', email='trip@gmail.com')
    except LinkRequired as link:
        pending = link
    else:
        raise AssertionError('verified email held by another account merged silently')
    to, code, _ = mail.wait(before + 1)[-1]
    assert to == 'trip@gmail.com'
    wrong = '000000' if code != '000000' else '111111'
    assert denied(svc.sign_in_code, 'link', pending.challenge_id, wrong)
    assert svc.sign_in_code('link', pending.challenge_id, code) == b
    assert apple(svc, 'apple-2', email='trip@gmail.com') == b
    assert denied(svc.sign_in_code, 'link', pending.challenge_id, code)   # spent
    with owner() as conn:
        assert conn.execute('SELECT provider FROM cj_signin_identity WHERE scope=%s ORDER BY 1', (b,)).fetchall() == [
            ('apple',), ('email',), ('google',)]
    print('PASS held verified email: Apple gets 409 with a code sent to that email, wrong code refused, right code '
          'links Apple to the holder, spent code refused')

    # 5. Unverified or non-matchable emails never merge: Apple relay, Google non-gmail without hd, unverified.
    c = apple(svc, 'apple-3', email='abc@privaterelay.appleid.com')
    d = google(svc, 'g-3', email='trip@gmail.com', verified=False)
    e = google(svc, 'g-4', email='person@company.invalid')
    f = google(svc, 'g-5', email='person@company.invalid', hd='company.invalid')
    assert len({a, b, c, d, e, f}) == 6
    with owner() as conn:
        for scope in (c, d, e):
            assert conn.execute("SELECT count(*) FROM cj_signin_identity WHERE scope=%s AND provider='email'",
                                (scope,)).fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM cj_signin_identity WHERE scope=%s AND provider='email'",
                            (f,)).fetchone() == (1,)
    print('PASS unverified email (relay, verified=false, non-Google domain without hd) takes part in nothing; '
          'Google hd counts as verified')

    # 6. Email code: holder signs in; wrong code counts; 5 wrong spends it; rate limit per email.
    mail.sent.clear()
    ch = svc.email_challenge('TRIP@gmail.com ', 'zh')
    (to, code, language), = mail.wait(1)
    assert (to, language) == ('trip@gmail.com', 'zh')
    assert svc.sign_in_code('email', ch['challenge_id'], code) == b
    assert denied(svc.sign_in_code, 'email', ch['challenge_id'], code)  # replay
    spent_wrong = '000000' if code != '000000' else '111111'
    assert denied(svc.sign_in_code, 'email', ch['challenge_id'], spent_wrong)  # spent + wrong: 401, not a trigger 503
    ch = svc.email_challenge('trip@gmail.com', 'en')
    code = mail.wait(2)[-1][1]
    wrong = '000000' if code != '000000' else '111111'
    for _ in range(5):
        assert denied(svc.sign_in_code, 'email', ch['challenge_id'], wrong)
    assert denied(svc.sign_in_code, 'email', ch['challenge_id'], code)  # spent by 5 failures
    before = len(mail.sent)
    for _ in range(5):
        svc.email_challenge('limit@example.invalid', 'en')
    sent = len(mail.wait(before + 5))
    svc.email_challenge('limit@example.invalid', 'en')
    time.sleep(0.3)
    assert len(mail.sent) == sent  # 6th in the hour silently not sent
    print('PASS email code: holder signs in, replay refused, 5 wrong attempts spend it, 6th code per hour not sent')

    # 7. Allowlist admission: only listed verified emails open an account.
    listed = service('allowlist')
    allowed.add(listed.email_digest('listed@gmail.com'))
    listed = service('allowlist')
    try:
        google(listed, 'g-9', email='unlisted@gmail.com')
    except NotOpen:
        pass
    else:
        raise AssertionError('unlisted email admitted')
    assert google(listed, 'g-10', email='listed@gmail.com').startswith(PREFIX)
    print('PASS allowlist: only listed verified emails open an account; existing identities still sign in')

    # 8. Concurrent first sign-in of one identity: one account, one binding.
    results, errors = [], []
    nonces = [svc.issue_nonce('apple') for _ in range(4)]

    def race(n):
        try:
            results.append(svc.sign_in_token('apple', n['nonce_id'], n['nonce'], token('apple', 'apple-race', n['nonce'])))
        except Exception as exc:  # noqa: BLE001 - a lost race may report Unavailable
            errors.append(exc)
    threads = [threading.Thread(target=race, args=(n,)) for n in nonces]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    assert results and len(set(results)) == 1 and all(isinstance(e, Unavailable) for e in errors), (results, errors)
    with owner() as conn:
        assert conn.execute("SELECT count(*) FROM cj_signin_identity WHERE provider='apple' AND scope=%s",
                            (results[0],)).fetchone() == (1,)
    print('PASS concurrent first sign-in of one identity: exactly one account bound, no second pool account')

    # 8b. ADR-0017 site-wide daily caps, counted by cj_signin_worker over the last 24 hours: at the account cap a new
    # identity gets 503 and no pool row moves; at the mail cap no code row is written and nothing is sent.
    pool('800000000001')  # section 8 bound the first eight; section 9 binds this one before the pool runs out
    with owner() as conn:
        opened = conn.execute("SELECT count(*) FROM cj_signin_pool WHERE bound_at > now()-interval '1 day'").fetchone()[0]
        mailed = conn.execute("SELECT count(*) FROM cj_signin_challenge WHERE kind IN ('email_code','link_code') "
                              "AND created_at > now()-interval '1 day'").fetchone()[0]
        unbound = conn.execute("SELECT count(*) FROM cj_signin_pool WHERE state='unbound'").fetchone()[0]
    assert opened >= 1 and mailed >= 1 and unbound >= 1, (opened, mailed, unbound)

    def capped(**caps):
        conf = Configuration(('apple', 'google', 'email'), 'open', frozenset(allowed), b'i' * 32, b'c' * 32, profiles,
                             **caps)
        return FormalSignin(conf, worker, mail, log=log.append)
    assert denied(apple, capped(daily_accounts=opened), 'daily-cap', kind=Unavailable)
    assert log[-1] == 'ACCOUNT_POOL_DAILY_CAP'
    with owner() as conn:
        assert conn.execute("SELECT count(*) FROM cj_signin_pool WHERE state='unbound'").fetchone()[0] == unbound
    before = len(mail.sent)
    answer = capped(daily_mails=mailed).email_challenge('daily-cap@example.invalid', 'en')
    assert sorted(answer) == ['challenge_id', 'expires_at'] and log[-1] == 'ACCOUNT_SIGNIN_MAIL_DAILY_CAP'
    with owner() as conn:
        assert conn.execute("SELECT count(*) FROM cj_signin_challenge WHERE challenge_id=%s",
                            (answer['challenge_id'],)).fetchone() == (0,)
    time.sleep(0.2)
    assert len(mail.sent) == before
    print('PASS daily caps: new accounts 503 with ACCOUNT_POOL_DAILY_CAP and no pool row taken; code mails answered '
          'alike with nothing written or sent and ACCOUNT_SIGNIN_MAIL_DAILY_CAP')

    # 9. Pool exhaustion: 503 and an alert line, never a bound account.
    with owner() as conn:
        left = conn.execute("SELECT count(*) FROM cj_signin_pool WHERE state='unbound'").fetchone()[0]
    for i in range(left):
        apple(svc, f'fill-{i}')
    assert denied(apple, svc, 'one-too-many', kind=Unavailable) and log[-1] == 'ACCOUNT_POOL_EXHAUSTED'
    print('PASS pool exhausted: 503 with ACCOUNT_POOL_EXHAUSTED, nobody placed in a bound account')

    # 10. Erasure racing an email sign-in paused just before its challenge write (write order, review P2-4).
    pool('900000000001')
    target = 'business/signin-identities'
    held = svc.email_digest('trip@gmail.com')
    with owner() as conn:
        victim = conn.execute("SELECT scope FROM cj_signin_identity WHERE provider='email' AND identity_digest=%s",
                              (held,)).fetchone()[0]
    mail.sent.clear()
    ch = svc.email_challenge('trip@gmail.com', 'en')
    code = mail.wait(1)[-1][1]
    paused, release = threading.Event(), threading.Event()
    pause_at = ['UPDATE cj_signin_challenge SET attempts=attempts+1,consumed_at']

    class Pausing:
        """Connection proxy: pauses the sign-in right before its challenge write."""
        def __init__(self):
            self.conn = worker()

        def __enter__(self):
            self.conn.__enter__()
            return self

        def __exit__(self, *exc):
            return self.conn.__exit__(*exc)

        def cursor(self):
            cur = self.conn.cursor()

            class Cursor:
                def execute(_, statement, *args, **kw):
                    if pause_at and statement.startswith(pause_at[0]) and not paused.is_set():
                        paused.set()
                        release.wait(30)
                    return cur.execute(statement, *args, **kw)
            return Cursor()
    pausing = Pausing
    racing = FormalSignin(Configuration(('apple', 'google', 'email'), 'open', frozenset(), b'i' * 32, b'c' * 32, profiles),
                          pausing, mail)
    outcome = {}
    signer = threading.Thread(target=lambda: outcome.update(r=_try(racing.sign_in_code, 'email', ch['challenge_id'], code)))
    signer.start()
    assert paused.wait(10), outcome
    store = Store(cleanup, digest(b'race erasure'), lambda stage: None)
    frozen = freeze(encode(dict(version='signin-race', stores=[dict(id='business', objects=[
        dict(id='signin-identities', cleanup_protocol='CLEANUP@1.1')])])), (target,), versions=('CLEANUP@1.1',))
    host = Coordinator(store, lambda: frozen, {target: SigninIdentityHook(store, victim)})
    host.create('erase-victim', digest(b'victim'), 'account', {target: {'domain_scope': victim, 'selection': {'kind': 'account'}}})
    request = host.request('erase-victim', target, victim, Selection('account'))
    erased = {}
    eraser = threading.Thread(target=lambda: erased.update(status=host.advance(request)['status']))
    eraser.start()
    time.sleep(1.0)
    release.set()
    signer.join(30)
    eraser.join(30)
    assert erased.get('status') == 'complete', (erased, outcome)
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_identity WHERE scope=%s', (victim,)).fetchone() == (0,)
        assert conn.execute('SELECT state FROM cj_signin_pool WHERE scope=%s', (victim,)).fetchone() == ('retired',)
    assert not svc.account_active(victim)
    print(f'PASS erasure racing a paused sign-in completes without deadlock (sign-in outcome: {outcome["r"]}); '
          'account retired, identities gone, renewal refused')

    # 11. Erasure racing a link sign-in paused after its identity insert, before consuming the code (P2 review P2-1).
    pool('900000000002', '900000000003')
    c = google(svc, 'g-20', email='race@gmail.com')
    before = len(mail.sent)
    try:
        apple(svc, 'apple-20', email='race@gmail.com')
    except LinkRequired as link:
        racing_link = link
    else:
        raise AssertionError('held email merged silently')
    code = mail.wait(before + 1)[-1][1]
    paused, release = threading.Event(), threading.Event()
    outcome = {}
    signer = threading.Thread(target=lambda: outcome.update(
        r=_try(racing.sign_in_code, 'link', racing_link.challenge_id, code)))
    signer.start()
    assert paused.wait(10), outcome
    store_c = Store(cleanup, digest(b'race erasure linked'), lambda stage: None)
    host_c = Coordinator(store_c, lambda: frozen, {target: SigninIdentityHook(store_c, c)})
    host_c.create('erase-linked', digest(b'linked'), 'account', {target: {'domain_scope': c, 'selection': {'kind': 'account'}}})
    request = host_c.request('erase-linked', target, c, Selection('account'))
    erased = {}
    eraser = threading.Thread(target=lambda: erased.update(status=host_c.advance(request)['status']))
    eraser.start()
    time.sleep(1.0)
    release.set()
    signer.join(30)
    eraser.join(30)
    assert not signer.is_alive() and not eraser.is_alive()
    assert erased.get('status') == 'complete', (erased, outcome)
    assert outcome['r'] in (c, 'Denied', 'Unavailable'), outcome  # _try names a deadlock 'Deadlock'
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_identity WHERE scope=%s', (c,)).fetchone() == (0,)
        assert conn.execute('SELECT count(*) FROM cj_signin_challenge WHERE link_scope=%s', (c,)).fetchone() == (0,)
    print(f'PASS erasure racing a paused link sign-in: no deadlock (sign-in outcome: {outcome["r"]}), identities and '
          'link codes gone')

    # 11b. Same race, paused earlier: after the unlocked code read, before the identity insert (the old deadlock order).
    pool('900000000007', '900000000008')
    f = google(svc, 'g-21', email='race2@gmail.com')
    before = len(mail.sent)
    try:
        apple(svc, 'apple-21', email='race2@gmail.com')
    except LinkRequired as link:
        racing_link = link
    else:
        raise AssertionError('held email merged silently')
    code = mail.wait(before + 1)[-1][1]
    paused.clear()
    release.clear()
    pause_at[0] = 'INSERT INTO cj_signin_identity'
    outcome = {}
    signer = threading.Thread(target=lambda: outcome.update(
        r=_try(racing.sign_in_code, 'link', racing_link.challenge_id, code)))
    signer.start()
    assert paused.wait(10), outcome
    store_f = Store(cleanup, digest(b'race erasure early'), lambda stage: None)
    host_f = Coordinator(store_f, lambda: frozen, {target: SigninIdentityHook(store_f, f)})
    host_f.create('erase-early', digest(b'early'), 'account', {target: {'domain_scope': f, 'selection': {'kind': 'account'}}})
    request = host_f.request('erase-early', target, f, Selection('account'))
    erased = {}
    eraser = threading.Thread(target=lambda: erased.update(status=host_f.advance(request)['status']))
    eraser.start()
    time.sleep(1.0)
    release.set()
    signer.join(30)
    eraser.join(30)
    assert not signer.is_alive() and not eraser.is_alive()
    assert erased.get('status') == 'complete', (erased, outcome)
    assert outcome['r'] in (f, 'Denied', 'Unavailable'), outcome
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_identity WHERE scope=%s', (f,)).fetchone() == (0,)
        assert conn.execute('SELECT count(*) FROM cj_signin_challenge WHERE link_scope=%s', (f,)).fetchone() == (0,)
    print(f'PASS erasure racing a link sign-in paused before its identity insert: no deadlock (outcome: {outcome["r"]})')

    # 12. An account retired by the operator (revoked) keeps its identities but never signs in or opens another.
    pool('900000000004', '900000000005')
    d = google(svc, 'g-30', email='ret@gmail.com')
    with owner() as conn:
        conn.execute("UPDATE cj_signin_pool SET state='retired' WHERE scope=%s", (d,))
    assert denied(lambda: google(svc, 'g-30', email='ret@gmail.com'))
    assert denied(lambda: apple(svc, 'apple-30', email='ret@gmail.com'))  # email held by a retired account: no link, no account
    before = len(mail.sent)
    ch = svc.email_challenge('ret@gmail.com', 'en')
    code = mail.wait(before + 1)[-1][1]
    assert denied(svc.sign_in_code, 'email', ch['challenge_id'], code)
    with owner() as conn:
        assert conn.execute("SELECT count(*) FROM cj_signin_pool WHERE state='bound' AND scope IN (%s,%s)",
                            (PREFIX + '900000000004', PREFIX + '900000000005')).fetchone() == (0,), 'no second account'
    # link codes obey the per-address limits (P2 review P2-5)
    pool('900000000006')
    e = google(svc, 'g-40', email='flood@gmail.com')
    before = len(mail.sent)
    for n in range(7):
        try:
            apple(svc, f'apple-4{n}', email='flood@gmail.com')
        except LinkRequired:
            pass
    assert len(mail.wait(before + 5)) == before + 5
    assert e.startswith(PREFIX)
    print('PASS retired account: its identities and email are refused and open no second account; link codes are '
          'limited per address like email codes')
    revocation_checks(owner, worker, cleanup)


def revocation_checks(owner, worker, cleanup):
    """#2408: Apple token staging and retries as cj_signin_worker under 0063's grants, policies and trigger."""
    from cj_auth.apple_revocation import Revocation, Sealer
    from cj_auth.signin_cleanup import purge_expired

    class Apple:
        def __init__(self):
            self.revoke_ok, self.revoked = False, []

        def exchange(self, code):
            return ('refresh-' + code, 'refresh_token') if code.startswith('good') else None

        def revoke(self, token, hint):
            self.revoked.append((token, hint))
            return self.revoke_ok

    apple, lines = Apple(), []
    service = Revocation(apple, Sealer(b'r' * 32), worker, log=lines.append)

    def count(where='true'):
        with owner() as conn:
            return conn.execute('SELECT count(*) FROM cj_signin_revocation WHERE ' + where).fetchone()[0]
    assert service.handle('bad-code-0123456789') == 'exchange_failed' and count() == 0, 'a code is never kept'
    apple.revoke_ok = True
    assert service.handle('good-code-0123456789') == 'done' and count() == 0, 'nothing kept after a revocation'
    apple.revoke_ok = False
    assert service.handle('good-code-abcdefghij') == 'staged'
    with owner() as conn:
        (ciphertext, attempts, window), = conn.execute(
            "SELECT token_ciphertext,attempts,expires_at-created_at FROM cj_signin_revocation").fetchall()
    assert b'refresh-good' not in bytes(ciphertext) and attempts == 0 and window.days == 6, 'sealed, 7 days at most'
    assert service.retry() == (0, 1) and count('attempts=1') == 1, 'a failed retry counts one attempt'
    apple.revoke_ok = True
    assert service.retry() == (1, 0) and count('done_at IS NOT NULL AND token_ciphertext IS NULL') == 1
    assert apple.revoked[-1] == ('refresh-good-code-abcdefghij', 'refresh_token'), 'the staged token is the one revoked'
    assert service.retry() == (0, 0), 'a done row is never revoked again'
    # A row the worker cannot open (sealing key changed) only counts attempts.
    other = Revocation(apple, Sealer(b'o' * 32), worker, log=lines.append)
    apple.revoke_ok = False
    assert other.handle('good-code-klmnopqrst') == 'staged'
    apple.revoke_ok = True
    assert service.retry() == (0, 1) and count('done_at IS NULL AND attempts=1') == 1
    # The worker cannot delete, rewrite or extend; retention removes done rows.
    for statement in ('DELETE FROM cj_signin_revocation',
                      "UPDATE cj_signin_revocation SET expires_at=expires_at+interval '1 day'"):
        try:
            with worker() as conn:
                conn.execute(statement)
            raise AssertionError(statement)
        except psycopg.errors.InsufficientPrivilege:
            pass
    assert purge_expired(cleanup)[1] == 1 and count() == 1, 'retention deletes the done row only'
    assert not any('good-code' in line or 'refresh-' in line for line in lines), 'no code or token in the log'
    print('PASS Apple revocation: nothing kept after a revocation or a failed exchange; a staged token is sealed, '
          'retried with counted attempts, destroyed when revoked and removed by retention')


def _try(fn, *args):
    try:
        return fn(*args)
    except Exception as exc:  # noqa: BLE001
        if isinstance(exc.__cause__, psycopg.errors.DeadlockDetected):
            return 'Deadlock'
        return type(exc).__name__


if __name__ == '__main__':
    main(json.loads(Path(os.environ['CJ_E2E_CONNINFO']).read_text()))
