"""#2687: the new Lio chain's switch names are known to the worker's env loader before any value is written, and
never come from common.env. C9's read-back of the three Hong Kong env files on 2026-12-09 02:11Z holds none of them."""
from deploy.hk import configuration
from cj_api.lio_harness import switch

NAMES = {switch.SWITCH, switch.SUBJECTS, switch.DECLINE, switch.PII_MASK, switch.EFFORT}


def test_the_names_are_registered_for_env_files_only():
    assert NAMES == {'CJ_LIO_HARNESS', 'CJ_LIO_HARNESS_SUBJECTS_JSON', 'CJ_LIO_HARNESS_DECLINE', 'CJ_LIO_HARNESS_PII_MASK',
                     'CJ_LIO_HARNESS_EFFORT'}
    assert NAMES <= configuration.LIO_SWITCHES
    assert not NAMES & configuration.COMMON_ENV_NAMES
    assert not NAMES & (configuration.PERF_SWITCHES_API | configuration.PERF_SWITCHES_WORKER)


def test_the_plain_switches_are_off_unless_exactly_one(caplog):
    for read, name in ((switch.decline_enabled, switch.DECLINE), (switch.pii_mask_enabled, switch.PII_MASK),
                       (switch.effort_enabled, switch.EFFORT)):
        assert read(environ={}) is False
        assert read(environ={name: '0'}) is False
        assert read(environ={name: '1'}) is True
        caplog.clear()
        with caplog.at_level('WARNING', logger='cj_usage.audit'):
            for value in ('on', 'true', ' 1', ''):
                assert read(environ={name: value}) is False
        assert len(caplog.records) == 4 and all(name in record.getMessage() for record in caplog.records)
        # The other switch's value does not turn this one on.
        other = switch.PII_MASK if name == switch.DECLINE else switch.DECLINE
        assert read(environ={other: '1'}) is False
