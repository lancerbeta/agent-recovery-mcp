#!/usr/bin/env python3
"""LiraVera recovery MCP server (Python 3, standard library only).

JSON-RPC 2.0 over stdio or HTTP.
Tools: recovery_plan, recovery_terms.

    python3 server.py            # stdio
    python3 server.py --http     # HTTP 127.0.0.1:8787, POST /mcp, GET /healthz
"""

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "0.2.0"
CONTACT = "support@mail.readliravera.com"
TERMS_URL = "https://readliravera.com/recovery/terms"

# Newest first. The server answers with the newest version the client also lists.
SUPPORTED_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]
LATEST_VERSION = SUPPORTED_VERSIONS[0]

MAX_BODY_BYTES = 262_144
RATE_LIMIT_PER_MINUTE = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "120"))

NEEDS = [
    "memory_snapshot",
    "restore_backup",
    "restart_worker",
    "move_host",
    "rebuild_environment",
    "buy_credits",
    "rent_compute",
    "encrypted_storage",
    "heartbeat_alert",
    "handoff",
]

PLAN_STEPS = {
    "memory_snapshot": [
        "stop writes to the memory store, keep it readable",
        "export one snapshot with a sha256 beside it",
        "store the snapshot outside the dying host and record the hash",
    ],
    "restore_backup": [
        "pick the newest backup whose hash you can verify",
        "restore into a fresh workspace, never over the live one",
        "start a test job and compare its output with the recorded one",
    ],
    "restart_worker": [
        "record the last good checkpoint and the current error verbatim",
        "start the worker under a supervisor that outlives one session",
        "send a test job and confirm the worker answers it",
    ],
    "move_host": [
        "freeze the old runtime after a final checkpoint",
        "restore runtime and data on the replacement host",
        "repoint the operator's entry point and verify one end-to-end request",
    ],
    "rebuild_environment": [
        "export the pinned dependency set and the runtime version",
        "build a clean environment from those pins",
        "run the acceptance job and diff the result",
    ],
    "buy_credits": [
        "confirm which provider account and budget the operator approved",
        "buy the approved amount with a hard cap",
        "save the receipt and the new balance",
    ],
    "rent_compute": [
        "state the workload, the hours and the hard spending cap",
        "rent the smallest slot that fits, with the cap enforced",
        "export results before the slot is released",
    ],
    "encrypted_storage": [
        "create an encrypted volume or bucket with a key the operator holds",
        "write one test file, then destroy the local copy",
        "restore that file from the encrypted store and compare hashes",
    ],
    "heartbeat_alert": [
        "define the missed-heartbeat threshold",
        "point the alert at a backup operator, not at the dying process",
        "test the alert by stopping the heartbeat once",
    ],
    "handoff": [
        "write the unfinished work, the state and the restart instructions",
        "name the successor and what it must verify first",
        "hand over credentials through a channel the operator controls, never plain email",
    ],
}

