"""#2317: LIO_RUN_UNKNOWN names the raise site by a hash of its code-literal message, never the text."""
import importlib.util
from pathlib import Path

from cj_agent.provider import ProviderUnknown, _M4Rejection
from cj_agent.run_unknown import site_of, unknown_site

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location('lio_unknown_sites', ROOT / 'scripts/lio_unknown_sites.py')
sites = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sites)


def raised(make):
    try:
        make()
    except ProviderUnknown as error:
        return error


def test_site_reason_and_cause_are_code_owned():
    def chained():
        try:
            raise TimeoutError('supplier said 我的护照号码 E1234567')
        except TimeoutError as error:
            raise ProviderUnknown('Lio planning details unavailable') from error
    assert unknown_site(raised(chained)) == (site_of('Lio planning details unavailable'), '-', 'TimeoutError')

    def suppressed():
        try:
            raise ValueError('x')
        except ValueError:
            raise ProviderUnknown('M4 original model outcome unknown') from None
    assert unknown_site(raised(suppressed)) == (site_of('M4 original model outcome unknown'), '-', '-')

    def rejected():
        raise _M4Rejection('wire_deadline', 'M4 total deadline exceeded')
    assert unknown_site(raised(rejected)) == (site_of('M4 total deadline exceeded'), 'wire_deadline', '-')


def test_unexpected_shapes_never_reach_the_log():
    secret = '我住在静安寺附近 E1234567'
    error = ProviderUnknown(secret, 'second')
    error.reason = secret
    line = ' '.join(unknown_site(error))
    assert secret not in line and 'E1234567' not in line
    assert unknown_site(error)[:2] == (site_of(''), '-')


def test_every_raise_site_maps_back_and_has_a_literal_message():
    assert sites.nonliteral() == []
    found = {where.split(':')[0] for site, where, _ in sites.sites() if site == site_of('M4 original model outcome unknown')}
    assert found == {'backend/agent/cj_agent/provider.py'}
    assert any(message == 'original Lio planning registration unavailable' for _, _, message in sites.sites())
