# Contributing

This repository is the public wrapper for a hosted MCP server. It contains the server code,
the Docker build and the registry metadata — not the private operator infrastructure.

## Ground rules

- The server stays **standard library only**. No runtime dependencies, no network calls from
  the tools.
- The tools stay **small and named by function**. A new tool needs a lifecycle reason, not a
  feature wish.
- The output stays **text**. Nothing in a response may ask a reader to run a command, sign
  something or move funds.
- Claims must be checkable: if the README says a test covers something, the test exists.

## Local checks

```sh
python3 -I server.py --http        # 127.0.0.1:8787
python3 -m py_compile server.py
```

The CI workflow runs the same syntax check plus a three-step protocol smoke.

## Changing the published server

The hosted endpoint is released by the operator. A change here reaches production only after
the operator deploys it, so a merged pull request is not a deploy.

## Security

Do not open a public issue for a vulnerability. See [SECURITY.md](SECURITY.md).
