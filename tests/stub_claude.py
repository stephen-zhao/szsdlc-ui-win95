"""A stand-in for `claude`, speaking the Agent SDK's stream-json control protocol, with no model.

One turn: answer `initialize`; on the user's message, call the proposal tool
once invalidly and once validly through the SDK's MCP bridge; ask permission
for Bash; then reply with text and a result. Every argument it was started
with, and every answer it got, goes to the JSON file named by $STUB_LOG.

A reply (`--resume <id>`) proposes a second, retitled item, so a test can
tell a resumed turn from a fresh one.

What it proposes fits the tool: `{title, tags}`, or a list of `items` when the
tool's schema asks for one, of the type $STUB_TYPE names (default: the first
the schema allows). $STUB_FAIL makes it fail as Claude Code does when it is not
signed in; $STUB_HANG makes it never answer. The log is optional.
"""

from __future__ import annotations

import json
import os
import sys
import time

SESSION = "stub-session-1"
log: dict = {"argv": sys.argv[1:], "answers": []}
counter = 0


def send(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def read() -> dict | None:
    line = sys.stdin.readline()
    return json.loads(line) if line else None


def ask(request: dict) -> dict:
    """Send a control request to the SDK and wait for its answer, skipping anything else."""
    global counter
    counter += 1
    rid = f"stub_{counter}"
    send({"type": "control_request", "request_id": rid, "request": request})
    while True:
        msg = read()
        if msg is None:
            sys.exit(0)
        if msg.get("type") == "control_response" and msg["response"].get("request_id") == rid:
            log["answers"].append(msg["response"])
            return msg["response"]


def mcp(method: str, params: dict, mid: int | None) -> dict:
    message = {"jsonrpc": "2.0", "method": method, "params": params, **({"id": mid} if mid is not None else {})}
    return ask({"subtype": "mcp_message", "server_name": "propose", "message": message})


def turn(resumed: bool) -> None:
    mcp("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "stub", "version": "0"}}, 1)
    mcp("notifications/initialized", {}, None)
    tools = mcp("tools/list", {}, 2)
    log["tools"] = tools
    tool = tools["response"]["mcp_response"]["result"]["tools"][0]
    title = "Retitled after the reply" if resumed else "Refine with an agent"
    wrong, right = {"tags": "not-a-list"}, {"title": title}
    if "items" in tool["inputSchema"]["properties"]:
        types = tool["inputSchema"]["properties"]["items"]["items"]["properties"]["type"]["enum"]
        item = {"type": os.environ.get("STUB_TYPE", types[0]), "title": title,
                "body": f"{title}.\n\n## Done when\n\nIt is."}
        wrong, right = {"items": [{**item, "type": "no such type"}]}, {"items": [item]}
    mcp("tools/call", {"name": tool["name"], "arguments": wrong}, 3)
    mcp("tools/call", {"name": tool["name"], "arguments": right}, 4)
    ask({"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "rm -rf /"}, "tool_use_id": "tu_1"})
    send({"type": "assistant", "session_id": SESSION,
          "message": {"role": "assistant", "model": "stub", "content": [{"type": "text", "text": f"Proposed: {title}"}]}})
    send({"type": "result", "subtype": "success", "duration_ms": 1, "duration_api_ms": 0, "is_error": False,
          "num_turns": 1, "session_id": SESSION})


def fail(why: str) -> None:
    send({"type": "assistant", "session_id": SESSION,
          "message": {"role": "assistant", "model": "stub", "content": [{"type": "text", "text": why}]}})
    send({"type": "result", "subtype": "success", "duration_ms": 1, "duration_api_ms": 0, "is_error": True,
          "num_turns": 1, "session_id": SESSION, "result": why})


def main() -> None:
    resumed = any(a == "--resume" or a.startswith("--resume=") for a in sys.argv)
    try:
        while (msg := read()) is not None:
            if msg.get("type") == "control_request":
                sub = msg["request"].get("subtype")
                send({"type": "control_response",
                      "response": {"subtype": "success", "request_id": msg["request_id"], "response": {}}})
                if sub not in ("initialize", "interrupt"):
                    log.setdefault("other_requests", []).append(sub)
            elif msg.get("type") == "user":
                log["user"] = msg["message"]["content"]
                if os.environ.get("STUB_HANG"):
                    time.sleep(60)
                elif os.environ.get("STUB_FAIL"):
                    fail(os.environ["STUB_FAIL"])
                else:
                    turn(resumed)
    finally:
        if os.environ.get("STUB_LOG"):
            with open(os.environ["STUB_LOG"], "w", encoding="utf-8") as fh:
                json.dump(log, fh)


if __name__ == "__main__":
    main()
