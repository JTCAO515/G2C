"""Password helpers of cj_auth.formal_signin (ADR-0013 sections 4 and 5); the database side is signin_password_pg."""
from pathlib import Path
import re

import pytest

from cj_auth import formal_signin as core

MIGRATION = Path(__file__).resolve().parents[2] / 'migrations' / '0065_signin_password.sql'


def test_hash_is_phc_scrypt_and_matches_the_table_check():
    stored = core.hash_password('correct horse battery')
    assert stored.startswith('$scrypt$ln=17,r=8,p=1$') and core.PHC.fullmatch(stored)
    check = re.search(r"password_hash ~ '([^']+)'", MIGRATION.read_text()).group(1)
    assert re.fullmatch(check.replace('[$]', r'\$'), stored)
    assert stored != core.hash_password('correct horse battery')  # fresh salt each time
    assert core.verify_password(stored, 'correct horse battery')
    assert not core.verify_password(stored, 'correct horse batterY')


@pytest.mark.parametrize('stored', (None, '', 'plain', '$scrypt$ln=17,r=8,p=1$short$short',
                                    '$scrypt$ln=30,r=8,p=1$' + 'A' * 22 + '$' + 'A' * 43,
                                    '$scrypt$ln=17,r=99,p=1$' + 'A' * 22 + '$' + 'A' * 43,
                                    '$argon2id$v=19$m=65536,t=3,p=4$' + 'A' * 22 + '$' + 'A' * 43))
def test_malformed_or_out_of_range_hash_never_matches(stored):
    assert core.verify_password(stored, 'anything at all') is False


def test_nfkc_makes_equivalent_forms_one_password():
    stored = core.hash_password(core.normalize_password('ｐａｓｓｗｏｒｄ　ｏｎｅ'))
    assert core.verify_password(stored, core.normalize_password('password one'))
    with pytest.raises(ValueError) as caught:
        core.normalize_password(12345678)
    assert '12345678' not in str(caught.value)
    with pytest.raises(ValueError) as caught:  # no UTF-8 form: not a password (review P2-1)
        core.normalize_password('\ud800secret-value')
    assert 'secret-value' not in str(caught.value)


@pytest.mark.parametrize('password,rule', (
    ('1234567', 'length'), ('x' * 129, 'length'), ('tab\there!', 'length'), ('nul\x00byte!', 'length'),
    ('password', 'common'), ('Password1', 'common'), ('12345678', 'common'),
    ('zq7#tw!k', None), ('x' * 128, None), ('旅行中国很开心呀', None), ('correct horse battery', None),
))
def test_rules_before_any_account_lookup(password, rule):
    assert core.password_rule(core.normalize_password(password)) == rule


def test_bundled_list_is_the_approved_seclists_extract():
    source, entries = core.common_passwords()
    assert source.startswith('https://github.com/danielmiessler/SecLists/blob/f0ab72480bfda61feaa9131f6ef2f08a0dea78d6/')
    assert len(entries) == 10000 and {'password1', '12345678', 'qwertyuiop'} <= entries
    assert all(e == e.lower() and 8 <= len(e) <= 128 and not e.startswith('#') and e == e.strip() for e in entries)


def test_list_without_source_or_entries_is_refused(tmp_path):
    empty = tmp_path / 'none.txt'
    empty.write_text('# source: x\n', encoding='utf-8')
    unnamed = tmp_path / 'unnamed.txt'
    unnamed.write_text('password\n', encoding='utf-8')
    for path in (empty, unnamed):
        with pytest.raises(ValueError):
            core.common_passwords(path)
