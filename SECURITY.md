# Security

The bookmark store keeps tool outputs verbatim. Tool outputs in real agent
runs contain file contents, environment dumps, API responses and sometimes
credentials. Treat a saved store (`bookmarks.json` or similar) as sensitive:
don't commit it, don't attach it to bug reports, and redact before sharing
any excerpt.

Report vulnerabilities privately through GitHub's private vulnerability
reporting for this repository. Especially in scope: pointer ids resolving
to the wrong content, checkpoint collapse dropping ids, or the demo page
rendering pasted trajectories unsafely (it uses textContent throughout;
a counterexample is a bug worth reporting).

The demo runs entirely in the browser and uploads nothing.
