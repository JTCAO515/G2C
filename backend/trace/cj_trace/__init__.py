"""Lio per-RUN trace (#2646, build 100 E-1). Design and rules: docs/quality/lio-trace.md.

Automatic: every registered exit (cj_usage.registered_exit: model, tool and memory calls of the old chain and of
any chain that meters through it) is recorded with its exact prepared input and its output, while CJ_LIO_TRACE
names the account. Everything else is one line: cj_trace.record(binding, 'check', name, input=..., output=...).
Token counts (input, output, cache hits, thinking): cj_trace.attach_usage(call, ...) on the Call of a registered
exit (_PreparedCall.trace), or record(..., usage={...}).
"""
from .recorder import (SWITCH, SUBJECTS, EVERYONE, USAGE_KEYS, Call, PgSink, attach_usage, begin, block_run, chain_of, declare_new_chain, erase_scope,
                       floor_of, install, installed_sink, observe, record, run_blocked, run_floor, traced_scope, uninstall)
from .redact import VERSION as REDACTION_VERSION, redact_bytes, redact_text, redact_value

__all__ = ['SWITCH', 'SUBJECTS', 'EVERYONE', 'USAGE_KEYS', 'Call', 'PgSink', 'attach_usage', 'begin', 'chain_of', 'declare_new_chain',
           'block_run', 'erase_scope', 'floor_of', 'run_blocked', 'install', 'installed_sink', 'observe', 'record', 'run_floor', 'traced_scope', 'uninstall',
           'REDACTION_VERSION', 'redact_bytes', 'redact_text', 'redact_value']
