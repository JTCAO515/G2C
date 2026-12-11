"""#2983 (M-3): the safety-profile switch of the new Lio chain is registered for env files only, like the others (#2687)."""
from deploy.hk import configuration
from cj_api.lio_harness import switch


def test_the_name_is_registered_for_env_files_only():
    assert switch.SAFETY_PROFILE == 'CJ_LIO_HARNESS_SAFETY_PROFILE'
    assert switch.SAFETY_PROFILE in configuration.LIO_SWITCHES
    assert switch.SAFETY_PROFILE not in configuration.COMMON_ENV_NAMES
    assert not {switch.SAFETY_PROFILE} & (configuration.PERF_SWITCHES_API | configuration.PERF_SWITCHES_WORKER)
