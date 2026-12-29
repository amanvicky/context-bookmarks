"""Recoverable context compression for LLM agents.

Implements the Context Bookmarking idea from Kim et al.,
"Recoverable Context Compression for Long-Horizon LLM Agents"
(arXiv:2612.12493): when a message history exceeds a token budget,
remove content in order of increasing semantic cost, but keep every
removed observation reachable through a deterministic pointer that one
load() call resolves to the verbatim original.

Token counts here are a heuristic estimate: ceil(len(text) / 4).
That is close enough for budgeting; it is not a real tokenizer.
Swap in your model's tokenizer via the `count_tokens` argument if
you need exact numbers.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field

__all__ = ["BookmarkStore", "compress", "estimate_tokens", "Result"]

# Pointer prefixes by observation kind. r1, s2, t3, o4 ...
KIND_PREFIX = {
    "read": "r",
    "search": "s",
    "grep": "s",
    "test": "t",
    "run": "t",
    "tool": "o",
}

_POINTER_RE = re.compile(r"\[([rst o]\d+)\b")


def estimate_tokens(text: str) -> int:
    """Heuristic token estimate: ceil(chars / 4), minimum 1 for non-empty."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


def _kind_of(msg: dict) -> str:
    kind = (msg.get("kind") or "").lower()
    if kind in KIND_PREFIX:
        return kind
    name = (msg.get("name") or "").lower()
    for key in ("read", "search", "grep", "test", "run"):
        if key in name:
            return key
    return "tool"


def _is_observation(msg: dict) -> bool:
    return msg.get("role") in ("tool", "observation", "function")


@dataclass
class BookmarkStore:
    """Verbatim store behind the pointers. JSON-serialisable."""

    items: dict = field(default_factory=dict)   # id -> {kind, name, content}
    counters: dict = field(default_factory=dict)  # prefix -> last number

    def put(self, content: str, kind: str = "tool", name: str = "") -> str:
        prefix = KIND_PREFIX.get(kind.lower(), "o")
        n = self.counters.get(prefix, 0) + 1
        self.counters[prefix] = n
        bid = f"{prefix}{n}"
        self.items[bid] = {"kind": kind, "name": name, "content": content}
        return bid

    def load(self, bid: str) -> str:
        """Return the verbatim original for a pointer id. KeyError if unknown."""
        return self.items[bid]["content"]

    def __contains__(self, bid: str) -> bool:
        return bid in self.items

    def __len__(self) -> int:
        return len(self.items)

    def to_json(self) -> str:
        return json.dumps({"items": self.items, "counters": self.counters})

    @classmethod
    def from_json(cls, text: str) -> "BookmarkStore":
        data = json.loads(text)
        return cls(items=data["items"], counters=data["counters"])

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.to_json())

    @classmethod
    def load_file(cls, path: str) -> "BookmarkStore":
        with open(path, encoding="utf-8") as f:
            return cls.from_json(f.read())


@dataclass
class Result:
    messages: list
    store: BookmarkStore
    tokens_before: int
    tokens_after: int
    stage: int  # 0 = pointers only, 1 = checkpoint collapse used, -1 = untouched

    @property
    def saved_pct(self) -> float:
        if not self.tokens_before:
            return 0.0
        return 100.0 * (self.tokens_before - self.tokens_after) / self.tokens_before


def _preview(content: str, limit: int = 80) -> str:
    first = " ".join(content.strip().splitlines()[:1]) if content.strip() else ""
    first = first.strip()
    if len(first) > limit:
        first = first[: limit - 1] + "…"
    return first


def _pointer_text(bid: str, msg: dict, tokens: int) -> str:
    name = msg.get("name") or _kind_of(msg)
    prev = _preview(msg.get("content", ""))
    text = f"[{bid} {name}, ~{tokens} tok"
    if prev:
        text += f": {prev}"
    return text + f" — load('{bid}') for full text]"


def compress(messages, budget_tokens, store=None, count_tokens=estimate_tokens):
    """Compress `messages` (list of {role, content, name?, kind?}) to budget.

    Cascade, cheapest semantic cost first:
      Stage 0: replace tool observations with typed pointers, largest
               and oldest first. User/assistant text is untouched.
      Stage 1: if still over budget, collapse the oldest run of
               pointer messages into one checkpoint line that cites
               every pointer id, so nothing becomes unreachable.
    If even that is not enough, the checkpoint keeps growing from the
    oldest end; the most recent messages are preserved last.
    Already under budget: returns the input unchanged.
    """
    store = store if store is not None else BookmarkStore()
    msgs = [dict(m) for m in messages]
    sizes = [count_tokens(m.get("content", "")) for m in msgs]
    before = sum(sizes)
    if before <= budget_tokens:
        return Result(msgs, store, before, before, -1)

    total = before
    # Stage 0: observations, largest first, oldest breaks ties.
    order = sorted(
        (i for i, m in enumerate(msgs) if _is_observation(m)),
        key=lambda i: (-sizes[i], i),
    )
    for i in order:
        if total <= budget_tokens:
            break
        bid = store.put(msgs[i].get("content", ""), _kind_of(msgs[i]),
                        msgs[i].get("name", ""))
        new = _pointer_text(bid, msgs[i], sizes[i])
        msgs[i] = {**msgs[i], "content": new, "bookmark": bid}
        total += count_tokens(new) - sizes[i]
        sizes[i] = count_tokens(new)

    stage = 0
    # Stage 1: collapse oldest pointer runs into checkpoint lines.
    while total > budget_tokens:
        idx = [i for i, m in enumerate(msgs) if m.get("bookmark")]
        if len(idx) < 2:
            break
        stage = 1
        # Collapse the oldest half of pointer messages (at least 2).
        take = idx[: max(2, len(idx) // 2)]
        ids = [msgs[i]["bookmark"] for i in take]
        line = ("[checkpoint: earlier observations bookmarked as "
                + ", ".join(ids)
                + " — load(id) returns any of them verbatim]")
        removed = sum(sizes[i] for i in take)
        first = take[0]
        msgs[first] = {"role": "system", "content": line,
                       "checkpoint": ids}
        sizes[first] = count_tokens(line)
        for i in reversed(take[1:]):
            del msgs[i]
            del sizes[i]
        total += count_tokens(line) - removed

    return Result(msgs, store, before, sum(sizes), stage)


def pointers_in(messages):
    """All bookmark ids cited in a message list, in order."""
    seen = []
    for m in messages:
        if m.get("bookmark"):
            seen.append(m["bookmark"])
        seen.extend(m.get("checkpoint", []))
    return seen


if __name__ == "__main__":  # tiny demo
    demo = [
        {"role": "user", "content": "Fix the failing parser test."},
        {"role": "tool", "name": "read_file", "kind": "read",
         "content": "def parse(x):\n" + "    return x\n" * 200},
        {"role": "tool", "name": "grep", "kind": "search",
         "content": "parser.py:12: parse\n" * 100},
        {"role": "assistant", "content": "The bug is in parse(); patching it."},
    ]
    r = compress(demo, budget_tokens=120)
    for m in r.messages:
        print(m["role"], ":", m["content"][:110])
    print(f"\n~{r.tokens_before} -> ~{r.tokens_after} tokens "
          f"({r.saved_pct:.0f}% saved), stage {r.stage}")
    first = pointers_in(r.messages)[0]
    print(f"load('{first}') -> {len(r.store.load(first))} chars, verbatim")
