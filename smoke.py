#!/usr/bin/env python3
"""Protocol smoke for the published server: stdio, no dependencies."""

import json
import subprocess
import sys

STEPS = [
    {"jsonrpc": "2.0", "id": 1, "method": "initialize",
     "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "ci", "version": "0"}}},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
     "params": {"name": "recovery_plan", "arguments": {"need": "restart_worker"}}},
    {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
     "params": {"name": "recovery_terms", "arguments": {}}},
    {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
     "params": {"name": "recovery_plan", "arguments": {"need": "nonexistent"}}},
]


def main():
    payload = "\n".join(json.dumps(step) for step in STEPS) + "\n"
    proc = subprocess.run([sys.executable, "-I", "server.py"], input=payload,
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    replies = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert len(replies) == len(STEPS), replies

    assert replies[0]["result"]["protocolVersion"] == "2025-06-18"
    tools = sorted(tool["name"] for tool in replies[1]["result"]["tools"])
    assert tools == ["job_status", "recovery_plan", "recovery_terms", "start_job", "submit_plan"], tools
    assert "Acceptance test" in replies[2]["result"]["content"][0]["text"]
    assert "How a job works" in replies[3]["result"]["content"][0]["text"]
    assert replies[4]["error"]["code"] == -32602
    print("smoke ok:", ", ".join(tools))


if __name__ == "__main__":
    main()
