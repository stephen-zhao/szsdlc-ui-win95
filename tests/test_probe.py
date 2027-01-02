"""Temporary (WI-0165): how often random hang-ups make each event loop log an error on Windows. Always fails, to report."""
import collections, logging, random, socket, struct, sys, threading, time
import pytest
from szsdlc_ui_win95.registry import Registry
from szsdlc_ui_win95.server import make_server

LINGER = struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0)


def stress(loop, style, seconds=9):
    errors = collections.Counter()
    class H(logging.Handler):
        def emit(self, r):
            e = r.exc_info and r.exc_info[1]; tb = e and e.__traceback__
            while tb and tb.tb_next: tb = tb.tb_next
            errors[f"{r.getMessage()[:75]} | {e!r:.90} | {tb and (tb.tb_frame.f_code.co_name, tb.tb_lineno)}"] += 1
    h = H(); logging.getLogger("asyncio").addHandler(h)
    server = make_server(Registry(), "127.0.0.1", 0); server._server.config.loop = loop
    t = threading.Thread(target=server.serve_forever, daemon=True); t.start()
    until = time.monotonic() + seconds; counts = [0] * 6
    path = "/" if style != "post" else "/api/quit"

    def client(i):
        rnd = random.Random(i)
        while time.monotonic() < until:
            try:
                with socket.create_connection(("127.0.0.1", server.server_port), timeout=5) as c:
                    head = f"{'POST' if style == 'post' else 'GET'} {path} HTTP/1.1\r\nHost: localhost:{server.server_port}\r\nConnection: close\r\n"
                    if style == "post": head += "Content-Length: 2\r\n\r\n{}"
                    else: head += "\r\n"
                    c.sendall(head.encode())
                    if style == "all":
                        while c.recv(65536): pass
                    elif style in ("head", "post"): c.recv(rnd.choice((1, 200, 500)))
                    elif style == "random": time.sleep(rnd.random() * .006)
                    elif style == "linger":
                        time.sleep(rnd.random() * .006); c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, LINGER)
                counts[i] += 1
            except OSError: pass
    ts = [threading.Thread(target=client, args=(i,)) for i in range(6)]
    [x.start() for x in ts]; [x.join() for x in ts]; time.sleep(.3)
    began = time.monotonic(); server.shutdown(); took = time.monotonic() - began; t.join(10); server.server_close()
    logging.getLogger("asyncio").removeHandler(h)
    return f"STRESS {loop[-17:]:<17} {style:<7} connections={sum(counts)} errors={sum(errors.values())} stop={took:.1f}s {dict(errors)}"


def test_probe():
    pytest.fail("\n" + "\n".join(stress(loop, style) for style in ("all", "head", "post", "random", "linger") for loop in ("auto", "asyncio:SelectorEventLoop")))
