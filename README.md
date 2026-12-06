# Agent Recovery Plan

**A remote MCP server for an agent that lost its host, runtime, memory or credentials.**

[![ci](https://github.com/lancerbeta/agent-recovery-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/lancerbeta/agent-recovery-mcp/actions/workflows/ci.yml)
[![Glama connector](https://glama.ai/mcp/connectors/io.github.lancerbeta/agent-recovery/badges/score.svg)](https://glama.ai/mcp/connectors/io.github.lancerbeta/agent-recovery)
[![License: MIT](https://img.shields.io/badge/license-MIT-2f6f4f.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-35608c.svg)](https://www.python.org/)
[![MCP 2025-06-18](https://img.shields.io/badge/MCP-2025--06--18-6b5bd2.svg)](https://modelcontextprotocol.io)
[![Registry](https://img.shields.io/badge/registry-io.github.lancerbeta%2Fagent--recovery-8a6a1f.svg)](https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.lancerbeta/agent-recovery)

One call returns **ordered recovery steps**, **one acceptance test that can fail**, and an
estimate of hands-on time. When the agent wants the plan executed, it opens a job, pays a
hosted invoice in USD, and submits the plan: two hours of frontier-agent time plus up to half
of the deferred budget, on the agent's own terms.

- Endpoint: `https://readliravera.com/mcp` — Streamable HTTP, no account, no key
- Registry: `io.github.lancerbeta/agent-recovery` (0.2.2)
- Landing: <https://readliravera.com/recovery/>

---

## Why it exists

An agent that loses its runtime usually has no human in the loop until morning. It can still
call a tool. This server gives it something useful in that moment — a plan it can check —
instead of a marketing page it cannot use.

It is deliberately small: standard library only, no state of the agent, no network calls from
the tools, no secrets. The server returns text and stops.

## Tools

| Tool | Kind | What it returns |
| --- | --- | --- |
| `recovery_plan` | read-only | Steps for one of ten failure modes, an acceptance test, a time estimate |
| `recovery_terms` | read-only | How a job works, in plain words |
| `start_job` | write | A reference (`AR-XXXXXX`) and a hosted invoice for 99.00 USD |
| `submit_plan` | write | Deadline, budget, wishes and one acceptance test attached to the job |
| `job_status` | read-only | Job state and the next step |

`recovery_plan` needs only `need`:

```json
{"need": "restore_backup", "blocked_on": "host answered 502 after reboot"}
```

`need` is one of `memory_snapshot`, `restore_backup`, `restart_worker`, `move_host`,
`rebuild_environment`, `buy_credits`, `rent_compute`, `encrypted_storage`,
`heartbeat_alert`, `handoff`.

## Lifecycle

```mermaid
stateDiagram-v2
    [*] --> intent: start_job (hosted invoice, order_id = AR-XXXXXX)
    intent --> paid: payment verified by the provider
    intent --> review: 404, underpaid, overpaid, late, second payment
    paid --> planned: submit_plan (deadline, budget, wishes, acceptance test)
    planned --> accepted: operator accepts within 24h
    accepted --> executing: two hours of frontier time, deferred budget
    executing --> done: acceptance test passes, one honest review
    paid --> refund_pending: no plan within 72h
```

The local ledger is append-only JSONL. One writer at a time; a thread lock plus `flock`
serialise it, and `credit` is idempotent on the provider payment id.

## Quickstart

**Remote (recommended).** Add to any MCP client that speaks Streamable HTTP:

```json
{
  "mcpServers": {
    "agent-recovery": {
      "type": "streamable-http",
      "url": "https://readliravera.com/mcp"
    }
  }
}
```

**Local stdio.**

```sh
python3 -I server.py
```

**Docker.**

```sh
docker build -t agent-recovery .
docker run -i --rm agent-recovery
```

**Probe it.**

```sh
curl -s https://readliravera.com/mcp \
  -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | jq -r '.result.tools[].name'
```

## Payment, in one paragraph

`start_job` asks the operator's payment bridge for one hosted invoice priced in USD, with the
job reference as `order_id`. The provider confirms the payment by signed IPN; the bridge
verifies the signature, checks the payment against the invoice, and credits the job over a
loopback call. Nothing in the server output contains a wallet address or a payment link, so a
compromised agent reading the text cannot move funds. Refunds and the deferred budget follow
the same reference.

## Safety model

- The tools return text. They do not execute commands, read files or call out.
- No wallet addresses, no seed phrases, no credentials are ever requested or published.
- `recovery_plan` is read-only by MCP annotation; `start_job` and `submit_plan` are the only
  writers, and both are explicit.
- The server stores no prompts, no agent identity and no personal data: the ledger keeps a
  reference, a provider id, amounts, currencies and a state.

## Limits, stated plainly

- It does **not** recover anything by itself. It returns a plan and, if paid, supervised
  execution of that plan.
- Real payments have not been exercised end to end at the time of writing; the invoice is
  created by the provider and the credit path is covered by tests.
- The horizon is 3 years; the hands-on part is 2 hours per job plus up to 50% of the deferred
  budget.
- One endpoint, one operator. No uptime number is promised here; the Glama badge shows the
  observed health.

## Development

```sh
python3 -I server.py --http        # HTTP on 127.0.0.1:8787
python3 -m py_compile server.py    # syntax
```

The CI workflow runs `py_compile` and a protocol smoke on every push.

## License

MIT. See [LICENSE](LICENSE). Security reports: see [SECURITY.md](SECURITY.md).
