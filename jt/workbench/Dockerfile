ARG JT_WORKBENCH_RUNTIME_IMAGE
FROM ${JT_WORKBENCH_RUNTIME_IMAGE} AS knowledge-stage
USER 0:0
WORKDIR /stage
COPY knowledge ./src-knowledge
RUN python -B -c "\
import os, pathlib, shutil; \
src = pathlib.Path('/stage/src-knowledge'); \
dst = pathlib.Path('/stage/knowledge'); \
dst.mkdir(parents=True, exist_ok=True); \
is_real_dir = lambda d: d.is_dir() and not d.is_symlink(); \
copy_file = lambda rel: (dst.joinpath(rel).parent.mkdir(parents=True, exist_ok=True), shutil.copy2(src / rel, dst / rel)) if (src / rel).is_file() and not (src / rel).is_symlink() else None; \
[copy_file(p.relative_to(src)) for p in sorted((src / 'places').glob('*.v1.json')) if p.name != 'LioPlaces.v1.json'] if is_real_dir(src / 'places') else None; \
[copy_file(p.relative_to(src)) for p in sorted((src / 'places' / 'i18n').glob('*.json'))] if is_real_dir(src / 'places') and is_real_dir(src / 'places' / 'i18n') else None; \
[copy_file(p.relative_to(src)) for p in sorted((src / 'places' / 'picks').glob('*.overlay.v1.json'))] if is_real_dir(src / 'places') and is_real_dir(src / 'places' / 'picks') else None; \
[copy_file(p.relative_to(src)) for p in sorted((src / 'places' / 'community').glob('*.json'))] if is_real_dir(src / 'places') and is_real_dir(src / 'places' / 'community') else None; \
[copy_file(p.relative_to(src)) for p in sorted((src / 'hotels').glob('*.v1.json'))] if is_real_dir(src / 'hotels') else None; \
copy_file(pathlib.Path('attractions/booking-rules.v1.json')) if is_real_dir(src / 'attractions') else None; \
copy_file(pathlib.Path('domains/index.v1.json')) if is_real_dir(src / 'domains') else None; \
copy_file(pathlib.Path('domains/schema.json')) if is_real_dir(src / 'domains') else None; \
[copy_file(p.relative_to(src)) for d in sorted((src / 'domains').iterdir()) if is_real_dir(d) and not d.name.startswith('.') for p in sorted(d.glob('*.v1.json'))] if is_real_dir(src / 'domains') else None; \
[copy_file(p.relative_to(src)) for p in sorted((src / 'sourcing').glob('*.v1.json'))] if is_real_dir(src / 'sourcing') else None; \
[copy_file(p.relative_to(src)) for p in sorted((src / 'visitor' / 'entries').glob('*.json'))] if is_real_dir(src / 'visitor') and is_real_dir(src / 'visitor' / 'entries') else None; \
copy_file(pathlib.Path('watch/nia-seen.v1.json')) if is_real_dir(src / 'watch') else None; \
[os.chmod(p, 0o755 if p.is_dir() else 0o644) for p in [dst, *sorted(dst.rglob('*'))]] \
"

