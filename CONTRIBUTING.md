# Contributing

Small repo, simple rules:

- Run `python3 -m unittest discover -s tests` and `python3 bench.py`
  before opening a PR; paste the bench output if you touched compression.
- Keep the library zero-dependency and single-file unless there's a
  strong reason not to.
- If you change pointer format or cascade order, say why in the PR —
  agents in the wild may already have prompts that mention the format.
- Benchmark claims need a reproducible script. Synthetic fixtures must be
  labelled synthetic.
