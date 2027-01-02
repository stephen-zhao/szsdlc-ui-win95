"""Temporary (WI-0165): which hang-ups make each event loop log an error on Windows. Always fails, to report."""
import logging, socket, struct, threading, time
import pytest
from szsdlc_ui_win95.web.server import Server


def reset(s):
    import sys
    s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0))


def raw(kind):
    l = socket.create_server(("127.0.0.1", 0)); c = socket.create_connection(l.getsockname()); s, _ = l.accept()
    if kind == "linger": reset(c); c.close()
    if kind == "unread": s.sendall(b"x" * 10); time.sleep(.05); c.close()
    if kind == "send-after-close":
        c.close(); time.sleep(.05)
        try: s.sendall(b"x")
        except OSError as e: return f"send {e!r}"
    if kind == "unread-send":
        s.sendall(b"x"); time.sleep(.05); c.close(); time.sleep(.05)
        try: s.sendall(b"x")
        except OSError as e: kind += f" send {e!r}"
    time.sleep(.05)
    try: s.shutdown(socket.SHUT_RDWR); out = "ok"
    except OSError as e: out = repr(e)
    s.close(); l.close(); return f"{kind}: {out}"


def scenario(loop, name, close_header, n, stop_at_once=False):
    errors = []
    class H(logging.Handler):
        def emit(self, r): errors.append(f"{r.getMessage()[:60]} {r.exc_info and r.exc_info[1]!r}")
    h = H(); logging.getLogger("asyncio").addHandler(h)
    closed = threading.Event()

    async def app(scope, receive, send):
        if name == "before-head": closed.wait(5); time.sleep(.02)
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-length", b"2000")]})
        await send({"type": "http.response.body", "body": b"x" * 1000, "more_body": True})
        if name == "between": closed.wait(5); time.sleep(.02)
        if name == "stop-in-request": server.stop()
        await send({"type": "http.response.body", "body": b"x" * 1000})
        if name == "after-body": closed.wait(5); time.sleep(.02)

    server = Server(app, "127.0.0.1", 0, token="")
    server._server.config.loop = loop
    t = threading.Thread(target=server.serve_forever, daemon=True); t.start()
    for _ in range(n):
        closed.clear()
        try:
            with socket.create_connection(("127.0.0.1", server.server_port), timeout=5) as c:
                c.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n" + (b"Connection: close\r\n" if close_header else b"") + b"\r\n")
                if name == "linger": c.recv(9000); reset(c)
                elif name != "before-head": c.recv(1 if name != "read-head" else 900)
        except OSError: break
        closed.set()
        if name == "stop-in-request": break
    if not stop_at_once: time.sleep(.3)
    began = time.monotonic(); server.shutdown(); took = time.monotonic() - began; t.join(10); server.server_close()
    logging.getLogger("asyncio").removeHandler(h)
    return f"{loop[-22:]:<22} {name:<16} close={close_header!s:<5} now={stop_at_once!s:<5} errors={len(errors)}/{n} stop={took:.1f}s {errors[:1]}"


def test_probe():
    out = [raw(k) for k in ("linger", "unread", "send-after-close", "unread-send")]
    for loop in ("auto", "asyncio:SelectorEventLoop"):
        for name in ("before-head", "between", "after-body", "read-head", "linger", "stop-in-request"):
            for close in (True, False):
                out += [scenario(loop, name, close, 30), scenario(loop, name, close, 1, True)]
    pytest.fail("\n" + "\n".join(out))
