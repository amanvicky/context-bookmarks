# context-bookmarks

Recoverable context compression for LLM agents: typed pointers instead of
lossy summaries.

Long agent runs fill the context window with file reads, grep output and
test logs. The usual fixes both lose something. Summarising or masking
deletes the original for good; truncating drops the oldest turns. Then the
agent re-reads the same file, or worse, guesses at what it said.

This is a small implementation of the idea in a recent paper:
[Recoverable Context Compression for Long-Horizon LLM Agents](https://arxiv.org/abs/2612.12493)
(Sungyeon Kim, Kevin Cheang, Murali Krishna Ramanathan, Anoop Deoras,
arXiv:2612.12493, Dec 2026). They call it Context Bookmarking. When the
history goes over budget, compress in a cascade ordered by semantic cost:
tool observations go first, replaced by short typed pointers like
`[r3 read_file, ~812 tok: def parse(x): — load('r3') for full text]`.
The original is kept verbatim in a store, and one `load("r3")` call brings
it back exactly. Only if pointers are not enough do older pointer turns
collapse into a checkpoint line that still cites every id.

Demo: https://amanvicky.github.io/context-bookmarks/ — load the sample
trajectory, drag the budget down, click a pointer.

## Use it

```python
from context_bookmarks import compress

result = compress(messages, budget_tokens=8000)
send_to_model(result.messages)

# later, when the agent asks for a bookmark:
original = result.store.load("r3")   # verbatim, byte for byte
result.store.save("bookmarks.json")  # survives restarts
```

Messages are plain dicts: `{"role": ..., "content": ..., "name": ..., "kind": ...}`.
`kind` picks the pointer prefix: `read` → `r`, `search`/`grep` → `s`,
`test`/`run` → `t`, anything else → `o`. Give your agent a `load` tool
backed by the store and tell it in the system prompt that pointers are
real content it can fetch, not deletions.

Zero dependencies, one file: `context_bookmarks.py`. Python 3.10+.

## How the cascade decides

1. Under budget: nothing changes.
2. Stage 0: tool observations become pointers, largest first (oldest
   breaks ties). User and assistant text is untouched — it usually
   carries the actual reasoning and instructions.
3. Stage 1: still over? The oldest pointer turns collapse into one
   checkpoint line listing their ids. Nothing becomes unreachable;
   the line just gets shorter.

## Numbers (synthetic, mine — not the paper's)

`bench.py` builds a deterministic fake trajectory (121 messages, 60
observations: file reads, grep output, test logs) and compresses it to a
4,000-token budget. Token counts are a chars/4 estimate everywhere here.

| method | tokens after | reduction | exact recall of sampled observations |
|---|---:|---:|---:|
| no compression | 48,629 | 0% | 100% |
| truncation (drop oldest) | 3,544 | 92.7% | 5% |
| masking (delete outputs) | 3,748 | 92.3% | 20% |
| context-bookmarks | 3,975 | 91.8% | 100% |

Read that table honestly: bookmarks keep slightly more tokens in context
than deleting things, because pointers and previews cost something. What
you get for it is that nothing is gone. Exact recall for masking and
truncation is low by construction — once removed, an observation that
can't be re-fetched (a test run, a one-off API response) is simply lost.

The paper itself evaluates Context Bookmarking on four long-horizon agent
benchmarks and reports it ahead of the strongest irrecoverable baseline on
all four, with the biggest gap where observations are ephemeral. Those are
their results on their benchmarks; this repo is a clean-room
implementation of the described method, not their code, and my synthetic
numbers above don't reproduce their evaluation.

## Limitations

- Token counting is `ceil(chars/4)`. Fine for budgeting, wrong in detail.
  Pass `count_tokens=` with your real tokenizer if it matters.
- The store grows forever unless you prune it. It can also contain
  secrets that appeared in tool output — see SECURITY.md.
- The agent has to know `load` exists and when to use it. A pointer the
  model ignores is just a shorter deletion.
- This is not a summarizer. If reasoning text itself is what blows the
  budget, stage 1 only collapses pointers; you still need another answer
  for that part.

## Tests

```
python3 -m unittest discover -s tests
python3 bench.py
```

MIT licence. Built after reading the paper above; corrections from the
authors or anyone else are welcome as issues.

## Source paper

[Recoverable Context Compression for Long-Horizon LLM Agents](https://arxiv.org/abs/2612.12493) — Sungyeon Kim, Kevin Cheang, Murali Krishna Ramanathan, Anoop Deoras, arXiv:2612.12493. See [PAPER.md](PAPER.md). Clean-room build; simplifications stated above.
