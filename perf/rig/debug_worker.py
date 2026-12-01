"""Run one worker pass with a full traceback (debug aid; same composition as deploy.hk.entrypoint._run_worker)."""
import sys, traceback, os
sys.path[:0] = ['/app', '/app/scripts']
from pathlib import Path
from deploy.hk import entrypoint as e
from deploy.hk.configuration import load_secret_environment, Runtime, authorization
from deploy.hk.demo_login import signing_socket
from cj_api.real_services import RealServices, RealTools
from cj_api.local_app import ISSUER, scope_for
import run_worker
load_secret_environment('worker')
runtime = Runtime.load('/tmp/g2c-beta', worker=True)
services = RealServices.from_environment(runtime.auth, authorization_guard=authorization, demo_subjects=runtime.demo_subjects, national_subjects=runtime.demo_subjects)
tools = RealTools(services, buffered_streaming_subjects=runtime.demo_subjects)
database = runtime.database()
from cj_trip.confirmation import ConfirmationSigner
from deploy.hk.configuration import decoded
signer = ConfirmationSigner(decoded('CJ_BETA_CONFIRMATION_B64', length=32))
try:
    with signing_socket(runtime):
        out = run_worker.run_once(database, services.model, runtime.auth, tools_configuration=tools, real_services=services, account_admission=True,
            hk_beta_b_run_credential=True, hk_demo_scopes=frozenset(scope_for(ISSUER, s) for s in runtime.demo_subjects),
            lio_confirmation=signer, memory_configuration_for_scope=runtime.memory_configuration_for_scope)
    print('OUTCOMES', out)
except BaseException:
    traceback.print_exc()
