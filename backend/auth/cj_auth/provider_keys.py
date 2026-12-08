"""Apple and Google ID-token verification keys over HTTPS (ADR-0011, contract ACCOUNT-SIGNIN@1).

A thin adapter over the existing bounded JWKS provider and HTTPS transport (cj_auth.jwks_provider,
cj_auth.https_jwks_transport): no new HTTP client. Only the public key sets are fetched; nothing about the user
leaves the worker. The provider refreshes at most once per refresh interval, never follows redirects and keeps
TLS verification on. A refresh failure with no cached key set is Unavailable (503), never Denied: the token may
well be valid.
"""
from .formal_signin import Unavailable
from .https_jwks_transport import HTTPSConfiguration, HTTPSJWKSTransport
from .jwks_provider import BoundedJWKSProvider, JWKSConfiguration
from .jwt_adapter import JWTConfiguration

ENDPOINTS = {
    'apple': ('https://appleid.apple.com', 'https://appleid.apple.com/auth/keys'),
    'google': ('https://accounts.google.com', 'https://www.googleapis.com/oauth2/v3/certs'),
}
MAX_BYTES = 64 * 1024
# A fetch runs inside the single-threaded signer (SIGNER_LOCK); invitation clients give up after 5 s, so one fetch
# must end well before that (C8 review). warm() keeps the set fresh from outside the lock.
REQUEST_TIMEOUT = 3
WARM_KID = 'g2c-warm-up'


class ProviderKeys:
    """Callable kid -> RSA public key or None, for ProviderProfile.keys."""

    def __init__(self, provider, audience, *, transport=None, clock=None):
        issuer, url = ENDPOINTS[provider]
        jwks = JWKSConfiguration(issuer=issuer, url=url, algorithm='RS256', cache_ttl_seconds=3600,
                                 refresh_interval_seconds=300, request_timeout_seconds=REQUEST_TIMEOUT, max_response_bytes=MAX_BYTES,
                                 max_chunks=64, max_keys=32, max_kid_bytes=128, max_rsa_bits=4096)
        if transport is None:
            transport = HTTPSJWKSTransport(HTTPSConfiguration(
                url=url, connect_timeout_seconds=3, read_timeout_seconds=3, write_timeout_seconds=3,
                pool_timeout_seconds=3, cancellation_poll_seconds=0.05, max_response_bytes=MAX_BYTES, max_chunks=64))
        options = {} if clock is None else {'clock': clock}
        self.provider = BoundedJWKSProvider(
            verification=JWTConfiguration(issuer=issuer, audience=audience, algorithm='RS256', clock_skew_seconds=60),
            configuration=jwks, transport=transport, **options)

    def warm(self):
        """Fetch the key set if none is fresh (bounded, never raises); called off the signer lock."""
        self.provider.resolve(WARM_KID)  # unknown kid: refreshes when due, otherwise a cache read
        return self.provider.has_fresh_keys()

    def __call__(self, kid):
        key = self.provider.resolve(kid)
        if key is not None:
            return key.load()
        # No key: an unknown kid against a fresh key set (Denied by the caller), or no fresh key set at all --
        # never fetched, or expired with the refresh failing -- which is a dependency failure (503).
        if not self.provider.has_fresh_keys():
            raise Unavailable('provider key set')
        return None
