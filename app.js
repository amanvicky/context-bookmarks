"use strict";
const $ = id => document.getElementById(id);
const est = t => t ? Math.max(1, Math.ceil(t.length / 4)) : 0;
const PREFIX = { read: "r", search: "s", grep: "s", test: "t", run: "t" };
let store = {};

function sample() {
  const msgs = [{ role: "user", content: "Fix the flaky checkout tests and keep the API stable." }];
  const files = ["cart.py", "payments.py", "checkout.py", "tests/test_checkout.py"];
  for (let step = 0; step < 14; step++) {
    const kind = ["read", "search", "test"][step % 3];
    let content;
    if (kind === "read") content = "# " + files[step % 4] + "\n" +
      Array.from({length: 90}, (_, i) => `${i}  def handler_${i}(req): return process(req, step=${i})`).join("\n");
    else if (kind === "search") content =
      Array.from({length: 45}, (_, i) => `${files[i % 4]}:${(i * 37) % 900}: checkout_total = compute(cart)`).join("\n");
    else content =
      Array.from({length: 30}, () => "FAILED tests/test_checkout.py::test_discount - assert 90 == 100").join("\n");
    msgs.push({ role: "tool", name: kind === "read" ? "read_file" : kind === "search" ? "grep" : "run_tests", kind, content });
    msgs.push({ role: "assistant", content: `Step ${step}: narrowing down the discount rounding bug.` });
  }
  return msgs;
}

function compress(msgs, budget) {
  store = {};
  const counters = {};
  const out = msgs.map(m => ({ ...m }));
  const sizes = out.map(m => est(m.content || ""));
  let total = sizes.reduce((a, b) => a + b, 0);
  const before = total;
  const order = out.map((m, i) => i)
    .filter(i => ["tool", "observation", "function"].includes(out[i].role))
    .sort((a, b) => sizes[b] - sizes[a] || a - b);
  for (const i of order) {
    if (total <= budget) break;
    const p = PREFIX[(out[i].kind || "").toLowerCase()] || "o";
    counters[p] = (counters[p] || 0) + 1;
    const id = p + counters[p];
    store[id] = out[i].content;
    const first = (out[i].content || "").trim().split("\n")[0].slice(0, 80);
    out[i] = { ...out[i], bookmark: id,
      content: `[${id} ${out[i].name || "tool"}, ~${sizes[i]} tok: ${first} — load('${id}') for full text]` };
    total += est(out[i].content) - sizes[i];
    sizes[i] = est(out[i].content);
  }
  // Stage 1: collapse oldest pointer runs into checkpoint lines.
  while (total > budget) {
    const idx = out.map((m, i) => m.bookmark ? i : -1).filter(i => i >= 0);
    if (idx.length < 2) break;
    const take = idx.slice(0, Math.max(2, Math.floor(idx.length / 2)));
    const ids = take.map(i => out[i].bookmark);
    const line = `[checkpoint: earlier observations bookmarked as ${ids.join(", ")} — load(id) returns any of them verbatim]`;
    const removed = take.reduce((a, i) => a + sizes[i], 0);
    out[take[0]] = { role: "system", content: line, checkpoint: ids };
    sizes[take[0]] = est(line);
    for (const i of take.slice(1).reverse()) { out.splice(i, 1); sizes.splice(i, 1); }
    total += est(line) - removed;
  }
  return { out, before, after: sizes.reduce((a, b) => a + b, 0) };
}

function render(result) {
  const box = $("output");
  box.textContent = "";
  for (const m of result.out) {
    const div = document.createElement("div"); div.className = "msg";
    const role = document.createElement("div"); role.className = "role";
    role.textContent = m.role + (m.name ? " · " + m.name : "");
    div.appendChild(role);
    const ids = m.bookmark ? [m.bookmark] : (m.checkpoint || []);
    if (ids.length) {
      const p = document.createElement("p");
      p.textContent = m.content + " ";
      for (const id of ids) {
        const b = document.createElement("button");
        b.className = "pointer"; b.textContent = "load('" + id + "')";
        b.onclick = () => {
          $("loadedTitle").hidden = false;
          const pre = $("loaded"); pre.hidden = false;
          pre.textContent = store[id];  // textContent: no HTML injection
          pre.scrollIntoView({ behavior: "smooth", block: "nearest" });
        };
        p.appendChild(b); p.appendChild(document.createTextNode(" "));
      }
      div.appendChild(p);
    } else {
      const pre = document.createElement("pre"); pre.textContent = m.content;
      div.appendChild(pre);
    }
    box.appendChild(div);
  }
  const pct = result.before ? Math.round(100 * (result.before - result.after) / result.before) : 0;
  $("stats").textContent =
    `~${result.before} → ~${result.after} tokens (${pct}% saved), ${Object.keys(store).length} bookmarks`;
}

function run() {
  $("err").textContent = "";
  let msgs;
  try { msgs = JSON.parse($("input").value); }
  catch (e) { $("err").textContent = "Not valid JSON: " + e.message; return; }
  if (!Array.isArray(msgs)) { $("err").textContent = "Expected a JSON array of messages."; return; }
  render(compress(msgs, Number($("budget").value)));
}

$("budget").addEventListener("input", () => { $("budgetOut").textContent = $("budget").value; run(); });
$("sample").addEventListener("click", () => { $("input").value = JSON.stringify(sample(), null, 1); run(); });
$("run").addEventListener("click", run);
$("input").value = JSON.stringify(sample(), null, 1);
run();
