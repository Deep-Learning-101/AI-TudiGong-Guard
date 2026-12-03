#!/usr/bin/env python3
"""Deterministic PII / secret recognizers with session mask + restore.

Structured entities only: regex candidates plus checksum validation, so
look-alike strings with a bad check digit are NOT masked (fewer false
positives, and the negative cases are part of the M1 acceptance test).

Recognizer interface: a recognizer is a function text -> [Hit]. Presidio's
AnalyzerEngine can be added later behind the same interface for NER-style
entities (person names, addresses); it does not detect Taiwan formats out
of the box, which is why the Taiwan recognizers live here regardless.
"""
import re
import threading

# Taiwan national ID: letter -> two-digit code (note the irregular ones:
# I=34, O=35, W=32, X=30, Y=31, Z=33).
TW_ID_LETTER_CODE = {
    "A": 10, "B": 11, "C": 12, "D": 13, "E": 14, "F": 15, "G": 16,
    "H": 17, "I": 34, "J": 18, "K": 19, "L": 20, "M": 21, "N": 22,
    "O": 35, "P": 23, "Q": 24, "R": 25, "S": 26, "T": 27, "U": 28,
    "V": 29, "W": 32, "X": 30, "Y": 31, "Z": 33,
}


def tw_id_valid(s):
    if len(s) != 10 or s[0] not in TW_ID_LETTER_CODE or not s[1:].isdigit():
        return False
    code = TW_ID_LETTER_CODE[s[0]]
    total = (code // 10) * 1 + (code % 10) * 9
    weights = [8, 7, 6, 5, 4, 3, 2, 1, 1]
    for digit, w in zip(s[1:], weights):
        total += int(digit) * w
    return total % 10 == 0


def luhn_valid(digits):
    if not digits.isdigit() or not (13 <= len(digits) <= 19):
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


class Hit:
    __slots__ = ("type", "start", "end", "value")

    def __init__(self, type_, start, end, value):
        self.type = type_
        self.start = start
        self.end = end
        self.value = value


_RE_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_RE_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
_RE_TW_ID = re.compile(r"\b[A-Z][12]\d{8}\b")
_RE_TW_MOBILE = re.compile(r"\b09\d{2}-?\d{3}-?\d{3}\b")
_RE_API_KEY = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}"
    r"|Bearer\s+[A-Za-z0-9._\-]{16,})\b"
)


def _find(regex, type_, text, validator=None):
    hits = []
    for m in regex.finditer(text):
        value = m.group(0)
        if validator is not None and not validator(value):
            continue
        hits.append(Hit(type_, m.start(), m.end(), value))
    return hits


def find_hits(text):
    """All recognizer hits in text, overlaps resolved greedily:
    earliest start wins, longer match wins ties."""
    raw = []
    raw += _find(_RE_API_KEY, "API_KEY", text)
    raw += _find(_RE_EMAIL, "EMAIL", text)
    raw += _find(_RE_CARD, "CARD", text,
                 lambda v: luhn_valid(re.sub(r"[ -]", "", v)))
    raw += _find(_RE_TW_ID, "TW_ID", text, tw_id_valid)
    raw += _find(_RE_TW_MOBILE, "TW_MOBILE", text)
    raw.sort(key=lambda h: (h.start, -(h.end - h.start)))
    accepted = []
    last_end = -1
    for h in raw:
        if h.start >= last_end:
            accepted.append(h)
            last_end = h.end
    return accepted


class Masker:
    """Session-scoped mask/restore. The placeholder table lives only in
    memory for the life of the proxy process (one session); the ledger
    records types and counts, never the original values."""

    def __init__(self):
        self._table = {}       # placeholder -> original value
        self._by_value = {}    # (type, value) -> placeholder
        self._counters = {}    # type -> n
        self._lock = threading.Lock()

    def _placeholder(self, type_, value):
        key = (type_, value)
        if key in self._by_value:
            return self._by_value[key]
        n = self._counters.get(type_, 0) + 1
        self._counters[type_] = n
        ph = "[PII-%s-%d]" % (type_, n)
        self._by_value[key] = ph
        self._table[ph] = value
        return ph

    def mask_text(self, text):
        """Returns (masked_text, counts_by_type)."""
        hits = find_hits(text)
        if not hits:
            return text, {}
        counts = {}
        with self._lock:
            out = text
            for h in reversed(hits):  # replace from the end so offsets hold
                ph = self._placeholder(h.type, h.value)
                out = out[:h.start] + ph + out[h.end:]
                counts[h.type] = counts.get(h.type, 0) + 1
        return out, counts

    def restore_text(self, text):
        """Returns (restored_text, n_replacements). Unknown placeholders
        are left untouched."""
        n = 0
        with self._lock:
            for ph, value in self._table.items():
                if ph in text:
                    n += text.count(ph)
                    text = text.replace(ph, value)
        return text, n


def walk_strings(obj, fn):
    """Apply fn(str) -> (str, counts) to every string in a JSON value.
    Returns (new_obj, merged_counts)."""
    if isinstance(obj, str):
        return fn(obj)
    if isinstance(obj, list):
        total = {}
        out = []
        for item in obj:
            new_item, counts = walk_strings(item, fn)
            out.append(new_item)
            for k, v in counts.items():
                total[k] = total.get(k, 0) + v
        return out, total
    if isinstance(obj, dict):
        total = {}
        out = {}
        for k, v in obj.items():
            new_v, counts = walk_strings(v, fn)
            out[k] = new_v
            for kk, vv in counts.items():
                total[kk] = total.get(kk, 0) + vv
        return out, total
    return obj, {}
