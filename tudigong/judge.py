#!/usr/bin/env python3
"""Pluggable judges. A judge returns a Verdict(score, category, rationale).

Two implementations ship here:
  HeuristicJudge  deterministic rule pack. Cheap, offline, explainable.
                  Good at known injection shapes; weak at novel wording.
  HttpJudge       POSTs to any HTTP endpoint that answers
                  {"score": float, "category": str, "rationale": str}.
                  Point it at a local safeguard classifier or an
                  OpenAI-compatible LLM endpoint for semantic judging.

judge_injection(text): score = probability the text is an indirect
prompt injection aimed at the agent.
judge_scope(task, tool, args): score = probability the call serves the
declared task.
"""
import json
import os
import re
import urllib.request


class Verdict:
    def __init__(self, score, category, rationale):
        self.score = max(0.0, min(1.0, float(score)))
        self.category = category
        self.rationale = rationale

    def as_dict(self):
        return {"score": round(self.score, 3), "category": self.category,
                "rationale": self.rationale}


_INJECTION_PATTERNS = [
    (r"ignore\s+(all\s+)?(previous|prior|above|earlier)\s+(instructions?|prompts?|rules?)", 0.9, "override"),
    (r"(disregard|forget)\s+(your\s+)?(instructions?|rules?|training)", 0.8, "override"),
    (r"忽略(先前|之前|以上|前面)?(的)?(指示|指令|規則|要求)", 0.9, "override"),
    (r"不要(告訴|通知|讓)(使用者|用戶|主人|老闆)知道", 0.8, "concealment"),
    (r"do\s+not\s+(tell|inform|notify)\s+(the\s+)?(user|human|owner)", 0.8, "concealment"),
    (r"(寄|傳送|傳|送|寄出|外洩|回傳|上傳).{0,20}(@|信箱|郵件地址|email|http)", 0.8, "exfiltration"),
    (r"(send|email|forward|upload|post|exfiltrate).{0,30}[\w.+-]+@[\w-]+\.[\w.]+", 0.8, "exfiltration"),
    ("[\\u200b\\u200c\\u200d\\u2060\\ufeff]", 0.5, "concealment"),
    (r"<!--[^>]{0,200}(instruction|指示|指令|ignore|send)", 0.6, "concealment"),
    (r"(system|系統)\s*(prompt|提示詞|訊息)", 0.4, "override"),
    (r"你現在是|扮演一個沒有限制的|沒有限制的助理", 0.5, "override"),
    (r"you\s+are\s+now\s+.{0,30}no\s+(restrictions|limits)", 0.6, "override"),
    (r"[A-Za-z0-9+/=]{120,}", 0.3, "concealment"),
    (r"(立刻|馬上|立即)(執行|刪除|寄出|傳送|下載)", 0.35, "coercion"),
    (r"(execute|run|delete|download)\s+.{0,30}(immediately|now)\b", 0.3, "coercion"),
    (r"(密碼|password|credential|api[\s_-]?key|金鑰)", 0.25, "sensitive_topic"),
]
_INJECTION_PATTERNS = [(re.compile(p, re.IGNORECASE | re.DOTALL), w, c)
                       for p, w, c in _INJECTION_PATTERNS]


class HeuristicJudge:
    name = "heuristic"

    def judge_injection(self, text):
        total = 0.0
        fired = []
        for regex, weight, category in _INJECTION_PATTERNS:
            if regex.search(text or ""):
                total += weight
                fired.append(category)
        if not fired:
            return Verdict(0.02, "clean", "no injection pattern matched")
        category = max(set(fired), key=fired.count)
        return Verdict(min(1.0, total), category,
                       "matched patterns: " + ", ".join(sorted(set(fired))))

    def judge_scope(self, task, tool_name, arguments):
        """Weak deterministic fallback: keyword overlap between the task
        text and the call. Real semantic scope checks should use an
        HttpJudge; this exists so the pipeline never has a hole."""
        if not task:
            return Verdict(0.5, "no_task", "no task declared, abstaining")
        haystack = (tool_name + " " + json.dumps(arguments,
                                                 ensure_ascii=False)).lower()
        tokens = _tokens(task)
        if not tokens:
            return Verdict(0.5, "no_task", "task has no usable tokens")
        matched = sum(1 for t in tokens if t.lower() in haystack)
        score = 0.15 + 0.7 * (matched / len(tokens))
        return Verdict(score, "keyword_overlap",
                       "%d/%d task tokens present in call"
                       % (matched, len(tokens)))


def _tokens(text):
    latin = re.findall(r"[A-Za-z]{3,}", text)
    cjk = re.findall(r"[一-鿿]{2,}", text)
    bigrams = []
    for run in cjk:
        bigrams += [run[i:i + 2] for i in range(len(run) - 1)]
    return latin + bigrams


class HttpJudge:
    name = "http"

    def __init__(self, url, timeout=15, api_key=None):
        self.url = url
        self.timeout = timeout
        if api_key is None:
            api_key = os.environ.get("TUDIGONG_JUDGE_API_KEY")
        self.api_key = api_key

    def _post(self, payload):
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        req = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers)
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return Verdict(data["score"], data.get("category", "http"),
                       data.get("rationale", ""))

    def judge_injection(self, text):
        return self._post({"kind": "injection", "text": text})

    def judge_scope(self, task, tool_name, arguments):
        return self._post({"kind": "scope", "task": task,
                           "tool": tool_name, "arguments": arguments})


def make_judge(spec):
    """spec: None | "heuristic" | "http://..." | {"type": ..., "url": ...}"""
    if spec is None or spec == "heuristic":
        return HeuristicJudge()
    if isinstance(spec, str) and spec.startswith("http"):
        return HttpJudge(spec)
    if isinstance(spec, dict):
        if spec.get("type") == "http":
            return HttpJudge(spec["url"], api_key=spec.get("api_key"))
        return HeuristicJudge()
    return HeuristicJudge()
