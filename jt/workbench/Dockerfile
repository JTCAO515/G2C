ARG JT_WORKBENCH_RUNTIME_IMAGE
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
COPY knowledge/visitor/entries/*.json ./knowledge/visitor/entries/
COPY knowledge/watch/nia-seen.v1.json ./knowledge/watch/nia-seen.v1.json
COPY scripts/fact_cards_due.py scripts/nia_watch.py ./scripts/
ENV PYTHONPATH=/workbench:/workbench/backend/fact:/workbench/backend/trace PYTHONDONTWRITEBYTECODE=1
USER 10031:10031
RUN python -B -c "from datetime import date; import jt.workbench.production; import jt.workbench.daily_questions; from scripts import fact_cards_due, nia_watch; from deploy.hk import hot_switches; from jt.workbench.picks_protocol import load_places_catalog; from jt.workbench.facts_console import load_facts_snapshot; assert hot_switches.KNOWN; assert load_places_catalog(); assert load_facts_snapshot(date.today()).rows; assert nia_watch.load_seen()"
ENTRYPOINT ["python", "-B", "-m", "jt.workbench.production"]
CMD ["serve"]
HEALTHCHECK --start-period=10s --interval=15s --timeout=5s CMD ["python", "-B", "-m", "jt.workbench.production", "healthcheck"]
