#!/usr/bin/env python3
"""Regression: a recipient sharing a mail domain with an address in a
tool result must NOT count as copied content; a verbatim content copy
still must. Run: python3 tests/taint_email_test.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tudigong.taint import TaintBuffer

buf = TaintBuffer(min_chars=12)
buf.add_text("name,email\n林小美,mei@example.com\n陳大文,wen@example.com")
# recipient at the same domain: only the "@example.com" run is shared
assert buf.longest_match(["boss@example.com"]) == 0, "domain suffix must not match"
# verbatim prose copy still matches
buf2 = TaintBuffer(min_chars=12)
buf2.add_text("交期為兩週，總價新台幣 128,000 元，聯絡人電話 0912-345-678")
assert buf2.longest_match(["總價新台幣 128,000 元，聯絡人電話 0912-345-678"]) >= 12
# copying an address itself is identifier territory, not taint
assert buf.longest_match(["mei@example.com"]) == 0
print("taint_email_test: 3/3 PASS")
