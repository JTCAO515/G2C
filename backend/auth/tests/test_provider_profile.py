"""ProviderProfile audience checks without a database (#2969; review of #2974): which client a token may name.

The PostgreSQL suite formal_signin_pg runs the same cases through FormalSignin; this file pins the verifier alone.
"""
import time

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
import pytest

from cj_auth.formal_signin import Denied, ProviderProfile, nonce_hash

APPLE_AUD, GOOGLE_AUD = 'space.go2china.app', 'synthetic-ios-client.apps.googleusercontent.com'
APPLE_WEB = 'space.go2china.demo-web'
GOOGLE_WEB = '123456789012-abcdefghijklmnopqrstuvwx.apps.googleusercontent.com'
ISSUER = {'apple': 'https://appleid.apple.com', 'google': 'https://accounts.google.com'}
NATIVE = {'apple': APPLE_AUD, 'google': GOOGLE_AUD}
WEB = {'apple': APPLE_WEB, 'google': GOOGLE_WEB}
OTHER = {'apple': 'google', 'google': 'apple'}
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
NONCE = 'n' * 43
NO_AZP = object()


def token(provider, aud, azp=NO_AZP):
    now = int(time.time())
    claims = dict(iss=ISSUER[provider], aud=aud, sub='s-1', iat=now - 5, exp=now + 600, nonce=nonce_hash(NONCE))
    if azp is not NO_AZP:
        claims['azp'] = azp
    return jwt.encode(claims, KEY, algorithm='RS256', headers={'kid': 'k1'})


def profile(provider, web=True):
    keys = lambda kid: KEY.public_key() if kid == 'k1' else None
    return ProviderProfile(provider, NATIVE[provider], keys, web_audience=WEB[provider] if web else None)


def accepts(provider, aud, azp=NO_AZP, web=True):
    try:
        claims = profile(provider, web).verify(token(provider, aud, azp), NONCE)
    except Denied:
        return False
    assert (claims.provider, claims.sub) == (provider, 's-1')
    return True


@pytest.mark.parametrize('provider', ['apple', 'google'])
def test_own_native_and_registered_web_client(provider):
    assert accepts(provider, NATIVE[provider]) and accepts(provider, WEB[provider])
    assert accepts(provider, NATIVE[provider], web=False)
    assert not accepts(provider, WEB[provider], web=False)  # an unchanged native-only deployment


@pytest.mark.parametrize('provider', ['apple', 'google'])
@pytest.mark.parametrize('web', [True, False])
def test_the_other_providers_clients_are_refused(provider, web):
    other = OTHER[provider]
    assert not accepts(provider, NATIVE[other], web=web)
    assert not accepts(provider, WEB[other], web=web)


@pytest.mark.parametrize('provider', ['apple', 'google'])
@pytest.mark.parametrize('web', [True, False])
def test_an_audience_array_is_refused_even_with_one_valid_member(provider, web):
    for aud in ([NATIVE[provider]], [WEB[provider]], [NATIVE[provider], WEB[provider]],
                [NATIVE[provider], NATIVE[OTHER[provider]]]):
        assert not accepts(provider, aud, web=web), aud


def test_google_azp_must_equal_the_verified_audience():
    assert accepts('google', GOOGLE_WEB)  # no azp: as on main
    assert accepts('google', GOOGLE_WEB, GOOGLE_WEB) and accepts('google', GOOGLE_AUD, GOOGLE_AUD)
    for aud, azp in ((GOOGLE_WEB, GOOGLE_AUD), (GOOGLE_AUD, GOOGLE_WEB), (GOOGLE_WEB, None), (GOOGLE_WEB, 1),
                     (GOOGLE_WEB, 'other.apps.googleusercontent.com')):
        assert not accepts('google', aud, azp), (aud, azp)
    assert accepts('google', GOOGLE_AUD, GOOGLE_AUD, web=False)
    assert not accepts('google', GOOGLE_AUD, GOOGLE_WEB, web=False)


@pytest.mark.parametrize('provider,value', [
    ('apple', ''), ('apple', '*'), ('apple', APPLE_AUD), ('apple', 'Space.Go2china.Web'), ('apple', 'space.go2china.web,x.y.z'),
    ('apple', ' space.go2china.web'), ('apple', GOOGLE_WEB), ('google', ''), ('google', GOOGLE_AUD), ('google', APPLE_WEB),
    ('google', GOOGLE_WEB + ' '), ('google', ['x'])])
def test_a_web_client_is_one_distinct_well_formed_value(provider, value):
    with pytest.raises(ValueError):
        ProviderProfile(provider, NATIVE[provider], lambda kid: None, web_audience=value)
