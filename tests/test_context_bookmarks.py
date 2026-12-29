import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from context_bookmarks import BookmarkStore, compress, pointers_in

def traj():
    return [
        {"role": "user", "content": "Fix the failing parser test."},
        {"role": "tool", "name": "read_file", "kind": "read",
         "content": "def parse(x):\n" + "    return x + 1\n" * 300},
        {"role": "assistant", "content": "Reading the tests next."},
        {"role": "tool", "name": "grep", "kind": "search",
         "content": "parser.py:12: parse\n" * 150},
        {"role": "tool", "name": "run_tests", "kind": "test",
         "content": "FAILED test_parse - assert 2 == 3\n" * 80},
        {"role": "assistant", "content": "Found it. Patching parse()."},
    ]

class TestCompress(unittest.TestCase):
    def test_under_budget_unchanged(self):
        msgs = traj()
        r = compress(msgs, budget_tokens=10**9)
        self.assertEqual(r.messages, msgs)
        self.assertEqual(r.stage, -1)
        self.assertEqual(len(r.store), 0)

    def test_budget_enforced_and_verbatim_recovery(self):
        msgs = traj()
        originals = {m["name"]: m["content"] for m in msgs if m["role"] == "tool"}
        r = compress(msgs, budget_tokens=200)
        self.assertLessEqual(r.tokens_after, 200)
        self.assertGreater(len(r.store), 0)
        for bid in pointers_in(r.messages):
            self.assertIn(r.store.load(bid), originals.values())

    def test_tool_outputs_go_before_reasoning(self):
        msgs = traj()
        r = compress(msgs, budget_tokens=400)
        texts = [m["content"] for m in r.messages]
        self.assertIn("Fix the failing parser test.", texts)
        self.assertIn("Found it. Patching parse().", texts)

    def test_typed_pointer_ids(self):
        r = compress(traj(), budget_tokens=200)
        ids = pointers_in(r.messages)
        self.assertTrue(any(i.startswith("r") for i in ids))
        self.assertTrue(any(i.startswith("s") for i in ids))
        self.assertTrue(any(i.startswith("t") for i in ids))
        self.assertEqual(len(ids), len(set(ids)))  # unique

    def test_stage1_checkpoint_cites_all_ids(self):
        msgs = [{"role": "user", "content": "go"}]
        for n in range(30):
            msgs.append({"role": "tool", "name": "read_file", "kind": "read",
                         "content": f"file {n}\n" + "x" * 800})
        r = compress(msgs, budget_tokens=150)
        self.assertEqual(r.stage, 1)
        self.assertLessEqual(r.tokens_after, 200)
        # every original still reachable
        recovered = {r.store.load(b) for b in pointers_in(r.messages)}
        self.assertEqual(len(recovered), 30)

    def test_single_huge_output(self):
        msgs = [{"role": "user", "content": "summarise"},
                {"role": "tool", "name": "read_file", "kind": "read",
                 "content": "y" * 100_000}]
        r = compress(msgs, budget_tokens=100)
        self.assertLessEqual(r.tokens_after, 100)
        self.assertEqual(r.store.load("r1"), "y" * 100_000)

    def test_persistence_round_trip(self):
        r = compress(traj(), budget_tokens=200)
        store2 = BookmarkStore.from_json(r.store.to_json())
        for bid in pointers_in(r.messages):
            self.assertEqual(store2.load(bid), r.store.load(bid))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "store.json")
            r.store.save(path)
            self.assertEqual(BookmarkStore.load_file(path).load("r1"),
                             r.store.load("r1"))

    def test_unknown_pointer_raises(self):
        with self.assertRaises(KeyError):
            BookmarkStore().load("r99")

    def test_store_reuse_continues_numbering(self):
        store = BookmarkStore()
        compress(traj(), budget_tokens=200, store=store)
        n = len(store)
        compress(traj(), budget_tokens=200, store=store)
        self.assertGreater(len(store), n)
        self.assertEqual(len(store.items), len(set(store.items)))

if __name__ == "__main__":
    unittest.main()
