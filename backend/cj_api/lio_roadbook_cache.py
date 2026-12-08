"""ROADBOOK.1 public place content in Postgres (#1607, migration 0064 `cj_roadbook_place_cache`).

Used instead of the worker's in-process MemoryRoadbookCache when CJ_ROADBOOK_PG_CACHE=1 (deploy/hk/roadbook_relay.py;
default off), so enriched places survive a worker restart. Only public place
content is stored: the key from lio_roadbook.cache_key (a Gaode POI, or the city and Chinese name, with the prompt
version) and the place's ROADBOOK.1 content; nothing about the caller. The runtime reads and writes inside the
caller's own account-bound connection (LocalDatabase.connect), which 0064's policies require, and can only insert:
the first content written for a place and prompt version stays (a new prompt version starts afresh).

A database that cannot be read before any supplier call is `unavailable` (503, nothing sent). Content that was paid
for but cannot be written is still returned to the caller; the failure is reported once per write as an ALERT line.
"""
import sys

import psycopg
from psycopg.types.json import Jsonb

from .composition import CompositionUnavailable
from .lio_roadbook import PROMPT_VERSION
from .plugin_tools import PluginError

READ = 'SELECT content FROM public.cj_roadbook_place_cache WHERE place_key=%s AND prompt_version=%s'
WRITE = ('INSERT INTO public.cj_roadbook_place_cache(place_key,prompt_version,content) VALUES (%s,%s,%s) '
         'ON CONFLICT (place_key,prompt_version) DO NOTHING')
RETENTION_DAYS = 90
# What a runtime connection can raise besides psycopg's own errors: the pool checkout and authorization
# (CompositionUnavailable), the release gate (ValueError) and its control files (OSError).
UNREADABLE = (psycopg.Error, CompositionUnavailable, ValueError, OSError)


class PgRoadbookCache:
    """get/put as MemoryRoadbookCache, plus the caller's scope (the connection 0064's policies require)."""

    def __init__(self, database):
        self.database = database

    def get(self, key, *, scope):
        try:
            with self.database.connect(scope) as connection:
                row = connection.execute(READ, (key, PROMPT_VERSION)).fetchone()
        except UNREADABLE:
            raise PluginError(503, 'unavailable') from None
        if row is None:
            return None
        if type(row[0]) is not dict:
            raise PluginError(503, 'unavailable')
        return row[0]

    def put(self, key, value, *, scope):
        try:
            with self.database.connect(scope) as connection:
                connection.execute(WRITE, (key, PROMPT_VERSION, Jsonb(value)))
        except Exception:   # the content is already paid for: keep it for the caller whatever the write raised
            print('ALERT roadbook_cache_write_failed', file=sys.stderr, flush=True)


def purge_expired(connect):
    """Delete places cached more than RETENTION_DAYS ago. `connect` opens a cj_local_cleanup connection.

    Returns the number of rows deleted. 0064's policy, not this code, bounds what can be deleted. No scheduler is wired.
    """
    with connect() as connection, connection.transaction():
        connection.execute("SELECT set_config('cj.cleanup_purpose','roadbook_cache_retention',true)")
        return connection.execute('DELETE FROM public.cj_roadbook_place_cache '
                                  f"WHERE created_at < clock_timestamp() - interval '{RETENTION_DAYS} days'").rowcount


def clear(connect):
    """Delete every cached place (the operator's step before rolling 0064 back; its down refuses a non-empty cache).

    `connect` opens a cj_local_cleanup connection. Returns the number of rows deleted."""
    with connect() as connection, connection.transaction():
        connection.execute("SELECT set_config('cj.cleanup_purpose','roadbook_cache_clear',true)")
        return connection.execute('DELETE FROM public.cj_roadbook_place_cache').rowcount
