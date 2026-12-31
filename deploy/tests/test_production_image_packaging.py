"""Permanent CI regression gate for production Docker image dependencies and v4 runtime assets."""
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib

import pytest

from deploy.build import ROOT, source_context


DOCKERFILE = ROOT / 'deploy' / 'Dockerfile'
PYPROJECT = ROOT / 'pyproject.toml'
UV_LOCK = ROOT / 'uv.lock'


def _normalized_dep_names(specs):
    return {re.split(r'[\s\[<>=!~;@]', spec, maxsplit=1)[0].lower() for spec in specs}


def _dockerfile_instructions():
    lines, current = [], ''
    for raw in DOCKERFILE.read_text(encoding='utf-8').splitlines():
        if not raw.strip() or raw.lstrip().startswith('#'):
            continue
        current += raw.rstrip('\\').strip() + ' '
        if not raw.rstrip().endswith('\\'):
            lines.append(current.strip())
            current = ''
    return lines


def test_pyproject_and_lock_include_jsonschema_in_production_dependencies():
    data = tomllib.loads(PYPROJECT.read_text(encoding='utf-8'))
    prod_deps = _normalized_dep_names(data['project']['dependencies'])
    dev_deps = _normalized_dep_names(data.get('dependency-groups', {}).get('dev', ()))
    assert 'jsonschema' in prod_deps, 'jsonschema must be in [project] dependencies for --no-dev production images'
    assert 'jsonschema' not in dev_deps, 'jsonschema belongs in [project] dependencies, not [dependency-groups] dev'

    lock = tomllib.loads(UV_LOCK.read_text(encoding='utf-8'))
    cj_pkg = next(pkg for pkg in lock['package'] if pkg.get('name') == 'cj')
    locked_prod_deps = {dep['name'].lower() for dep in cj_pkg.get('dependencies', ())}
    locked_dev_deps = {dep['name'].lower() for dep in cj_pkg.get('dev-dependencies', {}).get('dev', ())}
    assert 'jsonschema' in locked_prod_deps, 'uv.lock must record jsonschema under cj production dependencies'
    assert 'jsonschema' not in locked_dev_deps, 'uv.lock must not leave jsonschema only under dev-dependencies'


