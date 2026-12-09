"""The quick-translation LOGIN rewritten for release smokes that sign in through the translation roster.

Every release smoke borrows LOGIN from build52-quick-translation.py, swaps its plug-in roster check for the
translation roster check and adds consent. #2612 (#2611 review P1-1): after `s-signin-pool-roster.py plugins` the
translation roster also holds formal-pool subjects, which configured_translation_subjects refuses unless it is
given the pool. An image without #2565 has neither formal_pool nor the pool parameter (both came with 88b01d6b),
so there the call keeps its one argument. Load with runpy.run_path(...)['login_code'].
"""

ANCHOR = "invite_code=packet['code']))"
LOAD = 'configured_translation_subjects(os.environ[TRANSLATION_INTERNAL_SUBJECTS])'
IMPORTED = 'from deploy.hk.plugin_roster import configured_translation_subjects\n'


def login_code(old):
    assert old.count('configured_plugin_subjects') == 2 and old.count(ANCHOR) == 1
    new = old.replace('configured_plugin_subjects', 'configured_translation_subjects').replace(
        ANCHOR, "invite_code=packet['code'], consent=True))")
    assert new.count(LOAD) == 1 and new.count(IMPORTED) == 1
    return new.replace(LOAD, LOAD[:-1] + ',*(() if formal_pool is None else (formal_pool(),)))').replace(
        IMPORTED, IMPORTED + 'try:\n from deploy.hk.plugin_roster import formal_pool\nexcept ImportError:\n formal_pool=None\n')
