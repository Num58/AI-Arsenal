# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
"""In-memory local search over the catalog, with optional task recommendations."""

from dataclasses import dataclass
import re
import unicodedata

from desktop_core import LABELS, localized_text


FIELDS = (
    ("name", 120),
    ("keywords", 90),
    ("url", 85),
    ("source", 75),
    ("summary", 65),
    ("summary_zh", 65),
    ("category", 60),
    ("location", 52),
    ("author", 50),
    ("release", 45),
    ("type", 30),
)
ALIAS_SEPARATOR = re.compile(r"[,，、;；\n]")
WORDS = re.compile(r"[\u3400-\u9fff]+|[^\W_\u3400-\u9fff]+")
QUERY_PREFIX = re.compile(r"^(?:我(?:想|要)(?:找|做|查|看看)?|帮我(?:找|查|看看)?|请帮我|请|我该怎么|怎么|如何)")
QUERY_SUFFIX = re.compile(r"(?:的工具|的skill|的技能|有没有|有哪些|有什么|怎么做|是什么|在哪里|在哪|呢|吗)$")
PULL_REQUEST = re.compile(r"(?<![a-z\d])(?:prs?|pull[\s_-]*requests?|merge[\s_-]*requests?)(?![a-z\d])")
REVIEW = re.compile(r"审(?:查|核|阅)|评审|检查|检视|review|code[\s_-]*check")
CURRENT_CHANGE = re.compile(r"(?:本次|这次|此次|当前)(?:的)?(?:代码)?(?:改动|变更|修改|提交)")
DEPLOY = re.compile(r"部署|上线|deploy(?:ment)?|rollout")
NOTES = re.compile(r"笔记|记录|文档|知识库|手册|历史|之前|以前|notes?|docs?|runbook|documentation")
STATUS = re.compile(r"状态|失败|故障|日志|运行|现在|正在|status|logs?|health")


def _text(value):
    if isinstance(value, (tuple, list)):
        value = " ".join(str(v) for v in value)
    return unicodedata.normalize("NFKC", str(value or "")).casefold()


def _compact(value):
    return "".join(WORDS.findall(_text(value)))


def _phrases(query):
    canonical = _compact(query)
    shortened = canonical
    for _ in range(2):
        shortened = QUERY_PREFIX.sub("", shortened)
        shortened = QUERY_SUFFIX.sub("", shortened)
    return tuple(dict.fromkeys(p for p in (canonical, shortened) if p))


def _intents(text, query=False):
    compact = _compact(text)
    intents = set()
    if (REVIEW.search(compact) and (PULL_REQUEST.search(text) or CURRENT_CHANGE.search(compact))
            or query and compact in {"pr", "prs", "pullrequest", "pullrequests", "mergerequest"}):
        intents.add("pr_review")
    if DEPLOY.search(compact) and NOTES.search(compact) and not STATUS.search(compact):
        intents.add("deployment_notes")
    return frozenset(intents)


@dataclass(frozen=True)
class SearchHit:
    record: dict
    badge: str = ""
    reason: str = ""
    task_name: str = ""


@dataclass(frozen=True)
class _Entry:
    record: dict
    fields: tuple
    searchable: str
    intents: frozenset
    aliases: tuple


class SearchIndex:
    def __init__(self, records):
        entries = []
        for record in records:
            fields = tuple((key, text, _compact(text), weight) for key, weight in FIELDS
                           if (text := _text(LABELS.get(record["type"], "") if key == "type" else record.get(key))))
            searchable = " ".join(compact for _, _, compact, _ in fields)
            intent_text = " ".join(text for key, text, _, _ in fields if key in ("name", "summary", "summary_zh", "keywords", "category"))
            aliases = ()
            if record["type"] == "task":
                aliases = tuple(filter(None, (_compact(text) for text in (
                    record["name"], *ALIAS_SEPARATOR.split(record.get("keywords", ""))
                ))))
            entries.append(_Entry(record, fields, searchable, _intents(intent_text), aliases))
        self.entries = tuple(sorted(entries, key=lambda e: (_text(e.record["name"]), e.record["id"])))
        self.by_id = {entry.record["id"]: entry for entry in self.entries}
        self.tasks = tuple(entry for entry in self.entries if entry.record["type"] == "task")

    def _task(self, phrases, intents):
        for phrase in phrases:
            exact = [entry for entry in self.tasks if phrase in entry.aliases]
            if exact:
                return min(exact, key=lambda entry: entry.aliases.index(phrase))
        matches = [entry for entry in self.tasks if intents & entry.intents]
        if len(matches) == 1:
            return matches[0]
        return None

    @staticmethod
    def _score(entry, phrases, words, intents):
        best = 0
        for key, raw, compact, weight in entry.fields:
            for i, phrase in enumerate(phrases):
                if compact == phrase:
                    strength = 112 if key == "name" else 95
                elif phrase and phrase in compact:
                    if phrase.isascii() and len(phrase) <= 3 and not re.search(r"(?<![\w])" + re.escape(phrase) + r"(?![a-z0-9])", raw):
                        continue
                    strength = 51 if compact.startswith(phrase) else 27
                else:
                    continue
                best = max(best, weight + strength - 8 * i)
        if len(words) > 1 and all(word in entry.searchable for word in words):
            best = max(best, 75)
        if intents & entry.intents:
            best = max(best, 83)
        return best

    def search(self, query, kind=""):
        query = _text(query).strip()
        phrases = _phrases(query)
        if not phrases:
            return []
        intents = _intents(query, query=True)
        task = self._task(phrases, intents)
        result = {}

        def include(record):
            return not kind or record["type"] == kind

        if task:
            task_record = task.record
            for position, ref in enumerate(task_record.get("refs", ())):
                match = self.by_id.get(ref.get("id"))
                if match and include(match.record):
                    result[match.record["id"]] = SearchHit(match.record, "首选" if position == 0 else "备选",
                                                           localized_text(ref.get("note",""),ref.get("note_zh",""),reason=True), task_record["name"])
            if include(task_record):
                result[task_record["id"]] = SearchHit(task_record)

        words = WORDS.findall(query)
        rankings = []
        for entry in self.entries:
            record = entry.record
            if record["id"] in result or not include(record):
                continue
            score = self._score(entry, phrases, words, intents)
            if score:
                rankings.append((score, entry))
        for _, entry in sorted(rankings, key=lambda pair: pair[0], reverse=True):
            result[entry.record["id"]] = SearchHit(entry.record)
        return list(result.values())