FROM ${JT_WORKBENCH_RUNTIME_IMAGE}
WORKDIR /workbench
COPY jt/__init__.py ./jt/__init__.py
COPY jt/common/*.py ./jt/common/
COPY jt/synthetic/*.py ./jt/synthetic/
COPY jt/playbook/*.py ./jt/playbook/
COPY jt/workbench/*.py jt/workbench/*.css jt/workbench/*.js jt/workbench/server_switches.tsv ./jt/workbench/
COPY jt/workbench/migrations ./jt/workbench/migrations
COPY ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json ./ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json
COPY backend/fact/cj_fact/*.py ./backend/fact/cj_fact/
COPY backend/fact/cj_fact/arrival_rules.v1.json backend/fact/cj_fact/attraction_booking_rules.v1.json backend/fact/cj_fact/business_guangzhou.v1.json backend/fact/cj_fact/card_reviews.v1.json backend/fact/cj_fact/travel_national.v1.json ./backend/fact/cj_fact/
COPY backend/trace/cj_trace/*.py ./backend/trace/cj_trace/
COPY deploy/__init__.py ./deploy/__init__.py
COPY deploy/hk/__init__.py deploy/hk/configuration.py deploy/hk/hot_switches.py ./deploy/hk/
COPY --from=knowledge-stage /stage/knowledge ./knowledge
COPY scripts/fact_cards_due.py scripts/nia_watch.py ./scripts/
ENV PYTHONPATH=/workbench:/workbench/backend/fact:/workbench/backend/trace PYTHONDONTWRITEBYTECODE=1
USER 10031:10031
RUN python -B -c "\
from datetime import date; \
import jt.workbench.production; \
import jt.workbench.daily_questions; \
from jt.workbench import pages; \
from scripts import fact_cards_due, nia_watch; \
from deploy.hk import hot_switches; \
from jt.workbench.picks_protocol import load_places_catalog; \
from jt.workbench.facts_console import load_facts_snapshot; \
from jt.workbench.knowledge_console import TABS, build_summary_payload, load_knowledge_snapshot; \
from jt.workbench.margin_console import DEFAULT_FEE_SCHEDULES, REVENUE_LINES, compute_margin_report; \
from jt.workbench.experiments_console import ExperimentComplianceError, load_official_only_venues, validate_experiment_proposal; \
assert hot_switches.KNOWN; \
assert load_places_catalog(); \
assert load_facts_snapshot(date.today()).rows; \
snap = load_knowledge_snapshot(date.today()); \
assert snap.counts['places'] > 0; \
assert snap.counts['bookings'] > 0; \
assert snap.counts['official_only_bookings'] >= 10; \
assert snap.counts['domains_entries'] > 0; \
assert snap.domains_index.status == 'verified'; \
assert snap.counts['i18n_langs_loaded'] == 8; \
assert snap.counts['sourcing_entries'] > 0; \
assert snap.counts['visitor_entries'] > 0; \
assert snap.counts['wgs84_cc0_places'] > 0; \
assert snap.counts['wgs84_non_cc0_places'] == 0; \
assert snap.counts['hotels_total'] > 0; \
assert 'triage' in TABS; \
payload = build_summary_payload(snap); \
assert 'triage_summary' in payload and isinstance(payload['triage_summary']['conflicts'], list); \
assert not snap.warnings; \
assert nia_watch.load_seen(); \
assert len(REVENUE_LINES) == 5; \
assert {'trip_pass_apple_sbp', 'trip_pass_web_airwallex_hk', 'esim_web_hk', 'hotel_liteapi_hk', 'remote_concierge_hk', 'audio_guide_apple_sbp'} <= set(DEFAULT_FEE_SCHEDULES); \
empty_rep = compute_margin_report(()); \
assert empty_rep.status == 'unconfigured' and empty_rep.total_orders == 0; \
venues = load_official_only_venues(); \
assert len(venues) >= 30 and 'beijing.palace-museum' in venues and 'xian.shaanxi-history-museum' in venues; \
bad_comm = '{\"schema_version\":\"g2c-experiment-proposal.1\",\"experiment_key\":\"exp_bad_comm\",\"title\":\"bad\",\"surface\":\"neutral_ranking_tiebreak\",\"platform\":\"ios_native\",\"hypothesis\":\"bad\",\"bucket_unit\":\"hmac_account_bucket\",\"traffic_bps\":1000,\"start_date\":\"2027-01-05\",\"end_date\":\"2027-01-20\",\"compliance_declarations\":{\"neutrality_invariant\":\"zero_commission_bias\",\"official_free_priority\":true,\"p0_emergency_free\":true,\"partner_links_on_official_venues\":false,\"uses_commission_features\":false},\"metrics\":{\"primary\":\"conv\",\"guardrails\":[\"official_free_channel_click_share\"]},\"target_venues\":[],\"variants\":[{\"key\":\"control\",\"weight_bps\":5000,\"params\":{}},{\"key\":\"treat\",\"weight_bps\":5000,\"ranking_weights\":{\"commission_bps\":50}}]}'; \
bad_palace = '{\"schema_version\":\"g2c-experiment-proposal.1\",\"experiment_key\":\"exp_bad_palace\",\"title\":\"bad\",\"surface\":\"trip_readiness_ux\",\"platform\":\"ios_native\",\"hypothesis\":\"bad\",\"bucket_unit\":\"hmac_account_bucket\",\"traffic_bps\":1000,\"start_date\":\"2027-01-05\",\"end_date\":\"2027-01-20\",\"compliance_declarations\":{\"neutrality_invariant\":\"zero_commission_bias\",\"official_free_priority\":true,\"p0_emergency_free\":true,\"partner_links_on_official_venues\":false,\"uses_commission_features\":false},\"metrics\":{\"primary\":\"conv\",\"guardrails\":[\"official_free_channel_click_share\"]},\"target_venues\":[\"故宫博物院\"],\"variants\":[{\"key\":\"control\",\"weight_bps\":5000,\"params\":{}},{\"key\":\"treat\",\"weight_bps\":5000,\"params\":{\"partner_links\":true,\"cta_url\":\"https://tp.media/r?marker=123\"}}]}'; \
blocked = 0; \
exec('for p in (bad_comm, bad_palace):\n try:\n  validate_experiment_proposal(p, official_venues=venues)\n except ExperimentComplianceError:\n  blocked += 1\n else:\n  raise AssertionError(\"ADR-0018 guard failed\")'); \
assert blocked == 2; \
assert 'kb-progress' in pages.STYLE and 'mg-page' in pages.STYLE and 'exp-page' in pages.STYLE; \
assert \"default-src 'none'\" in pages.CSP and \"'unsafe-inline'\" not in pages.CSP; \
"
ENTRYPOINT ["python", "-B", "-m", "jt.workbench.production"]
CMD ["serve"]
HEALTHCHECK --start-period=10s --interval=15s --timeout=5s CMD ["python", "-B", "-m", "jt.workbench.production", "healthcheck"]