def test_source_context_and_dockerfile_include_required_v4_runtime_assets(tmp_path):
    destination = tmp_path / 'context'
    destination.mkdir()
    source_context(ROOT, destination)

    expected_place_packs = sorted(
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / 'knowledge' / 'places').glob('*.v1.json')
    )
    assert len(expected_place_packs) >= 125

    expected_place_i18n = sorted(
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / 'knowledge' / 'places' / 'i18n').glob('*.v1.json')
    )
    assert len(expected_place_i18n) >= 36

    required_files = [
        'contracts/ui/AnswerBlock-v2.schema.json',
        'contracts/ui/place-thumbs.v1.json',
        'knowledge/places/city-boxes.amap.json',
        'knowledge/attractions/booking-rules.v1.json',
        'backend/cj_api/geo_data/gbt2260_catalog.v1.json',
        *expected_place_packs,
        *expected_place_i18n,
    ]
    for rel in required_files:
        exported_path = destination / rel
        assert exported_path.is_file(), f'missing required runtime asset in build context: {rel}'
        committed = subprocess.check_output(['git', 'show', 'HEAD:' + rel], cwd=ROOT)
        assert exported_path.read_bytes() == committed

    from cj_api.lio_v4.answer_block_v2 import LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256
    schema_sha = sha256((destination / 'contracts/ui/AnswerBlock-v2.schema.json').read_bytes()).hexdigest()
    assert schema_sha == LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256

    # Verify non-runtime directories, large JPEGs, and tests never enter the build context.
    exported_rel = {p.relative_to(destination).as_posix() for p in destination.rglob('*') if p.is_file()}
    assert not any(rel.startswith('ios/') for rel in exported_rel)
    assert not any(rel.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')) for rel in exported_rel)
    assert not any('/tests/' in f'/{rel}' for rel in exported_rel)
    assert not any(rel.startswith('knowledge/places/candidates/') for rel in exported_rel)
    assert not any(rel.startswith('knowledge/places/community/') for rel in exported_rel)
    assert not any(rel.startswith('knowledge/places/dev/') for rel in exported_rel)
    assert not any(rel.startswith('knowledge/places/review/') for rel in exported_rel)
    assert not any(rel.startswith('knowledge/places/images/') for rel in exported_rel)
    assert not any(rel.startswith('knowledge/places/test_') for rel in exported_rel)
    assert 'contracts/ui/AnswerBlock-v2.examples.json' not in exported_rel
    assert 'knowledge/attractions/generate_ios.py' not in exported_rel

    # Verify deploy/Dockerfile explicitly COPYs every required runtime path before final uv sync.
    steps = _dockerfile_instructions()
    sync_index = steps.index('RUN uv sync --locked --no-dev')
    copy_steps = steps[:sync_index]
    assert any(
        step.startswith('COPY ') and 'backend ./backend' in step
        for step in copy_steps
    ), 'Dockerfile must COPY backend (including backend/cj_api/geo_data/gbt2260_catalog.v1.json)'
    assert any(
        step.startswith('COPY ') and 'contracts/ui/AnswerBlock-v2.schema.json' in step
        for step in copy_steps
    ), 'Dockerfile must COPY contracts/ui/AnswerBlock-v2.schema.json'
    assert any(
        step.startswith('COPY ') and 'contracts/ui/place-thumbs.v1.json' in step
        for step in copy_steps
    ), 'Dockerfile must COPY contracts/ui/place-thumbs.v1.json'
    assert any(
        step.startswith('COPY ')
        and 'knowledge/places/*.v1.json' in step
        and 'knowledge/places/city-boxes.amap.json' in step
        for step in copy_steps
    ), 'Dockerfile must COPY knowledge/places/*.v1.json and knowledge/places/city-boxes.amap.json'
    assert any(
        step.startswith('COPY ') and 'knowledge/places/i18n/*.v1.json' in step
        for step in copy_steps
    ), 'Dockerfile must COPY knowledge/places/i18n/*.v1.json'
    assert any(
        step.startswith('COPY ') and 'knowledge/attractions/booking-rules.v1.json' in step
        for step in copy_steps
    ), 'Dockerfile must COPY knowledge/attractions/booking-rules.v1.json'
    assert any(
        step.startswith('COPY ') and 'knowledge/sourcing/*.v1.json' in step
        for step in copy_steps
    ), 'Dockerfile must COPY knowledge/sourcing/*.v1.json'
    assert any(
        step.startswith('COPY ') and 'knowledge/domains ./knowledge/domains' in step
        for step in copy_steps
    ), 'Dockerfile must COPY knowledge/domains'


def test_place_thumb_registry_never_requires_ios_dir_in_production(tmp_path, monkeypatch):
    from cj_api.lio_v4 import answer_block_v2 as ab

    missing_index = tmp_path / 'nonexistent' / 'place-thumbs.v1.json'
    missing_manifest = tmp_path / 'nonexistent' / 'LioPlaces.v1.json'
    missing_thumbs = tmp_path / 'nonexistent' / 'PlaceThumbs'

    # Default production path MUST fail closed if lightweight place-thumbs.v1.json is missing (no silent count==0).
    with pytest.raises(FileNotFoundError):
        ab.PlaceThumbRegistry.load_default(index_path=missing_index)

    # Explicit iOS bundle audit without allow_missing remains fail-closed.
    with pytest.raises(FileNotFoundError):
        ab.PlaceThumbRegistry.load_default(manifest_path=missing_manifest, thumbs_dir=missing_thumbs)

    # Lightweight JSON manifest matches iOS LioPlaces.v1.json + PlaceThumbs/*.jpg 1:1 (all 474 entries).
    prod_reg = ab.PlaceThumbRegistry.load_default()
    ios_reg = ab.PlaceThumbRegistry.load_default(
        manifest_path=ab.IOS_PLACES_MANIFEST_PATH,
        thumbs_dir=ab.IOS_PLACE_THUMBS_DIR,
    )
    assert prod_reg.count == 474
    assert ios_reg.count == 474
    assert [(a.place_id, a.place_ref, a.asset_ref, a.credit_ref, a.jpg_filename) for a in prod_reg.assets] == [
        (a.place_id, a.place_ref, a.asset_ref, a.credit_ref, a.jpg_filename) for a in ios_reg.assets
    ]

    # build_place_object() with explicit media never invokes get_default_place_thumb_registry().
    def forbidden():
        raise AssertionError('must not touch default PlaceThumbRegistry when media is explicit')

    monkeypatch.setattr(ab, 'get_default_place_thumb_registry', forbidden)
    place = ab.build_place_object(
        place_id='pl_bj_gugong',
        name='故宫博物院',
        area_label='北京 · 东城区',
        slot=ab.build_slot(
            list_id='00000000-0000-4000-8000-000000000001',
            ordinal=1,
            item_ref='00000000-0000-4000-8000-000000000002',
        ),
        media=[],
    )
    assert place['media'] == []


def test_simulated_production_source_context_imports_and_loads_v4_assets(tmp_path):
    """Run inside an isolated subprocess whose ROOT is the exported source_context directory."""
    destination = tmp_path / 'context'
    destination.mkdir()
    source_context(ROOT, destination)

    pyproject = tomllib.loads(PYPROJECT.read_text(encoding='utf-8'))
    dev_dirs = pyproject['tool']['hatch']['build']['dev-mode-dirs']
    pythonpath_entries = [str(destination), str(destination / 'scripts')]
    pythonpath_entries.extend(str(destination / rel) for rel in dev_dirs)

    probe = """
import importlib
from pathlib import Path
import sys

root = Path(sys.argv[1]).resolve()
assert not (root / 'ios').exists(), 'ios directory must not exist in production context'

import cj_api
import cj_api.domain_knowledge as domain_kb
import cj_api.lio_v4.answer_block_v2 as ab
import cj_api.lio_v4_geo as geo
import cj_api.lio_v4_geo_resolver as resolver
import cj_api.lio_v4_planner as planner
from cj_fact import sourcing

assert Path(cj_api.__file__).resolve().is_relative_to(root)
assert ab.REPO_ROOT.resolve() == root
assert geo.REPO_ROOT.resolve() == root
assert domain_kb.REPO_ROOT.resolve() == root
assert sourcing.REPO_ROOT.resolve() == root
assert resolver.GEO_CATALOG_PATH.resolve().is_relative_to(root)

kb_loaded = domain_kb.load_domain_kb()
assert len(kb_loaded.entries) == 4698, f'expected 4698 domain KB entries, got {len(kb_loaded.entries)}'
assert len(domain_kb.list_domains()) == 16
assert len(domain_kb.search_domain_entries(query='浦东机场', as_of='2026-12-30')) >= 1
assert len(domain_kb.search_domain_entries(query='240小时过境免签 65个适用口岸', domain='transit-hubs-and-ports-240h', as_of='2026-12-30')) >= 1
assert len(domain_kb.search_domain_entries(query='离境退税 即买即退 200元', domain='payments-tax-refund-and-shopping', as_of='2026-12-30')) >= 1
assert len(domain_kb.search_domain_entries(query='雪具便利行', domain='winter-ski-and-outdoor', as_of='2026-12-30')) >= 1
assert len(domain_kb.search_domain_entries(query='轮椅 重点旅客预约', domain='accessibility-senior-and-solo-travel', as_of='2026-12-30')) >= 1
assert domain_kb.get_entry_by_id('cdx_a3.booking_rules.sun-mausoleum-chamber', as_of='2026-12-30') is not None
assert domain_kb.get_entry_by_id('cdx_bjsh4.living_and_expat_ops.bj-waldorf-jinyu-self-parking', as_of='2026-12-30') is not None
assert domain_kb.get_entry_by_id('cdx_a7.corridors_decisions.lo-wu-last-train', as_of='2026-12-30') is not None
assert domain_kb.get_entry_by_id('booking_s1.taian.mount-taishan', as_of='2026-12-30') is not None
assert domain_kb.get_entry_by_id('hotel_ops.hongkong.peninsula-hong-kong', as_of='2026-12-30') is not None
sourcing_hubs = sourcing.load_all_sourcing_hubs()
assert set(sourcing_hubs.keys()) == {'guangzhou', 'shenzhen', 'foshan', 'yiwu'}

schema = ab.load_answer_block_v2_schema(verify_digest=True)
assert schema['$schema'].startswith('https://json-schema.org/draft/2020-12/')
validator = ab.get_answer_block_v2_validator()
assert validator is not None

registry = geo.CanonicalGeoRegistry.load_default()
assert len(registry.city_keys) >= 123
assert registry.entity_count >= 3438
i18n_sidecars = sorted((root / 'knowledge' / 'places' / 'i18n').glob('*.v1.json'))
assert len(i18n_sidecars) >= 36, f'expected >= 36 place i18n sidecars in prod image, got {len(i18n_sidecars)}'
i18n_names = {p.name for p in i18n_sidecars}
for _lang in ('de', 'es', 'fr', 'ja', 'ko', 'ru'):
    assert f'places-server-wavec1.{_lang}.v1.json' in i18n_names

gate = geo.OfficialExclusiveNeutralityGate.load_default(registry=registry)
assert len(gate.venues) == 30

guard = ab.OfficialExclusiveAnswerBlockGuard.load_default()
assert len(guard.venue_ids) == 30

catalog = resolver.get_geo_catalog()
assert len(catalog['cities']) >= 300

tier1 = planner.get_tier1_catalog()
assert len(tier1.city_keys) >= 123
assert tier1.registry.entity_count >= 3438
assert tier1.get('pl_bj_gugong') is not None

thumb_reg = ab.get_default_place_thumb_registry()
assert thumb_reg.count == 474, f'expected 474 PlaceThumbs in production container, got {thumb_reg.count}'
gugong_media = thumb_reg.media_for_place_id('pl_bj_gugong')
assert len(gugong_media) == 1
assert gugong_media[0]['asset_ref'] == ab.place_thumb_asset_ref('pl_bj_gugong', 'pl_bj_gugong_thumb.jpg')
place_obj = ab.build_place_object(
    place_id='pl_bj_gugong',
    name='故宫博物院',
    area_label='北京 · 东城区',
    slot=ab.build_slot(
        list_id='00000000-0000-4000-8000-000000000001',
        ordinal=1,
        item_ref='00000000-0000-4000-8000-000000000002',
    ),
)
assert len(place_obj['media']) == 1
assert place_obj['media'][0]['asset_ref'] == gugong_media[0]['asset_ref']

# Verify every production module in backend/cj_api imports cleanly from the exported context.
cj_api_dir = root / 'backend' / 'cj_api'
failures = []
imported = 0
for path in sorted(cj_api_dir.rglob('*.py')):
    if any(part in ('tests', 'test', '__pycache__') for part in path.parts) or path.name.startswith('test_'):
        continue
    rel = path.relative_to(cj_api_dir)
    if rel.name == '__init__.py':
        mod = 'cj_api' if len(rel.parts) == 1 else 'cj_api.' + '.'.join(rel.parts[:-1])
    else:
        mod = 'cj_api.' + '.'.join((*rel.parts[:-1], rel.stem))
    imported += 1
    try:
        module = importlib.import_module(mod)
        mod_file = getattr(module, '__file__', None)
        if mod_file is not None:
            assert Path(mod_file).resolve().is_relative_to(root), f'{mod} resolved outside context: {mod_file}'
    except Exception as exc:
        failures.append(f'{mod}: {type(exc).__name__}: {exc}')

assert imported >= 100, f'expected >=100 cj_api modules, got {imported}'
assert failures == [], 'production cj_api import failures: ' + '; '.join(failures)
print(f'SIMULATED_PROD_OK imported={imported} entities={registry.entity_count} venues={len(gate.venues)}')
"""
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PG', 'LIBPQ'))}
    env['CJ_ENV'] = 'local'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['PYTHONPATH'] = os.pathsep.join(pythonpath_entries)

    completed = subprocess.run(
        [sys.executable, '-B', '-c', probe, str(destination)],
        cwd=destination,
        env=env,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, (
        f'simulated production context check failed (rc={completed.returncode})\n'
        f'STDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}'
    )
    assert 'SIMULATED_PROD_OK' in completed.stdout
