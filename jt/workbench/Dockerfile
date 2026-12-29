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
RUN python -B -c "from datetime import date; import jt.workbench.production; import jt.workbench.daily_questions; from scripts import fact_cards_due, nia_watch; from deploy.hk import hot_switches; from jt.workbench.picks_protocol import load_places_catalog; from jt.workbench.facts_console import load_facts_snapshot; from jt.workbench.knowledge_console import load_knowledge_snapshot; assert hot_switches.KNOWN; assert load_places_catalog(); assert load_facts_snapshot(date.today()).rows; snap = load_knowledge_snapshot(date.today()); assert snap.counts['places'] > 0; assert snap.counts['bookings'] > 0; assert snap.counts['domains_entries'] > 0; assert snap.domains_index.status == 'verified'; assert snap.counts['i18n_langs_loaded'] == 8; assert snap.counts['sourcing_entries'] > 0; assert snap.counts['visitor_entries'] > 0; assert not snap.warnings; assert nia_watch.load_seen()"
ENTRYPOINT ["python", "-B", "-m", "jt.workbench.production"]
CMD ["serve"]
HEALTHCHECK --start-period=10s --interval=15s --timeout=5s CMD ["python", "-B", "-m", "jt.workbench.production", "healthcheck"]
