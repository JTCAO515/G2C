"""#2493: links in an answer that was given reviewed fact cards are checked against the cards' own sources.

Replay fc-2454-1207 (#2454): with the Palace Museum card injected, a Chinese answer wrote the card's ticket link as
`https://ticket.dpm.gov.cn/` although the card says `ticket.dpm.org.cn`. The model copied the host wrong.

Only an answer whose turn received fact cards is touched; the cards' sources reach the worker as citations keyed
`attraction:` / `business:` / `travel:` (cj_api.lio_fact_blocks), and they are yielded while the prompt is built,
before any answer text. Without such a citation (CJ_LIO_FACT_BLOCKS off, or no card matched) the chunks pass through
untouched, chunk for chunk. With one, every http(s) link in the answer text is sorted by its host:

- the host is exactly a source's host: kept as written;
- the host is a source's host with the second-to-last label, a generic one (gov / org / com / net / edu), swapped
  for another, as in ticket.dpm.gov.cn against ticket.dpm.org.cn, while every other label, including a distinctive
  name such as dpm, is the same: the link is replaced by that source's URL. Any other difference is a different site
  and is left alone: www.12306.cn or www.gov.cn against www.badaling.cn, english.cq.gov.cn against
  english.beijing.gov.cn, and also a different last label, since www.shanghaimuseum.cn and www.shanghaimuseum.net are
  the museum's two sites (west and east). When several sources qualify, the one with the same path wins; if that
  still leaves more than one, the link is left alone;
- anything else (links from other tools, or the model's own): left untouched and only counted.

One audit line per such answer gives the counts, never the links: LIO_FACT_URLS run_id=… kept=… replaced=… other=….
Streamed text is held back only while it may end inside a link, so a link split across chunks is judged whole.
"""
import logging
import re
from contextlib import closing, nullcontext
from urllib.parse import urlsplit

FACT_SOURCE_PREFIXES = ('attraction:', 'business:', 'travel:')
# A link: scheme, then anything up to whitespace, brackets, quotes or CJK punctuation.
_URL = re.compile(r'https?://[^\s<>"\'()\[\]{}，。；：！？、（）【】「」『』《》　]+', re.I)
# Sentence or Markdown characters that may follow a link but are not part of it.
_TRAILING = '.,;:!?*_~'
_SCHEMES = ('https://', 'http://')
# A held-back tail longer than this is not a link still arriving; it is judged as it is.
MAX_HELD = 2048


def _host(url):
    try:
        return urlsplit(url).hostname
    except ValueError:
        return None


# Second-level labels that say what kind of site it is, not which one; a model may swap one for another when copying
# a host such as ticket.dpm.org.cn.
GENERIC = frozenset(('gov', 'org', 'com', 'net', 'edu'))
# Labels that never tell two sites apart on their own: the suffixes and the usual host prefixes.
_NOT_A_NAME = GENERIC | {'cn', 'www', 'm', 'en', 'english', 'wap'}


def _suffix_swapped(host, source):
    """True when the two hosts differ only in the second-to-last label, both of those labels are generic, and they
    share a distinctive label (a name, not www or a suffix): ticket.dpm.gov.cn vs ticket.dpm.org.cn; not www.gov.cn vs
    www.org.cn, www.12306.cn vs www.badaling.cn, or www.shanghaimuseum.cn vs www.shanghaimuseum.net."""
    a, b = host.split('.'), source.split('.')
    if len(a) != len(b) or len(a) < 3:
        return False
    different = [index for index, (x, y) in enumerate(zip(a, b)) if x != y]
    if different != [len(a) - 2] or a[different[0]] not in GENERIC or b[different[0]] not in GENERIC:
        return False
    return any(label not in _NOT_A_NAME for index, label in enumerate(a) if index != different[0])


class FactUrls:
    """Per answer: wrap() the worker's chunks; fix_text() for an answer that arrives whole outside the stream."""

    def __init__(self, run_id):
        self.run_id = run_id
        self.sources = []           # source URLs of this turn's fact cards, in order
        self.hosts = set()          # their hosts
        self.counts = dict(kept=0, replaced=0, other=0)

    @property
    def active(self):
        return bool(self.sources)

    def _choose(self, url, host):
        path = urlsplit(url)._replace(scheme='', netloc='').geturl()
        candidates = [source for source in dict.fromkeys(self.sources) if _suffix_swapped(host, _host(source) or '')]
        if len(candidates) > 1:
            same_path = [source for source in candidates
                         if urlsplit(source)._replace(scheme='', netloc='').geturl() == path]
            candidates = same_path
        return candidates[0] if len(candidates) == 1 else None

    def _replace(self, match):
        whole = match.group(0)
        url = whole.rstrip(_TRAILING)
        tail = whole[len(url):]
        host = _host(url)
        if host is not None and host in self.hosts:
            self.counts['kept'] += 1
            return whole
        chosen = self._choose(url, host) if host is not None else None
        if chosen is None:
            self.counts['other'] += 1
            return whole
        self.counts['replaced'] += 1
        return chosen + tail

    def fix_text(self, text):
        """The text with its links judged as above; unchanged when this turn had no fact card."""
        return _URL.sub(self._replace, text) if self.active else text

    def fix_whole(self, text):
        """fix_text for a whole answer that replaces whatever was streamed; the counts start again, so the audit line
        counts each link of the final answer once."""
        self.counts = dict(kept=0, replaced=0, other=0)
        return self.fix_text(text)

    def _safe_end(self, held):
        """How much of the held text cannot end inside a link that is still arriving."""
        if len(held) > MAX_HELD:
            return len(held)
        last = None
        for last in _URL.finditer(held):
            pass
        if last is not None and last.end() == len(held):
            return last.start()
        lower = held.lower()
        for size in range(min(len(held), len(_SCHEMES[0])), 0, -1):
            if any(scheme.startswith(lower[-size:]) for scheme in _SCHEMES):
                return len(held) - size
        return len(held)

    def wrap(self, chunks):
        """The chunks with links fixed. Non-text chunks pass at once and in order; a fact-card citation turns the
        check on, and the first text chunk without one before it leaves the whole stream untouched."""
        held, decided = '', False
        with closing(chunks) if hasattr(chunks, 'close') else nullcontext():
            for chunk in chunks:
                if not isinstance(chunk, str):
                    key = getattr(chunk, 'key', None)
                    if not decided and isinstance(key, str) and key.startswith(FACT_SOURCE_PREFIXES) and getattr(chunk, 'url', None):
                        self.sources.append(chunk.url)
                        self.hosts.add(_host(chunk.url))
                    yield chunk
                    continue
                decided = True
                if not self.active:
                    yield chunk
                    continue
                held += chunk
                end = self._safe_end(held)
                if end:
                    text, held = self.fix_text(held[:end]), held[end:]
                    if text:
                        yield text
            if held:
                yield self.fix_text(held)
        self.log()

    def log(self):
        if self.active and any(self.counts.values()):
            logging.getLogger('cj_usage.audit').info('LIO_FACT_URLS run_id=%s kept=%d replaced=%d other=%d',
                                                     self.run_id, self.counts['kept'], self.counts['replaced'],
                                                     self.counts['other'])
