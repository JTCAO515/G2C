"""Failed invite-code sign-in throttle for the HK API process (#1718).

Each invite exchange reserves one failure before the signer is asked; only a
granted session releases it. Parallel guesses therefore count up front and a
burst cannot slip past the limit between check and record.

Three sliding windows, all in this process's memory only (never persisted,
logged or returned; a restart starts empty, which only ever lowers the count):

- per client: ``PER_CLIENT`` failures in ``CLIENT_WINDOW`` seconds. The client
  key is the address Caddy writes into ``X-Forwarded-For`` (Caddy discards
  client-supplied values; the API port is not published). Requests without a
  single clean value share one ``unattributed`` key.
- short codes: the short code format is public, so every short-format failure
  also counts in one global ``SHORT_GLOBAL`` / ``SHORT_WINDOW`` window; when it
  is full, short codes are refused for everyone while long codes still work.
- all clients: ``GLOBAL`` failures in ``GLOBAL_WINDOW`` seconds stop new
  invite exchanges for everyone. Renewal of an existing session is not throttled.
"""
from collections import OrderedDict,deque
import ipaddress
import threading
import time

PER_CLIENT=5
CLIENT_WINDOW=15*60
SHORT_GLOBAL=10
SHORT_WINDOW=60*60
GLOBAL=60
GLOBAL_WINDOW=60*60
MAX_CLIENTS=4096
UNATTRIBUTED='unattributed'


def client_key(headers):
    """The single proxy-written client address, or the shared unattributed key."""
    values=headers.getlist('x-forwarded-for')
    if len(values)!=1 or ',' in values[0]:return UNATTRIBUTED
    try:return ipaddress.ip_address(values[0].strip()).compressed
    except ValueError:return UNATTRIBUTED


def _bucket_key(key):
    """#A01 P1-01: bucket IPv6 addresses to /64 subnet so rotating within one /64 allocation
    cannot evade per-client limits or exhaust MAX_CLIENTS, while leaving IPv4 and custom keys exact."""
    if not isinstance(key,str):
        return key
    try:
        addr=ipaddress.ip_address(key)
    except ValueError:
        return key
    if isinstance(addr,ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            return addr.ipv4_mapped.compressed
        return str(ipaddress.IPv6Network((addr,64),strict=False))
    return addr.compressed


class Throttle:
    def __init__(self,*,clock=time.monotonic,global_limit=GLOBAL,evict_oldest_client=False):
        self.clock=clock;self.lock=threading.Lock()
        self.global_limit=global_limit
        self.evict_oldest_client=bool(evict_oldest_client)
        self.clients=OrderedDict();self.short=deque();self.all=deque()

    @classmethod
    def for_formal_signin(cls,*,clock=time.monotonic):
        """#A01 P1-01: formal sign-in & password throttle without global 60/hr single-point DoS lockout
        and with bounded LRU client-table eviction so IP-spray floods cannot lock out legitimate travelers."""
        return cls(clock=clock,global_limit=None,evict_oldest_client=True)

    def _prune(self,now):
        for window,entries in ((SHORT_WINDOW,self.short),(GLOBAL_WINDOW,self.all)):
            while entries and entries[0]<=now-window:entries.popleft()
        for key in list(self.clients):
            entries=self.clients[key]
            while entries and entries[0]<=now-CLIENT_WINDOW:entries.popleft()
            if not entries:del self.clients[key]

    def reserve(self,key,*,short):
        """Count one failure now; return a release ticket, or None when refused."""
        bucket=_bucket_key(key)
        with self.lock:
            now=self.clock();self._prune(now)
            entries=self.clients.get(bucket)
            if (
                (self.global_limit is not None and len(self.all)>=self.global_limit)
                or (short and len(self.short)>=SHORT_GLOBAL)
                or (entries is not None and len(entries)>=PER_CLIENT)
                or (entries is None and not self.evict_oldest_client and len(self.clients)>=MAX_CLIENTS)
            ):
                return None
            if entries is None:
                while len(self.clients)>=MAX_CLIENTS:
                    # P2-3: preserve locked-out buckets (>= PER_CLIENT) against IP-spray LRU eviction;
                    # evict the oldest unlocked bucket first, falling back to oldest overall only if all are locked.
                    victim=next((k for k,v in self.clients.items() if len(v)<PER_CLIENT),None)
                    if victim is not None:
                        del self.clients[victim]
                    else:
                        self.clients.popitem(last=False)
                entries=self.clients[bucket]=deque()
            else:
                self.clients.move_to_end(bucket)
            entries.append(now)
            if self.global_limit is not None:
                self.all.append(now)
            if short:
                self.short.append(now)
            return (bucket,now,short)

    def release(self,ticket):
        """A granted session is not a failure: drop exactly the reserved entries."""
        bucket,stamp,short=ticket
        with self.lock:
            entries=self.clients.get(bucket)
            for target in (entries,self.all if self.global_limit is not None else None,self.short if short else None):
                if target is not None and stamp in target:target.remove(stamp)
            if entries is not None and not entries:
                self.clients.pop(bucket,None)
