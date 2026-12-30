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
signed in; $STUB_HANG makes it never answer. $STUB_PID names a file for its
process id, written once it has the message. The log is optional.

The log keeps the message's last text as `user`, and any before it as `context`.

A message can also say how its own turn goes, for a test that drives the page:
`!fail WHY` fails, `!talk TEXT` answers without proposing, `!slow` takes a while,
and `!slowfail WHY` takes one to fail.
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
    if "ready" in tool["inputSchema"]["properties"]:  # the gateway's own check
        wrong, right = {"ready": "maybe"}, {"ready": True}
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


def talk(text: str, is_error: bool = False) -> None:
    # Claude Code marks the message that says it has no login; what it says is no sign of that.
    marked = {"error": "authentication_failed"} if is_error and text.startswith("Not logged in") else {}
    send({"type": "assistant", "session_id": SESSION, **marked,
          "message": {"role": "assistant", "model": "stub", "content": [{"type": "text", "text": text}]}})
    send({"type": "result", "subtype": "success", "duration_ms": 1, "duration_api_ms": 0, "is_error": is_error,
          "num_turns": 1, "session_id": SESSION, "result": text})


def main() -> None:
    if sys.argv[1:] == ["--version"]:
        print("0.0.0 (stand-in)")
        return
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
                content = msg["message"]["content"]
                texts = [content] if isinstance(content, str) else [b["text"] for b in content]
                log["context"], log["user"] = texts[:-1], texts[-1]
                order, _, words = str(log["user"]).split("\n")[0].partition(" ")
                if os.environ.get("STUB_PID"):
                    with open(os.environ["STUB_PID"] + ".new", "w", encoding="utf-8") as fh:
                        fh.write(str(os.getpid()))
                    os.replace(os.environ["STUB_PID"] + ".new", os.environ["STUB_PID"])
                # The gateway's check asks for the numbers to have something to stop.
                if os.environ.get("STUB_HANG") or str(log["user"]).startswith("Write the numbers"):
                    time.sleep(60)
                elif order == "!fail" or os.environ.get("STUB_FAIL"):
                    talk(words if order == "!fail" else os.environ["STUB_FAIL"], is_error=True)
                elif order == "!slowfail":
                    time.sleep(3)
                    talk(words, is_error=True)
                elif order == "!talk":
                    talk(words)
                else:
                    if order == "!slow":
                        time.sleep(3)
                    turn(resumed)
    finally:
        if os.environ.get("STUB_LOG"):
            with open(os.environ["STUB_LOG"], "w", encoding="utf-8") as fh:
                json.dump(log, fh)


if __name__ == "__main__":
    main()
