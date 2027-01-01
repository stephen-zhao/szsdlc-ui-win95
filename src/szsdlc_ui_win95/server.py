"""The composition root: the viewer's service, its web app and the server, wired together.

Routes (every project route is scoped by project id):

    GET  /api/meta                       viewer and szsdlc versions, and whether editing and agentic actions are on
    GET  /api/projects                   the projects this viewer serves
    GET  /api/projects/skipped           the ones it could not open, and why
    POST /api/projects  {location, asset_root?}  open a project: a folder here or a repository
                                         URL; any backend (needs the launch token)
    POST /api/p/<id>/refresh  {replace?} take the sdlc backend's latest, sending nothing;
                                         409 when unsent changes would be replaced
    GET  /api/p/<id>/project             name, backend, counts, load errors
    GET  /api/p/<id>/schema              the schema descriptor
    GET  /api/p/<id>/entities            one row per entity
    GET  /api/p/<id>/entities/<ref>      one entity in full
    GET  /api/p/<id>/roadmaps            placement, per horizon
    GET  /api/p/<id>/docs                generated views and loose documents
    GET  /api/p/<id>/doc?root=&path=     one document (front matter split, raw kept)
    GET  /api/p/<id>/raw?root=&path=     bytes, for images; never active content
    GET  /api/p/<id>/changes             unsent changes, and the edits this viewer made
    GET  /api/p/<id>/findings            szsdlc validate, as data
    POST /api/p/<id>/entities/<ref>/set  {expect, values, force?, reason?}  szsdlc set
    POST /api/p/<id>/entities/<ref>/tag  {expect, tags}  szsdlc tag (and /untag)
    POST /api/p/<id>/capture  {text, type?}  szsdlc capture: a thought into an intake type
    POST /api/p/<id>/entities/<ref>/refine  {expect, into, title?, parent?}  szsdlc refine, then link to a parent
    POST /api/p/<id>/entities/<ref>/assist/<feature>  {note?, draft?, on?}  an agent drafts; writes nothing
    POST /api/p/<id>/assist/<session>/reply  {message, draft?}  ask for a change to that draft
    POST /api/p/<id>/entities/<ref>/assist/<feature>/apply  {expect, draft}  apply the reviewed draft
    POST /api/p/<id>/send                szsdlc sync, once: send unsent changes
    POST /api/quit                       stop the viewer; only when its launcher allows it (`desktop.py`)
    GET  /api/openapi.json               the API, described

Layers, inside out (AGENTS.md, "Layers"): the core (`registry`, `project`,
`locations`, `documents`), then `services` (the viewer's operations, framework-free),
then `web` (FastAPI on uvicorn). This module is the only one that knows all three.

Hardening: loopback by default; any Host header the server was not started on is
refused (DNS rebinding); every POST needs a per-launch token embedded in the page,
plus a same-origin Origin; paths are contained to their root; CSP allows only the
server's own scripts.

Writes: an edit is one szsdlc operation, called in-process (`edits.py`), never a
file write, and passes the content hash the page was drawn from, so a change made
since is refused (409) rather than overwritten. `--read-only` refuses every edit
(403); opening and refreshing never change a record, so they stay.

Agentic actions (✦): off unless an `assistant` is given, as `--agent`
and `--agent-config` do (`agent.py`). It can only propose: a draft changes nothing, and what a person
reviewed is applied as edits like any other. The agent runs as it is set up on
the computer the page names, so anyone who can reach the viewer spends that
login's usage.
"""

from __future__ import annotations

import os
import secrets
from collections.abc import Iterable

from .registry import Registry
from .services import FEATURES, Assistant, AssistService, Feature, ViewerService
from .web.app import CSP, STATIC, create_app
from .web.server import Server

__all__ = ["CSP", "STATIC", "Server", "make_server", "meta"]


def meta() -> dict:
    """The viewer's and szsdlc's versions, as /api/meta reports them."""
    return ViewerService(Registry()).meta()


def make_server(registry: Registry, host: str = "127.0.0.1", port: int = 8095, *,
                allow_open: bool = True, read_only: bool = False, verbose: bool = False,
                assistant: Assistant | None = None, features: Iterable[Feature] = FEATURES,
                can_quit: bool = False, turn_on: str = "Restart it with --agent.") -> Server:
    """A configured server, not yet serving. Port 0 picks a free port.

    Without an `assistant`, no agentic action until the server's `assist` is
    given one to `use`; `turn_on` tells a person how. `can_quit` adds `POST /api/quit`,
    for a launcher with no console to stop it from.
    """
    token = secrets.token_urlsafe(24)
    service = ViewerService(registry, allow_open=allow_open, read_only=read_only)
    server: Server
    assist = AssistService(service, assistant, features, turn_on)
    app = create_app(service, assist, token=token,
                     allowed_hosts=frozenset({"127.0.0.1", "localhost", "::1", host}),
                     on_quit=(lambda: server.stop()) if can_quit else None)
    server = Server(app, host, port, token=token, verbose=verbose or bool(os.environ.get("SZUI_LOG")),
                    assist=assist)
    return server
