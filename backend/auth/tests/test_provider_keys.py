"""Apple/Google key sets for formal sign-in (#1883): adapter over the bounded JWKS provider."""
import json
import time

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
import pytest

from cj_auth.formal_signin import Denied, ProviderProfile, Unavailable, nonce_hash
from cj_auth.provider_keys import ENDPOINTS, ProviderKeys

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Response:
    def __init__(self, data, url, status=200):
        self.status, self.final_url, self.content_type = status, url, 'application/json'
        self.chunks = [data]

    def close(self):
        pass


class Transport:
    def __init__(self, provider):
        self.url, self.calls, self.fail = ENDPOINTS[provider][1], 0, False

    def fetch(self, request):
        self.calls += 1
        assert request.url == self.url
        if self.fail:
            raise OSError('network down')
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
        return Response(json.dumps(dict(keys=[dict(jwk, kid='k1', alg='RS256', use='sig')])).encode(), self.url)


def token(nonce, kid='k1'):
    now = int(time.time())
    return jwt.encode(dict(iss='https://appleid.apple.com', aud='space.go2china.app', sub='s', iat=now, exp=now + 600,
                           nonce=nonce_hash(nonce)), KEY, algorithm='RS256', headers={'kid': kid})


def test_apple_profile_verifies_with_fetched_keys_and_refreshes_rarely():
    transport, clock = Transport('apple'), Clock()
    keys = ProviderKeys('apple', 'space.go2china.app', transport=transport, clock=clock)
    profile = ProviderProfile('apple', 'space.go2china.app', keys)
    nonce = 'n' * 43
    assert profile.verify(token(nonce), nonce).sub == 's'
    assert transport.calls == 1
    with pytest.raises(Denied):  # unknown kid against a fresh key set: no new request inside the interval
        profile.verify(token(nonce, kid='forged'), nonce)
    with pytest.raises(Denied):
        profile.verify(token(nonce, kid='forged-2'), nonce)
    assert transport.calls == 1


def test_no_key_set_is_unavailable_not_denied():
    transport, clock = Transport('google'), Clock()
    transport.fail = True
    keys = ProviderKeys('google', 'client.apps.googleusercontent.com', transport=transport, clock=clock)
    with pytest.raises(Unavailable):
        keys('k1')
    with pytest.raises(Unavailable):  # cool-down: no request storm, still 503
        keys('k1')
    assert transport.calls == 1
    clock.now += 301
    transport.fail = False
    assert keys('k1') is not None and transport.calls == 2


def test_only_https_provider_endpoints():
    assert all(url.startswith('https://') and issuer.startswith('https://') for issuer, url in ENDPOINTS.values())


def test_expired_key_set_with_failing_refresh_is_unavailable_not_denied():
    transport, clock = Transport('apple'), Clock()
    keys = ProviderKeys('apple', 'space.go2china.app', transport=transport, clock=clock)
    assert keys('k1') is not None and transport.calls == 1
    clock.now += 3601  # past the key set TTL
    transport.fail = True
    with pytest.raises(Unavailable):
        keys('k1')
    with pytest.raises(Unavailable):  # cool-down: still 503, no new request
        keys('k1')
    assert transport.calls == 2


def test_fetch_ends_before_the_invitation_client_gives_up():
    # The signer is single-threaded; invitation clients wait 5 s (deploy/hk/demo_login.py). C8 review.
    from cj_auth import provider_keys
    keys = ProviderKeys('apple', 'space.go2china.app', transport=Transport('apple'), clock=Clock())
    assert provider_keys.REQUEST_TIMEOUT == 3
    assert keys.provider._config.request_timeout_seconds == provider_keys.REQUEST_TIMEOUT


def test_warm_fills_the_key_set_so_the_signer_never_fetches():
    transport, clock = Transport('apple'), Clock()
    keys = ProviderKeys('apple', 'space.go2china.app', transport=transport, clock=clock)
    assert keys.warm() is True and transport.calls == 1
    profile = ProviderProfile('apple', 'space.go2china.app', keys)
    nonce = 'n' * 43
    assert profile.verify(token(nonce), nonce).sub == 's' and transport.calls == 1  # served from the warm set
    assert keys.warm() is True and transport.calls == 1  # inside the refresh interval: a cache read only
    clock.now += 1800
    assert keys.warm() is True and transport.calls == 2  # renewed long before the 3600 s set expires


def test_warm_never_raises_when_the_provider_is_down():
    transport = Transport('google')
    transport.fail = True
    keys = ProviderKeys('google', 'client.apps.googleusercontent.com', transport=transport, clock=Clock())
    assert keys.warm() is False and transport.calls == 1
