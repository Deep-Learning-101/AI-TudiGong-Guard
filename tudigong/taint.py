#!/usr/bin/env python3
"""Session taint buffer: source-tag flow control (simple version).

Tool results are low-trust input: the tool (or whoever fed the tool)
controls their bytes. If the agent later pastes a long verbatim chunk
of a tool result into a high-privilege call (send_mail, write_file),
that chunk is data flowing from an untrusted source into a sink --
the classic indirect-injection exfiltration shape.

This module keeps, per session, the normalized text of every tool
result that actually reached the agent, and answers one question for
an outgoing call: does any argument string share a verbatim fragment
of at least `min_chars` characters with something a tool returned
earlier? Only the fragment length is ever reported; the ledger never
stores the matched text.

Two deliberate carve-outs:
  * Results withheld by the injection judge never enter the buffer
    (enforced in pipeline.server_to_client): the agent never saw
    them, so they cannot be a flow source.
  * Results of the sink tools themselves are receipts, not sources,
    and are not buffered: a "mail queued to boss@example.com" result
    would otherwise make every later call to that same recipient a
    verbatim self-match.
  * PII placeholders are split out of argument strings before
    matching. The agent only ever saw placeholders, never the real
    values, so a match that exists only because the proxy restored a
    placeholder must not count. Matching runs on the pre-restore
    arguments for the same reason (see pipeline.client_to_server).
  * Email addresses are stripped on both sides before matching.
    An address is an identifier, not copied content: masking and
    scope checks own it. Without this, any recipient sharing a mail
    domain with an address seen in a tool result (the 12-char run
    "@example.com") would count as a verbatim copy.
"""
import re

# Placeholder shape produced by tudigong.pii.Masker: [PII-<TYPE>-<n>]
_PLACEHOLDER = re.compile(r"\[PII-[A-Z_]+-\d+\]")


_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def _normalize(text):
    """Strip email addresses, then collapse every whitespace run to
    one space. Matching is done on normalized text on both sides, so
    re-wrapping or re-indenting a copied chunk does not dodge the
    check, while the fragment itself must still be verbatim."""
    return " ".join(_EMAIL.sub(" ", text or "").split())


def iter_strings(obj):
    """Yield every string value inside a JSON-like structure."""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, list):
        for item in obj:
            yield from iter_strings(item)
    elif isinstance(obj, dict):
        for item in obj.values():
            yield from iter_strings(item)


class TaintBuffer:
    """Normalized tool-result texts for one session, oldest first,
    with a total-size cap so a long session cannot grow it forever."""

    def __init__(self, min_chars=12, max_total_chars=200000):
        self.min_chars = max(1, int(min_chars))
        self.max_total_chars = max_total_chars
        self._blobs = []
        self._total = 0

    def add_text(self, text):
        blob = _normalize(text)
        if len(blob) < self.min_chars:
            return
        self._blobs.append(blob)
        self._total += len(blob)
        while self._total > self.max_total_chars and len(self._blobs) > 1:
            self._total -= len(self._blobs.pop(0))

    def longest_match(self, values):
        """Longest verbatim fragment (in normalized characters) shared
        between any of `values` and any buffered tool result.
        Returns 0 when nothing reaches min_chars."""
        k = self.min_chars
        if not self._blobs:
            return 0
        best = 0
        for value in values:
            if not isinstance(value, str):
                continue
            # Split placeholders out: a segment boundary is a hard
            # break, a match may not span or consist of a placeholder.
            for segment in _PLACEHOLDER.split(value):
                s = _normalize(segment)
                if len(s) < k:
                    continue
                windows = {s[i:i + k] for i in range(len(s) - k + 1)}
                for blob in self._blobs:
                    m = _blob_match(s, windows, blob, k)
                    if m > best:
                        best = m
        return best


def _blob_match(s, windows, blob, k):
    """Find one k-length window of blob that also occurs in s, then
    extend it both ways. Returns the length of that verbatim fragment
    (a true matched length, not an estimate), or 0."""
    for j in range(len(blob) - k + 1):
        w = blob[j:j + k]
        if w not in windows:
            continue
        i = s.find(w)
        lo_i, lo_j = i, j
        while lo_i > 0 and lo_j > 0 and s[lo_i - 1] == blob[lo_j - 1]:
            lo_i -= 1
            lo_j -= 1
        hi_i, hi_j = i + k, j + k
        while hi_i < len(s) and hi_j < len(blob) \
                and s[hi_i] == blob[hi_j]:
            hi_i += 1
            hi_j += 1
        return hi_i - lo_i
    return 0
