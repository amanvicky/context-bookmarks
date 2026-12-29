"""Synthetic benchmark. Deterministic fixture, no real agent traces.

Compares, at the same token budget:
  none       - keep everything (over budget)
  truncation - drop oldest messages until under budget
  masking    - replace tool outputs with "[output removed]", no recovery
  bookmarks  - this library
Exact recall = share of sampled original observations still recoverable
verbatim from what remains (for bookmarks: via load()).
"""
import random, time
from context_bookmarks import compress, estimate_tokens, pointers_in

def fixture(seed=7):
    rng = random.Random(seed)
    msgs = [{"role": "user", "content": "Fix the flaky checkout tests and keep the API stable."}]
    files = ["cart.py", "payments.py", "checkout.py", "models.py", "api.py", "tests/test_checkout.py"]
    for step in range(60):
        kind = rng.choice(["read", "search", "test"])
        if kind == "read":
            f = rng.choice(files)
            body = "\n".join(f"{i:4d}  def handler_{i}(req): return process(req, step={i})"
                             for i in range(rng.randint(60, 140)))
            msgs.append({"role": "tool", "name": "read_file", "kind": "read",
                         "content": f"# {f}\n{body}"})
        elif kind == "search":
            body = "\n".join(f"{rng.choice(files)}:{rng.randint(1,900)}: checkout_total = compute(cart)"
                             for _ in range(rng.randint(30, 80)))
            msgs.append({"role": "tool", "name": "grep", "kind": "search", "content": body})
        else:
            body = "\n".join(rng.choice([
                "PASSED tests/test_checkout.py::test_total",
                "FAILED tests/test_checkout.py::test_discount - assert 90 == 100",
                "WARNING DeprecationWarning: cart.total is deprecated",
            ]) for _ in range(rng.randint(20, 50)))
            msgs.append({"role": "tool", "name": "run_tests", "kind": "test", "content": body})
        msgs.append({"role": "assistant",
                     "content": f"Step {step}: narrowing down the discount rounding bug."})
    return msgs

def tokens(msgs):
    return sum(estimate_tokens(m["content"]) for m in msgs)

def truncate(msgs, budget):
    out = list(msgs)
    while tokens(out) > budget and len(out) > 1:
        out.pop(1)  # keep the user task, drop oldest after it
    return out

def mask(msgs, budget):
    out = [dict(m) for m in msgs]
    for m in sorted((m for m in out if m["role"] == "tool"),
                    key=lambda m: -len(m["content"])):
        if tokens(out) <= budget:
            break
        m["content"] = "[output removed]"
    return out

def recall(originals, kept_texts, load=None, ids=()):
    hits = 0
    for o in originals:
        if o in kept_texts or (load and any(load(i) == o for i in ids)):
            hits += 1
    return 100.0 * hits / len(originals)

def main():
    msgs = fixture()
    budget = 4000
    originals = [m["content"] for m in msgs if m["role"] == "tool"]
    sample = originals[::3]
    rows = []
    for name, fn in [("none", lambda: msgs),
                     ("truncation", lambda: truncate(msgs, budget)),
                     ("masking", lambda: mask(msgs, budget))]:
        t0 = time.perf_counter(); out = fn(); dt = (time.perf_counter() - t0) * 1000
        rows.append((name, tokens(out), recall(sample, [m["content"] for m in out]), dt))
    t0 = time.perf_counter(); r = compress(msgs, budget); dt = (time.perf_counter() - t0) * 1000
    rows.append(("context-bookmarks", r.tokens_after,
                 recall(sample, [m["content"] for m in r.messages],
                        load=r.store.load, ids=pointers_in(r.messages)), dt))
    base = rows[0][1]
    print(f"synthetic trajectory: {len(msgs)} messages, {len(originals)} observations, budget {budget} tok (chars/4 estimate)")
    print(f"{'method':<18} {'tokens':>8} {'reduction':>10} {'exact recall':>13} {'ms':>7}")
    for name, tok, rec, dt in rows:
        print(f"{name:<18} {tok:>8} {100*(base-tok)/base:>9.1f}% {rec:>12.0f}% {dt:>7.1f}")
    print(f"bookmarks stored: {len(r.store)}, stage reached: {r.stage}")

if __name__ == "__main__":
    main()