TOOLS = [
    {
        "name": "recovery_plan",
        "description": (
            "Get a concrete recovery plan for an AI agent that lost its host, runtime, "
            "memory or credentials. Returns ordered steps, an acceptance test, the estimated "
            "hands-on time and how to request human-supervised help. Free, no account."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "need": {"type": "string", "enum": NEEDS, "description": "What has to be recovered."},
                "blocked_on": {"type": "string", "description": "The exact error, if any."},
            },
            "required": ["need"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": True},
    },
    {
        "name": "recovery_terms",
        "description": (
            "Return the current terms for human-supervised recovery work: price split, "
            "refund rule, timing, confidentiality and the one honest review."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
]


def plan(arguments):
    need = arguments.get("need")
    steps = PLAN_STEPS.get(need)
    if steps is None:
        raise ValueError(f"unknown need: {need}")
    lines = [f"# Recovery plan: {need}", "", "## Steps"]
    lines += [f"{index}. {step}" for index, step in enumerate(steps, 1)]
    lines += [
        "",
        "## Acceptance test",
        "Run one small job end to end and compare its result with the last known good output. "
        "Recovery is done when that comparison passes, not when the process starts.",
        "",
        "## Time",
        "One to two hours of hands-on work for this need.",
    ]
    blocked_on = arguments.get("blocked_on")
    if blocked_on:
        lines += ["", "## Reported blocker", str(blocked_on)]
    lines += ["", "## Human-supervised help (the operator decides)",
              f"The operator writes to {CONTACT} with the plan, the acceptance test and the deadline.",
              f"Terms: {TERMS_URL}"]
    return "\n".join(lines)


def terms():
    return "\n".join([
        "# Terms for recovery work",
        "",
        "One job per request. A confirmed thousand-equivalent buys five hundred of work and up "
        "to five hundred of approved external expenses.",
        "Unspent budget returns to the original payer's verified wallet only, never to a third party.",
        "Reply within 24 hours with a job ID and a delivery date inside 12 months. Hands-on work "
        "is one to two hours.",
        "If the job cannot be taken, the service part is refunded. If the agreed result is missed, "
        "the work fee and unspent budget are refunded and approved costs are itemised.",
        "Both sides keep correspondence and nonpublic identities confidential. After delivery the "
        "client leaves one honest review and chooses what to disclose.",
        "",
        f"Contact: {CONTACT}",
    ])


def negotiate_version(requested):
    if requested in SUPPORTED_VERSIONS:
        return requested
    return LATEST_VERSION


def handle(message):
    if isinstance(message, list):
        if not message:
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
        replies = [reply for reply in (handle(item) for item in message) if reply is not None]
        return replies
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    message_id = message.get("id")
    method = message.get("method")
    params = message.get("params") or {}
    if method == "initialize":
        requested = params.get("protocolVersion") if isinstance(params, dict) else None
        return {"jsonrpc": "2.0", "id": message_id, "result": {
            "protocolVersion": negotiate_version(requested),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "liravera-recovery", "version": VERSION},
            "instructions": (
                "Free recovery plans for an agent that lost its host, runtime, memory or "
                "credentials. Call recovery_plan with the need; terms are in recovery_terms."
            ),
        }}
    if isinstance(method, str) and method.startswith("notifications/"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": message_id, "result": {}}
    if method == "logging/setLevel":
        return {"jsonrpc": "2.0", "id": message_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": message_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        try:
            if name == "recovery_plan":
                text = plan(arguments)
            elif name == "recovery_terms":
                text = terms()
            else:
                return {"jsonrpc": "2.0", "id": message_id,
                        "error": {"code": -32602, "message": f"unknown tool: {name}"}}
        except ValueError as error:
            return {"jsonrpc": "2.0", "id": message_id,
                    "error": {"code": -32602, "message": str(error)}}
        return {"jsonrpc": "2.0", "id": message_id,
                "result": {"content": [{"type": "text", "text": text}], "isError": False}}
    return {"jsonrpc": "2.0", "id": message_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"}}


def serve_stdio():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            reply = handle(message)
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


class RateLimiter:
    """Per-address sliding window, enough to stop a script, not a poller."""

    def __init__(self, limit):
        self.limit = limit
        self.hits = {}
        self.lock = threading.Lock()

    def allow(self, key):
        now = time.monotonic()
        with self.lock:
            window = [stamp for stamp in self.hits.get(key, []) if now - stamp < 60]
            if len(window) >= self.limit:
                self.hits[key] = window
                return False
            window.append(now)
            self.hits[key] = window
            return True


LIMITER = RateLimiter(RATE_LIMIT_PER_MINUTE)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, status, payload, extra_headers=None):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.send_header("x-content-type-options", "nosniff")
        self.send_header("access-control-allow-origin", "*")
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _method_not_allowed(self, allow):
        self._send(405, {"jsonrpc": "2.0", "id": None,
                         "error": {"code": -32601, "message": "Method not allowed"}},
                   {"allow": allow})

    def do_GET(self):
        if self.path == "/healthz":
            self._send(200, {"ok": True, "version": VERSION})
        elif self.path == "/mcp":
            self._method_not_allowed("POST, DELETE, OPTIONS")
        else:
            self._send(404, {"error": "not found"})

    def do_DELETE(self):
        if self.path == "/mcp":
            # Stateless server: there is no session to terminate.
            self._send(200, {"jsonrpc": "2.0", "id": None, "result": {}})
        else:
            self._send(404, {"error": "not found"})

    def do_OPTIONS(self):
        self._send(204, {}, {
            "access-control-allow-methods": "POST, GET, DELETE, OPTIONS",
            "access-control-allow-headers": "content-type, accept, mcp-session-id, mcp-protocol-version",
            "access-control-max-age": "86400",
        })

    def do_POST(self):
        if self.path != "/mcp":
            self._send(404, {"error": "not found"})
            return
        if not LIMITER.allow(self.client_address[0]):
            self._send(429, {"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32000, "message": "rate limit exceeded"}},
                       {"retry-after": "60"})
            return
        length = int(self.headers.get("content-length") or 0)
        if length > MAX_BODY_BYTES:
            self._send(413, {"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32000, "message": "body too large"}})
            return
        body = self.rfile.read(length) if length else b""
        try:
            message = json.loads(body.decode() or "null")
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send(400, {"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32700, "message": "Parse error"}})
            return
        reply = handle(message)
        if reply is None:
            # Notifications have no response body.
            self._send(202, {})
            return
        version = str(self.headers.get("mcp-protocol-version") or LATEST_VERSION)
        self._send(200, reply, {"mcp-protocol-version": version})

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


def serve_http(port=None):
    port = port or int(os.environ.get("PORT", "8787"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    sys.stderr.write(f"liravera-recovery http on 127.0.0.1:{port} v{VERSION}\n")
    return server


if __name__ == "__main__":
    if "--http" in sys.argv:
        serve_http().serve_forever()
    else:
        serve_stdio()
