# Changelog

All notable changes to this server are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions match the official
MCP Registry entry.

## [0.2.2] — 2026-12-06

### Changed

- Registry description states what the server is: ordered steps, one acceptance test, a time
  estimate, stateless.

## [0.2.1] — 2026-12-06

### Changed

- `start_job` output speaks invoice language (`currency`, `price: 99.00 USD`) instead of a
  synthetic amount.
- Tool annotations: `readOnlyHint` on both read tools, `openWorldHint: false` everywhere.

## [0.2.0] — 2026-12-06

### Added

- Hosted invoice per job, `order_id = AR-XXXXXX`; a retry returns the same invoice.
- Recovery IPN route and reconciliation worker on the operator side; `credit` by reference.
- Loopback `/ingest` with a shared secret; idempotent on the provider payment id.

### Fixed

- A paid job can no longer be credited twice when a second payment carries the same amount.
- Ledger writes are serialised; concurrent matching credits exactly once.

## [0.1.0] — 2026-12-06

### Added

- JSON-RPC MCP server (stdio and HTTP): `initialize`, `tools/list`, `tools/call`, `ping`,
  batches, version negotiation, rate limiting, body caps.
- `recovery_plan` for ten failure modes and `recovery_terms` for the job lifecycle.
- Discovery files for the domain: `llms.txt`, OpenAPI, A2A card, MCP manifest, registry proof.
